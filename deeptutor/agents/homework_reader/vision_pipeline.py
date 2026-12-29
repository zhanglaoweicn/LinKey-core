"""统一视觉识别网关 —— 双通道 PRIMARY / LEGACY（2026-12-04）。

## 为什么要有这一层

项目里"要看图"的地方不止一处：整卷读题、单题批改、几何图理解、错题判定、
聊天附图、阅读材料图注。原先各自直接调 vision LLM，OCR 能力只挂在读题一条
链路上；于是倾斜卷、手写答案、公式上标这些问题，每个入口都要各修一遍。

本模块把"怎么看图"收成一条门面，**入口只声明自己要什么**，通道与预处理由
网关决定：

    PRIMARY = 文档矫正（透视/切边/去阴影）→ OCR 结构化或纯文本
    LEGACY  = vision LLM 直读原图（原有行为，一行不改，永远保留）

## 通道不是替换，是主次

默认 ``entries.<entry> = "auto"``：OCR 凭据齐备即走 PRIMARY，失败静默降级
LEGACY。把某项设成 ``"legacy"`` 立刻回到改造前的行为（排障、对比、模型切换
都用得上）。``channel = "vision_llm"`` 仍然等价于所有入口走 LEGACY。

## 各入口的用法差异

| entry | PRIMARY 做什么 | LEGACY 是什么 |
|---|---|---|
| read_paper | 矫正 → 切题/VLM 结构化（出题框与题干） | vision 直读整页 |
| read_single | 矫正 → 切题（裁切图按单题出） | vision 直读裁切图 |
| grading | 矫正 → OCR 文本作**参考**，图仍交给视觉模型判定 | 只给图 |
| geometry | 矫正 → 图交给视觉模型（几何理解必须靠模型） | 只给图 |

``grading`` 与 ``geometry`` 的 PRIMARY 是**叠加式增强**而非替代：OCR 拿到的
文字只作参考，最终判定/几何关系仍由视觉模型看图决定（题面文字有误时以图为
准——这条纪律在 grading 的 prompt 里已有）。
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: 支持的入口（新增入口要同步 DEFAULT_SETTINGS["entries"] 与本文档表格）
ENTRIES: tuple[str, ...] = ("read_paper", "read_single", "grading", "geometry")

#: 需要 OCR 产出结构化题目的入口
_STRUCTURED_ENTRIES = frozenset({"read_paper", "read_single"})

#: 需要 OCR 产出纯文本参考的入口
_TEXT_ENTRIES = frozenset({"grading", "geometry"})

_MAX_RECORD_BYTES = 2 * 1024 * 1024


# ─────────────────────────── 数据结构 ───────────────────────────


@dataclass
class Prepared:
    """预处理结果：送识别的图 + 它和原图的关系。

    ``image`` 与 ``original`` 不同就说明做了矫正 —— 此时**所有归一化 bbox 的
    参照系都是 ``image``**，下游（标注、归档、前端标注）必须用同一张图，否则
    框会整体偏移。
    """

    image: str
    original: str
    straightened: bool = False
    points: list[Any] | None = None
    latency_ms: int = 0
    error: str = ""

    @property
    def space(self) -> str:
        """"corrected" / "original" —— 直接写进响应体的 image.space。"""
        return "corrected" if self.straightened else "original"


@dataclass
class Outcome:
    """OCR 通道的一次识别结果（结构化或纯文本二选一）。"""

    entry: str
    ok: bool
    engine: str = ""
    problems: list[dict[str, Any]] = field(default_factory=list)
    text: str = ""
    paper_title: str = ""
    raw: Any = None
    latency_ms: int = 0
    error: str = ""


# ─────────────────────────── 配置解析 ───────────────────────────


def _settings(settings: dict[str, Any] | None) -> dict[str, Any]:
    from deeptutor.agents.homework_reader.baidu_ocr import load_settings

    return settings if settings is not None else load_settings()


def resolve_entry_channel(
    entry: str, settings: dict[str, Any] | None = None
) -> str:
    """入口 → ``"primary"`` / ``"legacy"``。

    判定顺序（前者优先）：
    1. ``entries.<entry>`` 显式配置（primary / legacy / auto）
    2. 全局 ``channel``：``vision_llm`` = 强制 LEGACY（保留旧开关语义）
    3. auto：OCR 凭据齐备 → PRIMARY，否则 LEGACY（没填 Key 不该每次多等一次
       失败请求）
    """
    from deeptutor.agents.homework_reader.baidu_ocr import is_configured

    cfg = _settings(settings)
    entries = cfg.get("entries")
    choice = ""
    if isinstance(entries, dict):
        choice = str(entries.get(entry) or "").strip().lower()
    if choice in ("primary", "legacy"):
        # 显式 primary 也必须先有凭据：没配 OCR 时不该先发一次失败请求
        # （最坏要等 timeout）再回退。旧配置里 entries.read_paper="primary"
        # 但 Key 被清掉/换电脑没带过来时，直接走视觉模型。
        if choice == "primary" and not is_configured(cfg):
            return "legacy"
        return choice
    if str(cfg.get("channel") or "").strip().lower() == "vision_llm":
        return "legacy"
    return "primary" if is_configured(cfg) else "legacy"


def should_straighten(
    image_data_url: str,
    settings: dict[str, Any] | None = None,
    *,
    engine: str = "",
    for_vision_model: bool = False,
) -> bool:
    """是否该做矫正。

    ``straighten``：``off`` 关闭 / ``always`` 总是 / ``auto``（默认）按「引擎 + 尺寸」
    双重判定。

    auto 的判定依据是真卷 A/B 数据（2026-12-04）：

    | 引擎 | 倾斜原图 | 矫正图 |
    |---|---|---|
    | paper_cut_edu | 6 题，题干基本可用 | 5 题，掺进噪声块、上标更差 |
    | paper_cut_vlm | 1 题（漏题严重） | 17 题，LaTeX 全对 |

    结论很反直觉但很清楚：**矫正不是普适改善**。传统切题引擎自带版面分析，
    二次压缩反而掉字；vlm 依赖"平面规整版面"，倾斜就成片漏题。所以 auto 只为
    vlm 矫正（``engine`` 传空时按当前配置解析）；``always`` 可强制覆盖这个判断。

    尺寸那条针对的是另一类浪费：裁切小图/截图本来就已经正、且再矫正会切掉一圈边。
    """
    cfg = _settings(settings)
    mode = str(cfg.get("straighten") or "auto").strip().lower()
    if mode in ("off", "false", "0", "no"):
        return False
    if mode in ("always", "on", "true", "1", "yes"):
        return True
    # auto：只有吃"平面版面"的 VLM 引擎从矫正里受益。grading/geometry 的识别者
    # 本身就是视觉模型（for_vision_model=True），跳过引擎这层判断只看尺寸。
    if not for_vision_model:
        resolved = engine
        if not resolved:
            try:
                from deeptutor.agents.homework_reader.baidu_ocr import resolve_engine

                resolved = resolve_engine(cfg)
            except Exception:  # noqa: BLE001 — 解不出就按不矫正（保守）
                resolved = ""
        if resolved and resolved != "paper_cut_vlm":
            return False
    try:
        from deeptutor.agents.homework_reader.baidu_ocr import _decode_image_size

        width, height = _decode_image_size(image_data_url)
        threshold = int(cfg.get("straighten_min_px") or 1280)
        return max(width, height) >= threshold
    except Exception:  # noqa: BLE001 — 尺寸解不出就按"不矫正"（保守）
        logger.debug("straighten size probe failed", exc_info=True)
        return False


# ─────────────────────────── 预处理 ───────────────────────────


async def prepare_image(
    image_data_url: str,
    *,
    entry: str = "read_paper",
    settings: dict[str, Any] | None = None,
    force: bool = False,
    engine: str = "",
    for_vision_model: bool = False,
) -> Prepared:
    """PRIMARY 的预处理阶段：需要时做文档矫正，失败退回原图（绝不挡识别）。"""
    from deeptutor.agents.homework_reader.baidu_ocr import straighten_image

    cfg = _settings(settings)
    started = time.monotonic()
    if not (force or should_straighten(
        image_data_url, cfg, engine=engine, for_vision_model=for_vision_model
    )):
        return Prepared(image=image_data_url, original=image_data_url)

    result = await straighten_image(image_data_url, cfg)
    latency_ms = int((time.monotonic() - started) * 1000)
    if not result.get("ok") or not result.get("image"):
        log_event(
            entry=entry, channel="primary", engine="straighten", ok=False,
            latency_ms=latency_ms, straightened=False,
            error=str(result.get("error") or "矫正失败"),
        )
        return Prepared(image=image_data_url, original=image_data_url,
                        latency_ms=latency_ms,
                        error=str(result.get("error") or "矫正失败"))
    return Prepared(
        image=str(result["image"]),
        original=image_data_url,
        straightened=True,
        points=result.get("points"),
        latency_ms=latency_ms,
    )


async def prepare_for_vision(
    image_data_url: str,
    *,
    entry: str,
    settings: dict[str, Any] | None = None,
) -> Prepared:
    """视觉模型入口（grading / geometry）的预处理。

    PRIMARY 时先矫正再喂模型 —— 视觉模型同样受益于摆正（倾斜图上的行与几何
    关系判断明显更差）。LEGACY 时原图直传，行为与改造前完全一致。
    """
    if resolve_entry_channel(entry, settings) == "legacy":
        return Prepared(image=image_data_url, original=image_data_url)
    return await prepare_image(
        image_data_url, entry=entry, settings=settings, for_vision_model=True
    )


# ─────────────────────────── OCR 识别 ───────────────────────────


async def recognize_paper(
    image_data_url: str, *, settings: dict[str, Any] | None = None
) -> Outcome:
    """整卷/单页/裁切图 → 结构化题目（PRIMARY 的识别阶段）。"""
    from deeptutor.agents.homework_reader.baidu_ocr import read_questions

    cfg = _settings(settings)
    started = time.monotonic()
    result = await read_questions(image_data_url, cfg)
    problems = result.get("questions") or []
    return Outcome(
        entry="read_paper",
        ok=bool(result.get("ok")) and bool(problems),
        engine=str(result.get("engine") or ""),
        problems=problems,
        paper_title=str(result.get("paper_title") or ""),
        raw=result.get("raw"),
        latency_ms=int((time.monotonic() - started) * 1000),
        error=str(result.get("error") or ""),
    )


async def ocr_reference_text(
    image_data_url: str,
    *,
    entry: str = "grading",
    settings: dict[str, Any] | None = None,
    answer_only: bool = False,
) -> Outcome:
    """OCR 纯文本参考（grading / geometry 的 PRIMARY 增强）。

    LEGACY 时直接返回 ``ok=False`` 的空结果 —— 调用方据此不加参考块，行为与
    改造前一致。PRIMARY 失败同样返回空，**参考文本永远是可选的**，不能让批改
    或几何分析因为它而失败。
    """
    if resolve_entry_channel(entry, settings) == "legacy":
        return Outcome(entry=entry, ok=False, error="legacy 通道不取 OCR 参考")

    from deeptutor.agents.homework_reader.baidu_ocr import read_plain_text

    cfg = _settings(settings)
    started = time.monotonic()
    result = await read_plain_text(image_data_url, cfg, answer_only=answer_only)
    outcome = Outcome(
        entry=entry,
        ok=bool(result.get("ok")) and bool(str(result.get("text") or "").strip()),
        engine=str(result.get("engine") or ""),
        text=str(result.get("text") or ""),
        raw=result.get("lines"),
        latency_ms=int((time.monotonic() - started) * 1000),
        error=str(result.get("error") or ""),
    )
    log_event(
        entry=entry, channel="primary", engine=outcome.engine, ok=outcome.ok,
        latency_ms=outcome.latency_ms, straightened=False,
        error=outcome.error, chars=len(outcome.text),
    )
    return outcome


# ─────────────────────────── 遥测 ───────────────────────────


def log_event(
    *,
    entry: str,
    channel: str,
    engine: str,
    ok: bool,
    latency_ms: int,
    straightened: bool = False,
    error: str = "",
    chars: int = 0,
) -> None:
    """每次图像识别追加一条到 ``data/user/telemetry/vision_channel.jsonl``。

    与 ``reader_channel.jsonl`` 并存：后者是读题链路的历史指标（已有看板/对比
    数据），这里是全入口的统一视图。2MB 轮转，写失败静默。
    """
    try:
        base = os.environ.get("DEEPTUTOR_HOME") or "."
        target = Path(base) / "data" / "user" / "telemetry" / "vision_channel.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and target.stat().st_size >= _MAX_RECORD_BYTES:
            target.replace(target.with_suffix(".jsonl.1"))
        record = {
            "ts": round(time.time(), 3),
            "entry": str(entry or "")[:24],
            "channel": str(channel or "")[:16],
            "engine": str(engine or "")[:24],
            "ok": bool(ok),
            "straightened": bool(straightened),
            "latency_ms": int(latency_ms),
            "chars": int(chars),
            "error": str(error or "")[:160],
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — 遥测绝不挡主链路
        logger.debug("vision channel telemetry write failed", exc_info=True)


__all__ = [
    "ENTRIES",
    "Outcome",
    "Prepared",
    "log_event",
    "ocr_reference_text",
    "prepare_for_vision",
    "prepare_image",
    "recognize_paper",
    "resolve_entry_channel",
    "should_straighten",
]
