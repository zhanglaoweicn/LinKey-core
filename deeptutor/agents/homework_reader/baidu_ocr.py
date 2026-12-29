# -*- coding: utf-8 -*-
"""百度 OCR 读题通道（2026-12-04，读题双通道之一，双引擎）。

与 vision LLM 直读（homework_reader_agent 的视觉调用）并存的第二条读题路径。
通道判定在 agent 侧（见 ``resolve_reader_channel``），OCR 失败自动回退
vision 直读（配置可关）。

**引擎 1：千帆 unlimited-ocr-2（文档 OCR 大模型，Bearer 凭据）**
- 凭据 = 千帆 API Key（``bce-v3/ALTAK-…`` 单串），`Authorization: Bearer` 头；
- POST https://qianfan.baidubce.com/v2/chat/completions（OpenAI 兼容），
  image_url 传 data URL，返回 `<BLOCK>type[x1,y1,x2,y2]<FORK>文本` 块序列，
  坐标 0~1000 归一化，数学公式自动转 LaTeX；
- 按题号启发式（``1.`` / ``2、`` 行首）把块聚合成题，选项行并入 options。
  实测整页 ~1.8s，无 QPS 限制，按 token 计费（整页约 ¥0.01）。

**引擎 2：paper_cut_edu（试卷切题识别，access_token 凭据）**
- 凭据 = 文字识别应用的 API Key + Secret Key 对（oauth 换 token，缓存 30 天）；
- POST https://aip.baidubce.com/rest/2.0/ocr/v1/paper_cut_edu，
  按题返回 qus_result：题干/选项/手写作答/参考答案 + 四角点坐标；
- 注意：千帆 bce-v3 Key **不能**调 aip 域名（产品线隔离，实测 IAM 拒绝）。

engine="auto" 按凭据形态自动路由：bce-v3 单串 → 千帆；AK/SK 对 → 切题。
配额纪律：任一引擎失败自动回退 vision 直读，绝不阻塞读题主链路。
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from deeptutor.agents.homework_reader.reader_cleanup import (
    looks_like_paper_instruction,
    looks_like_paper_title,
    looks_truncated_stem,
    repair_merged_options,
    split_inline_options,
    strip_printed_answer,
)

logger = logging.getLogger(__name__)

_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
_CUT_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/paper_cut_edu"
_VLM_CREATE_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/paper_cut_edu_vlm/create_task"
_VLM_RESULT_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/paper_cut_edu_vlm/get_result"
_HANDWRITING_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/handwriting"
#: 高精度含位置版：逐行四角点，用于「自己切题」（见 read_lines / line_split.py）
_ACCURATE_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/accurate"
_QIANFAN_URL = "https://qianfan.baidubce.com/v2/chat/completions"

#: error_code=6 = No permission：应用未开通该接口。切题无权限时降级手写识别。
_ERR_NO_PERMISSION = 6

#: 设置文件名（DEEPTUTOR_HOME/data/user/settings/ 下）。
SETTINGS_NAME = "baidu_ocr.json"

#: bce-v3 单串凭据前缀（千帆 IAM API Key，与 aip 的 AK/SK 对互不通用）。
_BCE_V3_PREFIX = "bce-v3/"

#: qus_type → 读题侧的题类型标注（前端题目卡可透传展示）。
QUS_TYPE_LABEL = {0: "choice", 1: "judge", 2: "blank", 3: "qa", 4: "other"}


def _as_int(value: Any, default: int = -1) -> int:
    """百度 OCR 实测返回 "0" 形态字符串枚举，统一转 int 再比对。"""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default

#: paper_cut_edu 的 elem_type 闭集（0题干/1子题/2答案/3选项/4配图/5参考答案）。
_ELEM_STEM, _ELEM_SUBQUS, _ELEM_ANSWER, _ELEM_OPTION, _ELEM_FIG, _ELEM_INTERP = range(6)

#: unlimited-ocr-2 输出块解析：`<BLOCK>text[71, 238, 568, 316]<FORK>…`
_BLOCK_RE = re.compile(
    r"<BLOCK>\s*([a-zA-Z_]+)\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]\s*<FORK>?",
)
#: 题号行首：`1.` `12、` `3．`（中文试卷三种点号）；（1）/ (1) 子题不算新题
_QNUM_RE = re.compile(r"^\s{0,6}(\d{1,3})\s*[\.、．]\s*\S")
# 选项解析已统一到 reader_cleanup.split_inline_options（2026-12-11）：
# 这里曾有一份带顿号的副本，把「F、F₂」「点A、B」当选项分隔符，会把题干切断。

# ─────────────────────────── 设置 ───────────────────────────

DEFAULT_SETTINGS: dict[str, Any] = {
    # 读题通道："vision_llm"（默认直读）| "baidu_ocr"（百度 OCR 优先）
    "channel": "vision_llm",
    # 引擎："auto"（按凭据形态路由）| "qianfan_unlimited" | "paper_cut_edu"
    "engine": "auto",
    # 凭据二选一：
    # - 千帆单串 API Key（bce-v3/ALTAK-… 开头）→ 千帆引擎
    # - 文字识别应用 API Key（ALTAK-… 不带 bce-v3 前缀）+ secret_key → 切题引擎
    "api_key": "",
    "secret_key": "",
    # 千帆文档 OCR 模型名
    "qianfan_model": "unlimited-ocr-2",
    # 切题引擎参数
    # 手写/印刷：混排默认；纯手写作业可改 handwring_only（文档原文拼写如此）
    "words_type": "handprint_mix",
    # 拼接题目元素行文本（elem_text.stem_text 等）——归一化依赖它，勿关
    "splice_text": True,
    # 图像矫正增强（拍照歪斜场景 +2s 耗时）
    # "auto"：长边 ≥ straighten_min_px 的拍照图才矫正（截图/裁切小图不矫正）
    # "always"：总是矫正；"off"：关闭
    # 实测（2026-12-04 倾斜真卷）：矫正后 vlm 切题 1 题 → 17 题，覆盖率瓶颈是几何畸变
    "straighten": "auto",
    "straighten_min_px": 1280,
    # 各图片识别入口的通道（PRIMARY=OCR 流水线 / legacy=vision LLM 直读原图）：
    #   read_paper（整卷读题） read_single（单题裁图） grading（作答批改）
    #   geometry（几何图理解——必须视觉模型，通道只做预处理）
    # 缺省按 "auto"：OCR 可用即主渠道，失败静默降级 legacy。
    "entries": {
        "read_paper": "auto",
        "read_single": "auto",
        "grading": "auto",
        "geometry": "auto",
    },
    # OCR 失败/空结果时回退 vision 直读（配额耗尽也不挡读题）
    "fallback_to_vision": True,
    # 切题接口无权限（error 6，应用未开通）时降级手写识别引擎（应用默认就有权限，
    # 且手写识别对 K12 手写作业本来更对路）
    "fallback_to_handwriting": True,
    # OCR 请求超时（秒）：切题引擎实测 5~15s，千帆实测 ~2s，30s 宽限
    "timeout_s": 30.0,
}


def _settings_path(path: str | os.PathLike | None = None) -> Path:
    if path:
        return Path(path)
    base = os.environ.get("DEEPTUTOR_HOME") or "."
    return Path(base) / "data" / "user" / "settings" / SETTINGS_NAME


def load_settings(path: str | os.PathLike | None = None) -> dict[str, Any]:
    """读设置（缺文件返回默认值，不落盘——写盘留给显式 save）。"""
    settings = dict(DEFAULT_SETTINGS)
    try:
        target = _settings_path(path)
        if target.is_file():
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                settings.update(loaded)
    except (OSError, ValueError):
        logger.debug("baidu_ocr settings load failed", exc_info=True)
    # 环境变量兜底（部署/打包场景不改 JSON 也能接通）
    for env_key, field in (
        ("BAIDU_OCR_API_KEY", "api_key"),
        ("BAIDU_OCR_SECRET_KEY", "secret_key"),
        ("LK_READER_CHANNEL", "channel"),
    ):
        value = os.environ.get(env_key, "").strip()
        if value:
            settings[field] = value
    return settings


def save_settings(settings: dict[str, Any], path: str | os.PathLike | None = None) -> dict[str, Any]:
    """写设置（原子替换；未知键忽略，键补全）。"""
    merged = {**DEFAULT_SETTINGS, **load_settings(path), **settings}
    merged["api_key"] = str(merged.get("api_key") or "").strip()
    merged["secret_key"] = str(merged.get("secret_key") or "").strip()
    target = _settings_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    return merged


def is_bearer_key(api_key: str) -> bool:
    """千帆单串凭据（bce-v3/ALTAK-…）判定——与 aip 的 AK/SK 对互不通用。"""
    return str(api_key or "").strip().startswith(_BCE_V3_PREFIX)


def is_configured(settings: dict[str, Any]) -> bool:
    """凭据齐备才算接通，二选一：
    - 千帆单串 Key（bce-v3/ 前缀，无需 secret_key）
    - aip 经典 AK/SK 对（两者都要有）
    少任何一边都按未配置处理（直读，不浪费 RTT）。
    """
    api_key = str(settings.get("api_key") or "").strip()
    if not api_key:
        return False
    if is_bearer_key(api_key):
        return True
    return bool(str(settings.get("secret_key") or "").strip())


def resolve_engine(settings: dict[str, Any] | None = None) -> str:
    """OCR 内部引擎路由：显式 engine 优先；auto 按凭据形态。

    - bce-v3 单串 → 千帆 unlimited 文档 OCR（该 Key 调 aip 会 IAM 拒绝，实测）
    - AK/SK 对 → paper_cut_edu 同步切题（2026-12-04 双卷 A/B 定版：整卷覆盖
      率显著优于 vlm——zuo02 密卷 13 题对 1 题；vlm 题干 LaTeX 质量最优但
      密卷漏题，作为显式 engine="paper_cut_vlm" 高质量选项，未来按 bbox
      合并做混合管线）
    凭据形态与引擎不匹配时（如 auto 下 AK/SK 对配 qianfan_unlimited）尊重显式
    设置——调用失败会自然回退 vision，不在这里二次猜测。
    """
    settings = settings if settings is not None else load_settings()
    engine = str(settings.get("engine") or "auto").strip().lower()
    if engine in ("qianfan_unlimited", "paper_cut_edu", "paper_cut_vlm"):
        return engine
    return "qianfan_unlimited" if is_bearer_key(settings.get("api_key")) else "paper_cut_edu"


def resolve_reader_channel(settings: dict[str, Any] | None = None) -> str:
    """通道判定：配置了 OCR 且 channel=baidu_ocr 才走 OCR，否则 vision_llm。

    未配置时静默降级 —— 用户还没填 Key 不该让每次读题多等一次失败请求。
    """
    settings = settings if settings is not None else load_settings()
    if str(settings.get("channel") or "").strip().lower() == "baidu_ocr" and is_configured(settings):
        return "baidu_ocr"
    return "vision_llm"


# ─────────────────────────── access_token ───────────────────────────

_TOKEN: dict[str, Any] = {}
_TOKEN_LOCK = asyncio.Lock()


async def _get_access_token(settings: dict[str, Any]) -> str:
    """取/刷新 access_token。进程内缓存，到期前 5 分钟主动刷新。"""
    global _TOKEN
    api_key = str(settings.get("api_key") or "").strip()
    secret_key = str(settings.get("secret_key") or "").strip()
    if _TOKEN.get("token") and _TOKEN.get("expires_at", 0) > time.time() + 300:
        return str(_TOKEN["token"])
    async with _TOKEN_LOCK:
        if _TOKEN.get("token") and _TOKEN.get("expires_at", 0) > time.time() + 300:
            return str(_TOKEN["token"])
        import httpx

        last_exc: Exception | None = None
        data: dict[str, Any] = {}
        for attempt in range(2):  # aip 偶发连接重置，重试一次
            try:
                async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
                    resp = await client.get(
                        _TOKEN_URL,
                        params={
                            "grant_type": "client_credentials",
                            "client_id": api_key,
                            "client_secret": secret_key,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(1.0)
        if last_exc is not None:
            raise last_exc
        if not data.get("access_token"):
            raise RuntimeError(f"百度 access_token 获取失败: {str(data.get('error_description') or data)[:120]}")
        _TOKEN = {
            "token": str(data["access_token"]),
            "expires_at": time.time() + float(data.get("expires_in") or 2592000),
        }
        return str(_TOKEN["token"])


def _drop_token() -> None:
    """凭据失效时清缓存，下次强制重新换取。"""
    global _TOKEN
    _TOKEN = {}


# ─────────────────────────── 图片与坐标 ───────────────────────────

def _decode_image_size(image_data_url: str) -> tuple[int, int]:
    """解出图片像素尺寸（四角点坐标归一化的参照系）。失败返回 (0, 0)。"""
    try:
        from PIL import Image

        _, _, b64 = image_data_url.partition(",")
        with Image.open(io.BytesIO(base64.b64decode(b64))) as img:
            return img.size
    except Exception:  # noqa: BLE001 — 尺寸解不出时坐标保持像素原值
        return (0, 0)


def _quad_to_xywh(quad: Any, width: int, height: int) -> list[float] | None:
    """百度四角点（顺时针 [x1,y1,x2,y2,x3,y3,x4,y4]，像素）→ 归一化 [x,y,w,h]。

    兼容四种形态：扁平 8 数、[[x,y]×4] 点对、[[…]] 单元素包裹、
    {"points":[{"x":..,"y":..}]} 字典包裹点对象（paper_cut_edu 实测返回形态）。
    宽高解不出（0）时按 1000×1000 假想栅格归一化——保持"有框"的可用性，
    调用方（agent）对略偏的框比没框宽容。
    """
    try:
        if isinstance(quad, dict):
            quad = quad.get("points")  # {"points":[{"x":..,"y":..}]} 包裹形态
        if not isinstance(quad, (list, tuple)) or not quad:
            return None
        data = list(quad)
        if len(data) == 1 and isinstance(data[0], list):
            data = list(data[0])  # [[[x,y]×4]] 包裹形态
        coords: list[float] = []
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in data):
            coords = [float(v) for v in data]
        else:
            for p in data:
                if isinstance(p, dict) and "x" in p and "y" in p:
                    coords.extend((float(p["x"]), float(p["y"])))
                elif isinstance(p, (list, tuple)) and len(p) == 2 and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in p
                ):
                    coords.extend(float(v) for v in p)
                else:
                    return None
        if len(coords) != 8:
            return None
        xs = coords[0::2]
        ys = coords[1::2]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            return None
        w_ref = float(width) if width > 0 else 1000.0
        h_ref = float(height) if height > 0 else 1000.0
        return [
            round(x0 / w_ref, 4),
            round(y0 / h_ref, 4),
            round((x1 - x0) / w_ref, 4),
            round((y1 - y0) / h_ref, 4),
        ]
    except (TypeError, ValueError):
        return None


#: 行内多选项分隔：paper_cut_edu 实测把整题选项拼成一行 "D.-5 C.1 B.0 A.-3"，
#: 在「空白或行首 + 选项字母 + 分隔符」处预切分再交 _coerce_options 收口。
_INLINE_OPT_SPLIT_RE = re.compile(
    r"(?:(?<=\s)|^)\s*(?=(?:[（(]\s*[A-Ha-h]\s*[）)])|(?:[A-Ha-h][.．、]))"
)

#: 版面噪声（切题引擎会把页脚/表头/孤选项当题切出来，2026-12-04 真卷实测）：
#: ① 页脚广告与联系方式 ② 答题卡表头 ③ 选项碎片（真题题号是数字，不会以
#: 「字母+分隔符」开头；子题 "(2)" 前缀不受影响）。
_LAYOUT_NOISE_RE = re.compile(r"若发现|敬请联系|敬请联系|扫码|二维码|\d{3,4}[- ]?\d{7,8}(?!\d)")
_ANSWER_HEADER_RE = re.compile(r"题号[^\n]{0,6}答案|答案[^\n]{0,6}题号")
_OPTION_FRAGMENT_RE = re.compile(r"^\s*[A-Ha-h][.．、]")
#: 大题版面标题（vlm 引擎会把「一、选择题（…）请把答案填在…」当题切出，
#: 2026-12-04 真卷实测）：中文序号 + 题型词开头即整条丢弃。
_SECTION_HEADER_RE = re.compile(
    r"^[一二三四五六七八九十]+\s*、\s*(选择题|填空题|解答题|判断题|计算题|应用题|作图题|简答题|阅读理解|操作题)")


def _is_layout_noise(stem: str) -> bool:
    """题干命中任一噪声模式 → 丢弃（宁缺勿滥：垃圾题会污染错题本）。"""
    return bool(_LAYOUT_NOISE_RE.search(stem) or _ANSWER_HEADER_RE.search(stem)
                or _OPTION_FRAGMENT_RE.match(stem) or _SECTION_HEADER_RE.match(stem))


def _split_options(option_text: str) -> dict[str, str]:
    """option_text（拼接文本）→ {字母: 正文}。复用 agent 的 _coerce_options。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_options

    parts: list[str] = []
    for line in str(option_text or "").replace("；", "\n").splitlines():
        parts.extend(seg.strip() for seg in _INLINE_OPT_SPLIT_RE.split(line))
    return _coerce_options([p for p in parts if p])


def extract_paper_title(raw: dict[str, Any]) -> str:
    """从切题结果里找卷头标题；找不到返回空串。"""
    title = str(raw.get("paper_title") or "").strip()
    if title:
        first = title.splitlines()[0].strip()[:80]
        if first and not looks_like_paper_instruction(first):
            return first
    for q in raw.get("qus_result") or []:
        if not isinstance(q, dict):
            continue
        elem_text = q.get("elem_text") if isinstance(q.get("elem_text"), dict) else {}
        for key in ("stem_text", "subqus_text"):
            text = str(elem_text.get(key) or "").strip()
            if text and looks_like_paper_title(text):
                return text.splitlines()[0].strip()[:80]
        # 部分切题结果只有 qus_element 词块，没有 elem_text 摘要。
        words = " ".join(
            str(w.get("word") or "").strip()
            for el in (q.get("qus_element") or [])
            if isinstance(el, dict) and _as_int(el.get("elem_type")) in (_ELEM_STEM, _ELEM_SUBQUS)
            for w in (el.get("elem_word") or [])
            if isinstance(w, dict) and str(w.get("word") or "").strip()
        ).strip()
        if words and looks_like_paper_title(words):
            return words.splitlines()[0].strip()[:80]
    return ""


def normalize_qus_result(raw: dict[str, Any], width: int, height: int) -> list[dict[str, Any]]:
    """paper_cut_edu 的 qus_result → 读题 schema 的 problems 输入形态。

    输出条目字段与 homework_reader_agent._coerce_problems 的输入约定对齐：
    {question_text, options, answer_text, bbox, answer_bbox, confidence}。
    题干缺行（OCR 只认出选项）的题丢弃——半截题干比没有题更伤下游。
    """
    questions: list[dict[str, Any]] = []
    for i, q in enumerate(raw.get("qus_result") or []):
        if not isinstance(q, dict):
            continue
        elem_text = q.get("elem_text") if isinstance(q.get("elem_text"), dict) else {}
        stem = str(elem_text.get("stem_text") or "").strip()
        option_text = str(elem_text.get("option_text") or "").strip()
        subqus = str(elem_text.get("subqus_text") or "").strip()
        if not stem and not subqus:
            # splice_text 未开或元素缺失：从 qus_element 手工拼题干（elem_type 0/1）
            stem = "\n".join(
                w.get("word", "").strip()
                for el in (q.get("qus_element") or [])
                if isinstance(el, dict) and _as_int(el.get("elem_type")) in (_ELEM_STEM, _ELEM_SUBQUS)
                for w in (el.get("elem_word") or [])
                if isinstance(w, dict) and str(w.get("word") or "").strip()
            ).strip()
        stem = strip_printed_answer(stem)
        if not stem:
            continue
        if _is_layout_noise(stem) or looks_like_paper_title(stem):
            continue  # 页脚/答题卡表头/卷头标题——都不是题
        answer_text = str(elem_text.get("answer_text") or "").strip()
        options = _split_options(option_text)
        # 选项也可能被并进题干：不管 option_text 有没有值都再拆一次，
        # 用更完整的一侧覆盖（OCR 的 option_text 经常错位/缺项）。
        stripped_stem, inline_options = split_inline_options(stem)
        if inline_options:
            stem = stripped_stem or stem
            for key, value in inline_options.items():
                if len(value) >= len(str(options.get(key) or "")):
                    options[key] = value
        if not stem:
            continue
        options = repair_merged_options(options)
        bbox = _quad_to_xywh(q.get("qus_location"), width, height)
        if bbox is None:
            continue
        # qus_location 偶尔是整页框（末题尤其明显）：用题内元素框收紧。
        element_boxes: list[list[float]] = []
        for el in (q.get("qus_element") or []):
            if not isinstance(el, dict):
                continue
            if _as_int(el.get("elem_type")) == _ELEM_ANSWER:
                continue  # 手写作答不属于题干框
            box = _quad_to_xywh(el.get("elem_location"), width, height)
            if box and box[2] > 0.005 and box[3] > 0.005:
                element_boxes.append(box)
        tight = _union_bbox(element_boxes)
        if tight is not None:
            x0 = max(0.0, tight[0] - 0.005)
            y0 = max(0.0, tight[1] - 0.005)
            x1 = min(1.0, tight[0] + tight[2] + 0.005)
            y1 = min(1.0, tight[1] + tight[3] + 0.005)
            tightened = [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]
            if tightened[2] > 0 and tightened[3] > 0 and tightened[2] * tightened[3] <= bbox[2] * bbox[3] * 1.2:
                bbox = tightened
        # 学生手写作答框：elem_type=2（答案）元素的外接框
        answer_bbox = None
        for el in (q.get("qus_element") or []):
            if isinstance(el, dict) and _as_int(el.get("elem_type")) == _ELEM_ANSWER:
                answer_bbox = _quad_to_xywh(el.get("elem_location"), width, height) or answer_bbox
        try:
            confidence = max(0.0, min(1.0, float(q.get("qus_probability") or 0.5)))
        except (TypeError, ValueError):
            confidence = 0.5
        qus_type = _as_int(q.get("qus_type"))
        # 残题告警（2026-12-11）：题干被切断 / 选项只剩标号时不拦数据（fail-open），
        # 但必须留痕——否则孩子只会看到"拆出来的题不完整"，我们在日志里查不到。
        if looks_truncated_stem(stem):
            logger.warning(
                "paper_cut stem looks truncated (qus %d, log_id=%s): …%s",
                i, raw.get("log_id"), stem[-28:],
            )
        questions.append({
            "question_text": stem,
            "options": options,
            "answer_text": answer_text,
            # dict 形态 {x,y,w,h}（0-1 归一化）：agent 的 _to_xywh 对 list 形态
            # 按 [x1,y1,x2,y2] 历史约定解读，xywh list 会被误读成变形框。
            "bbox": dict(zip(("x", "y", "w", "h"), bbox)),
            "answer_bbox": dict(zip(("x", "y", "w", "h"), answer_bbox))
            if answer_bbox else None,
            "confidence": confidence,
            "qus_type": QUS_TYPE_LABEL.get(qus_type, "other"),
        })
    return questions


# ─────────────────────────── 千帆 unlimited-ocr 引擎 ───────────────────────────

def parse_qianfan_blocks(content: str) -> list[dict[str, Any]]:
    """unlimited-ocr-2 输出 → 块列表 [{type, bbox(归一化), text}]。

    输出形态（实测）：`<PAGE><BLOCK>title[71, 78, 333, 152]<FORK>数学随堂测验
    <BLOCK>text[71, 238, 568, 316]<FORK>1. 计算：$25 + 37 =$ ___ …`
    坐标为 0~1000 归一化值，直接 /1000 即得读题侧 xywh。缺 <FORK>（有的模型
    版本省略）也容忍；坐标越界裁剪到 [0,1]。
    """
    blocks: list[dict[str, Any]] = []
    for m in _BLOCK_RE.finditer(str(content or "")):
        btype = m.group(1).lower()
        x1, y1, x2, y2 = (max(0, min(1000, int(m.group(i)))) for i in range(2, 6))
        if x2 <= x1 or y2 <= y1:
            continue
        start = m.end()
        nxt = _BLOCK_RE.search(content, start)
        text = content[start:nxt.start() if nxt else len(content)]
        text = text.replace("<FORK>", "", 1).strip()
        if not text:
            continue
        blocks.append({
            "type": btype,
            "bbox": [round(x1 / 1000, 4), round(y1 / 1000, 4),
                     round((x2 - x1) / 1000, 4), round((y2 - y1) / 1000, 4)],
            "text": text,
        })
    return blocks


def _union_bbox(boxes: list[list[float]]) -> list[float] | None:
    """若干归一化框的外接框；空列表返回 None。"""
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        return None
    return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]


def _split_inline_options(text: str) -> tuple[str, dict[str, str]]:
    """把题干文本里的选项行抽出来：`A. 7  B. 12` 行 → options 字典。

    唯一实现在 ``reader_cleanup.split_inline_options``（2026-12-11 合并）：
    这条规则两侧各写一份会漂移——旧副本把顿号 ``、`` 当选项分隔符，
    于是一行 ``F、F₂`` 就能把题干切断（「拆出来的题不完整」）。
    """
    return split_inline_options(text)


def group_qianfan_blocks(blocks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """块序列 → (problems, paper_title)。题号行首开新题，其余块并入当前题。

    题号启发式：`1.` `12、` `3．` 行首（子题 (1) 不触发）。**题号出现前的
    头部行**（卷名/说明文字）不算题：首个头部行提为 paper_title，其余丢弃；
    整页没有题号时（单题拍照）收敛为一个题。title 类型块直接进 paper_title。
    """
    problems: list[dict[str, Any]] = []
    paper_title = ""
    cur: dict[str, Any] | None = None
    pending_header: list[dict[str, Any]] = []

    def _flush_header() -> None:
        nonlocal paper_title
        if pending_header and not paper_title:
            first = str(pending_header[0].get("text") or "").strip()
            paper_title = first.splitlines()[0].strip()[:60] if first else ""
        pending_header.clear()

    for blk in blocks:
        btype = str(blk.get("type") or "text")
        text = str(blk.get("text") or "").strip()
        bbox = blk.get("bbox")
        if btype == "title" and not paper_title:
            paper_title = text.splitlines()[0].strip()[:60] if text else ""
            continue
        if _QNUM_RE.match(text):
            _flush_header()  # 题号出现 → 前置头部行是卷名/说明，不算题
            stem, options = _split_inline_options(text)
            cur = {
                "question_text": stem,
                "options": options,
                "answer_text": "",
                "bbox": bbox,
                "answer_bbox": None,
                "confidence": 0.8,
                "qus_type": "choice" if options else "other",
            }
            problems.append(cur)
            continue
        if cur is None:
            # 还没遇到题号：先挂到头部候选，等后面是否出现题号再定
            pending_header.append(blk)
            continue
        stem, options = _split_inline_options(text)
        cur["question_text"] = (str(cur["question_text"]) + "\n" + stem).strip()
        cur["options"].update(options)
        if options:
            cur["qus_type"] = "choice"
        cur["bbox"] = _union_bbox([cur.get("bbox") or [], bbox]) or bbox
    if not problems and pending_header:
        # 整页无题号（单题拍照）：头部行收敛为一个题
        texts = [str(b.get("text") or "").strip() for b in pending_header]
        boxes = [b.get("bbox") for b in pending_header if b.get("bbox")]
        problems.append({
            "question_text": "\n".join(t for t in texts if t),
            "options": {},
            "answer_text": "",
            "bbox": _union_bbox([b for b in boxes if b]) or (boxes[0] if boxes else None),
            "answer_bbox": None,
            "confidence": 0.8,
            "qus_type": "other",
        })
    return [p for p in problems if str(p["question_text"]).strip()], paper_title


async def _read_qianfan(image_data_url: str, settings: dict[str, Any]) -> dict[str, Any]:
    """千帆 unlimited-ocr 引擎：data URL 图 → 块解析 → 按题聚合。"""
    import httpx

    api_key = str(settings.get("api_key") or "").strip()
    model = str(settings.get("qianfan_model") or "unlimited-ocr-2").strip()
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            resp = await client.post(
                _QIANFAN_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": [
                        {"type": "image_url", "image_url": {"url": image_data_url}},
                    ]}],
                    "stream": False,
                },
            )
        latency_ms = int((time.monotonic() - t0) * 1000)
    except Exception as exc:  # noqa: BLE001 — 网络/超时统一回退
        return {"ok": False, "questions": [], "raw": None, "error": f"{type(exc).__name__}: {str(exc)[:160]}",
                "engine": "qianfan_unlimited", "latency_ms": latency_ms}
    try:
        data = resp.json()
    except ValueError:
        return {"ok": False, "questions": [], "raw": None, "error": f"HTTP {resp.status_code} 响应非 JSON",
                "engine": "qianfan_unlimited", "latency_ms": latency_ms}
    if resp.status_code != 200 or "choices" not in data:
        err = data.get("error") or {}
        msg = str(err.get("message") or data)[:160]
        return {"ok": False, "questions": [], "raw": data, "error": f"HTTP {resp.status_code} {msg}",
                "engine": "qianfan_unlimited", "latency_ms": latency_ms}
    content = str((data.get("choices") or [{}])[0].get("message", {}).get("content") or "")
    blocks = parse_qianfan_blocks(content)
    questions, paper_title = group_qianfan_blocks(blocks)
    return {
        "ok": bool(questions),
        "questions": questions,
        "paper_title": paper_title,
        "raw": {"blocks": blocks, "usage": data.get("usage"), "model": model},
        "error": "" if questions else "未识别到题目",
        "engine": "qianfan_unlimited",
        "latency_ms": latency_ms,
    }


# ─────────────────────────── 手写识别引擎（切题降级） ───────────────────────────

def _loc_to_xywh(loc: Any, width: int, height: int) -> list[float] | None:
    """aip location（{left,top,width,height} 像素）→ 归一化 [x,y,w,h]。"""
    try:
        if not isinstance(loc, dict):
            return None
        left = float(loc["left"])
        top = float(loc["top"])
        w = float(loc["width"])
        h = float(loc["height"])
        if w <= 0 or h <= 0:
            return None
        w_ref = float(width) if width > 0 else 1000.0
        h_ref = float(height) if height > 0 else 1000.0
        return [round(left / w_ref, 4), round(top / h_ref, 4),
                round(w / w_ref, 4), round(h / h_ref, 4)]
    except (KeyError, TypeError, ValueError):
        return None


def normalize_handwriting_lines(data: dict[str, Any], width: int, height: int) -> list[dict[str, Any]]:
    """handwriting 的 words_result → 通用块形态（供 group_qianfan_blocks 聚合）。"""
    blocks: list[dict[str, Any]] = []
    for item in data.get("words_result") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("words") or "").strip()
        bbox = _loc_to_xywh(item.get("location"), width, height)
        if not text or bbox is None:
            continue
        blocks.append({"type": "text", "bbox": bbox, "text": text})
    return blocks


async def _read_handwriting(image_data_url: str, settings: dict[str, Any]) -> dict[str, Any]:
    """手写识别引擎（应用默认权限）：行级文本 → 块 → 题号聚合。"""
    import httpx

    width, height = _decode_image_size(image_data_url)
    _, _, b64 = image_data_url.partition(",")
    if not b64:
        return {"ok": False, "questions": [], "raw": None, "error": "image 数据无效", "engine": "handwriting"}
    t0 = time.monotonic()
    try:
        token = await _get_access_token(settings)
        form = {
            "image": b64,
            "recognize_granularity": "big",
            "detect_direction": "true",
        }
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            resp = await client.post(
                _HANDWRITING_URL,
                params={"access_token": token},
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        data = resp.json()
    except Exception as exc:  # noqa: BLE001 — 网络/超时统一回退
        return {"ok": False, "questions": [], "raw": None,
                "error": f"{type(exc).__name__}: {str(exc)[:160]}", "engine": "handwriting"}
    if isinstance(data, dict) and data.get("error_code"):
        code = data.get("error_code")
        if code in (100, 110, 111, 2):
            _drop_token()
        return {"ok": False, "questions": [], "raw": data,
                "error": f"error_code={code} {str(data.get('error_msg') or '')[:120]}", "engine": "handwriting"}
    blocks = normalize_handwriting_lines(data if isinstance(data, dict) else {}, width, height)
    questions, paper_title = group_qianfan_blocks(blocks)
    return {
        "ok": bool(questions),
        "questions": questions,
        "paper_title": paper_title,
        "raw": {"lines": blocks, "words_result_num": data.get("words_result_num") if isinstance(data, dict) else None},
        "error": "" if questions else "未识别到题目",
        "engine": "handwriting",
        "latency_ms": int((time.monotonic() - t0) * 1000),
    }


# ────────────────────── 文档矫正增强（拍照摆正） ──────────────────────

_DOC_CROP_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/doc_crop_enhance_v2"
#: 矫正结果进程内缓存：同一张图会被读题/批改/几何多处复用，2s 的矫正不该
#: 重复付账。键含参数（只检测 vs 矫正），值含完整 data_url。
_STRAIGHTEN_CACHE: dict[str, dict[str, Any]] = {}
_STRAIGHTEN_CACHE_MAX = 8


async def straighten_image(
    image_data_url: str,
    settings: dict[str, Any] | None = None,
    *,
    detect_only: bool = False,
    points: list[Any] | None = None,
) -> dict[str, Any]:
    """文档矫正增强 —— 拍照卷摆正（能力对齐「全能扫描王」）。

    - 默认（``scan_type=2``）四角点检测 + 透视矫正 + 切边，并开增强/去阴影/方向转正
    - ``detect_only=True``（``scan_type=1``）只返回四角点，供前端手动拖框重裁
    - ``points`` 传用户自定义四角点（配合矫正重跑）

    返回 ``{ok, image, points, width, height, latency_ms, error}``。``image`` 是
    ``data:image/jpeg;base64,…``；失败为 None —— **矫正绝不挡识别**，调用方用原图继续。

    实测（2026-12-04 两张倾斜真卷）：2.0~2.5s，1861×1108 / 1948×1297，透视消除、
    切边干净、手写阴影明显变干净。关键收益不在"好看"：倾斜原图上 vlm 切题只出
    1 题，矫正后同卷 17 题 —— 覆盖率的瓶颈是几何畸变，不是模型能力。
    """
    settings = settings if settings is not None else load_settings()
    _, _, b64 = str(image_data_url or "").partition(",")
    if not b64:
        return {"ok": False, "image": None, "points": None, "latency_ms": 0,
                "error": "image 数据无效"}

    cache_key = ""
    try:
        import hashlib

        cache_key = hashlib.sha256(
            f"{b64[:4096]}|{len(b64)}|{int(detect_only)}|{points or ''}".encode()
        ).hexdigest()[:20]
    except Exception:  # noqa: BLE001 — 缓存键算不出就不缓存，不影响主链路
        cache_key = ""
    if cache_key and cache_key in _STRAIGHTEN_CACHE:
        return dict(_STRAIGHTEN_CACHE[cache_key])

    t0 = time.monotonic()
    form: dict[str, Any] = {
        "image": b64,
        "scan_type": 1 if detect_only else 2,
        "enhance_type": 1,
        "enable_deshadow": 1,
        "enable_ori": 1,
    }
    if points:
        form["points"] = json.dumps(points, ensure_ascii=False)
    try:
        import httpx

        token = await _get_access_token(settings)
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            resp = await client.post(
                _DOC_CROP_URL,
                params={"access_token": token},
                data={k: str(v) for k, v in form.items()},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        data = resp.json()
    except Exception as exc:  # noqa: BLE001 — 网络/超时统一回退原图
        return {"ok": False, "image": None, "points": None,
                "error": f"{type(exc).__name__}: {str(exc)[:140]}",
                "latency_ms": int((time.monotonic() - t0) * 1000)}

    latency = int((time.monotonic() - t0) * 1000)
    payload = data if isinstance(data, dict) else {}
    if payload.get("error_code"):
        code = payload.get("error_code")
        if code in (100, 110, 111, 2):
            _drop_token()
        return {"ok": False, "image": None, "points": payload.get("points"),
                "latency_ms": latency,
                "error": f"error_code={code} {str(payload.get('error_msg') or '')[:120]}"}

    raw_b64 = ""
    for key in ("image_processed", "image", "result_image"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            raw_b64 = value.strip()
            break
    if not raw_b64:
        return {"ok": False, "image": None, "points": payload.get("points"),
                "latency_ms": latency, "error": "矫正结果为空"}

    image_url = (raw_b64 if raw_b64.startswith("data:")
                 else f"data:image/jpeg;base64,{raw_b64}")
    width, height = _decode_image_size(image_url)
    # 只检测模式：前端只要四角点去画控制点，图不必回传（省 ~400KB 传输）
    if detect_only:
        result = {
            "ok": True, "image": None,
            "points": payload.get("points") or payload.get("crop_points"),
            "width": 0, "height": 0,
            "latency_ms": latency, "error": "",
        }
    else:
        result = {
            "ok": True,
            "image": image_url,
            "points": payload.get("points") or payload.get("crop_points"),
            "width": width,
            "height": height,
            "latency_ms": latency,
            "error": "",
        }
    if cache_key:
        if len(_STRAIGHTEN_CACHE) >= _STRAIGHTEN_CACHE_MAX:
            _STRAIGHTEN_CACHE.pop(next(iter(_STRAIGHTEN_CACHE)))
        _STRAIGHTEN_CACHE[cache_key] = dict(result)
    return result


async def read_plain_text(
    image_data_url: str,
    settings: dict[str, Any] | None = None,
    *,
    answer_only: bool = False,
) -> dict[str, Any]:
    """单题/局部图 → 纯文本（批改、几何、作答转写等入口的 OCR 文本）。

    先用切题引擎（结构化、按题聚合，LaTeX 质量最好），拿不到题再用手写引擎的
    行级结果拼文本（任意图都能出字，不会因"不是试卷"而空手而归）。

    ``answer_only=True`` 只拼学生作答（``answer_text``，来自 elem_type=2 的作答
    元素）—— 作答转写场景要的是笔迹内容，混进题干/选项反而要人工再删。

    返回 ``{ok, text, lines, engine, latency_ms, error}``。**这是叠加式增强**：
    调用方拿到文本后仍会把图交给视觉模型，文本只作参考（题面文字有误时以图为准）。
    """
    settings = settings if settings is not None else load_settings()
    t0 = time.monotonic()
    primary = await read_questions(image_data_url, settings)
    questions = primary.get("questions") or []
    if questions:
        chunks: list[str] = []
        for q in questions:
            answer = str(q.get("answer_text") or "").strip()
            if answer_only:
                if answer:
                    chunks.append(answer)
                continue
            stem = str(q.get("question_text") or "").strip()
            if stem:
                chunks.append(stem)
            options = q.get("options") or {}
            for label in sorted(options):
                body = str(options.get(label) or "").strip()
                if body:
                    chunks.append(f"{label}. {body}")
            if answer:
                chunks.append(f"作答：{answer}")
        text = "\n".join(chunks).strip()
        if text:
            return {
                "ok": True, "text": text, "lines": [],
                "engine": str(primary.get("engine") or ""),
                "latency_ms": int((time.monotonic() - t0) * 1000), "error": "",
            }
        if answer_only:
            # 作答专项：切题引擎没认出作答块 → 直接交回调用方（由它决定是否降级）
            return {
                "ok": False, "text": "", "lines": [],
                "engine": str(primary.get("engine") or ""),
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "error": "未识别到手写作答",
            }

    fallback = await _read_handwriting(image_data_url, settings)
    raw_lines = (fallback.get("raw") or {}).get("lines") or []
    lines = [ln for ln in raw_lines if isinstance(ln, dict)]
    text = "\n".join(
        str(ln.get("text") or "").strip() for ln in lines if str(ln.get("text") or "").strip()
    ).strip()
    return {
        "ok": bool(text and (not answer_only or len(text) >= 4)),
        "text": text if not answer_only or len(text) >= 4 else "",
        "lines": lines,
        "engine": str(fallback.get("engine") or "handwriting"),
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "error": "" if text else (primary.get("error") or fallback.get("error") or "未识别到文字"),
    }


# ─────────────────────────── 主调用 ───────────────────────────


async def read_lines(
    image_data_url: str,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """高精度含位置版（accurate）：逐行文本 + 像素坐标。

    存在的理由是**切题边界**，不是文本质量：切题引擎 `paper_cut_edu` 返回的是
    已经切好的块，切错没有补救入口（真卷实测丢 7 个题号）。行级识别把「题号在
    哪一行」这件事掌握在自己手里，再用 `line_split` 按题号单调递增切题。

    返回 ``{ok, lines, error, engine, latency_ms}``，``lines`` 条目为
    ``{text, left, top, width, height}``（像素坐标，调用方用自己的图尺寸归一化）。
    """
    import httpx

    settings = settings if settings is not None else load_settings()
    _, _, b64 = image_data_url.partition(",")
    if not b64:
        return {"ok": False, "lines": [], "error": "image 数据无效", "engine": "accurate"}
    t0 = time.monotonic()
    try:
        token = await _get_access_token(settings)
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            resp = await client.post(
                _ACCURATE_URL,
                params={"access_token": token},
                data={"image": b64, "recognize_granularity": "small"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        data = resp.json()
    except Exception as exc:  # noqa: BLE001 — 网络/超时统一回退
        return {"ok": False, "lines": [], "error": f"{type(exc).__name__}: {str(exc)[:160]}",
                "engine": "accurate"}

    if isinstance(data, dict) and data.get("error_code"):
        code = data.get("error_code")
        if code in (100, 110, 111, 2):
            _drop_token()
        return {"ok": False, "lines": [],
                "error": f"error_code={code} {str(data.get('error_msg') or '')[:120]}",
                "engine": "accurate"}

    lines: list[dict[str, Any]] = []
    for item in (data.get("words_result") or []) if isinstance(data, dict) else []:
        text = str(item.get("words") or "").strip()
        loc = item.get("location") or {}
        if not text:
            continue
        lines.append({
            "text": text,
            "left": float(loc.get("left") or 0),
            "top": float(loc.get("top") or 0),
            "width": float(loc.get("width") or 0),
            "height": float(loc.get("height") or 0),
        })
    return {
        "ok": bool(lines),
        "lines": lines,
        "error": "" if lines else "未识别到文字行",
        "engine": "accurate",
        "latency_ms": int((time.monotonic() - t0) * 1000),
    }


async def read_questions(image_data_url: str, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """读一页/一题图片 → {ok, questions, error, engine}。网络/配额/解析失败全部收进 error。

    questions 条目见各引擎归一化函数；raw 保留原始响应（遥测与排障用）。
    引擎按 ``resolve_engine`` 路由：千帆单串 Key → unlimited-ocr；AK/SK → 切题。
    """
    settings = settings if settings is not None else load_settings()
    engine = resolve_engine(settings)
    if engine == "qianfan_unlimited":
        result = await _read_qianfan(image_data_url, settings)
    elif engine == "paper_cut_vlm":
        result = await _read_paper_cut_vlm(image_data_url, settings)
        # 旧应用未绑定 vlm 接口（error 6）→ 降级同步切题引擎
        if not result.get("ok") and f"error_code={_ERR_NO_PERMISSION} " in f"{result.get('error')} ":
            fallback = await _read_paper_cut(image_data_url, settings)
            fallback["error"] = f"paper_cut_vlm 无权限已降级 paper_cut_edu | {fallback.get('error', '')}".strip()
            result = fallback
    else:
        result = await _read_paper_cut(image_data_url, settings)
    # 统一补字段（两引擎各自的返回已有部分字段）
    result.setdefault("engine", engine)
    result.setdefault("latency_ms", 0)
    result.setdefault("paper_title", "")
    return result


async def _read_paper_cut(image_data_url: str, settings: dict[str, Any]) -> dict[str, Any]:
    """paper_cut_edu 试卷切题引擎：aip 端点 + access_token。"""
    width, height = _decode_image_size(image_data_url)
    _, _, b64 = image_data_url.partition(",")
    if not b64:
        return {"ok": False, "questions": [], "raw": None, "error": "image 数据无效", "engine": "paper_cut_edu"}
    t0 = time.monotonic()
    try:
        import httpx

        token = await _get_access_token(settings)
        form = {
            "image": b64,
            "language_type": "CHN_ENG",
            "words_type": str(settings.get("words_type") or "handprint_mix"),
            "splice_text": "true" if settings.get("splice_text", True) else "false",
            "enhance": "true" if settings.get("enhance") else "false",
        }
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            # aip 偶发连接重置（实测 ReadError 空消息）——重试一次再判失败
            last_exc: Exception | None = None
            data: dict[str, Any] = {}
            for attempt in range(2):
                try:
                    resp = await client.post(
                        _CUT_URL,
                        params={"access_token": token},
                        data=form,
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    data = resp.json()
                    last_exc = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if attempt == 0:
                        await asyncio.sleep(1.0)
            if last_exc is not None:
                raise last_exc
    except Exception as exc:  # noqa: BLE001 — 网络/超时/HTTP 层错误统一回退
        return {"ok": False, "questions": [], "raw": None,
                "error": f"{type(exc).__name__}: {str(exc)[:160]}", "engine": "paper_cut_edu"}
    if isinstance(data, dict) and data.get("error_code"):
        code = data.get("error_code")
        # 切题无权限（应用未开通，error 6）→ 降级手写识别引擎（应用默认有权限）
        if code == _ERR_NO_PERMISSION and settings.get("fallback_to_handwriting", True):
            result = await _read_handwriting(image_data_url, settings)
            result["error"] = f"paper_cut_edu 无权限已降级 handwriting | {result.get('error', '')}".strip()
            return result
        error = f"error_code={code} {str(data.get('error_msg') or '')[:120]}"
        # token 类错误（100+/110/111）清缓存让下次重取
        if code in (100, 110, 111, 2):
            _drop_token()
        return {"ok": False, "questions": [], "raw": data, "error": error, "engine": "paper_cut_edu"}
    if not isinstance(data, dict):
        return {"ok": False, "questions": [], "raw": None, "error": "响应非 JSON 对象", "engine": "paper_cut_edu"}
    questions = normalize_qus_result(data, width, height)
    return {"ok": bool(questions), "questions": questions, "raw": data,
            "paper_title": extract_paper_title(data),
            "error": "" if questions else "未识别到题目", "engine": "paper_cut_edu",
            "latency_ms": int((time.monotonic() - t0) * 1000)}


# ─────────────────────── 引擎 3：paper_cut_vlm（多模态切题） ───────────────────────

def _px_to_norm_xywh(box: Any, width: int, height: int) -> list[float] | None:
    """像素 [x, y, w, h] → 归一化 [x, y, w, h]。宽高未知（0）时原样返回。"""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        x, y, w, h = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return [x, y, w, h]
    return [round(x / width, 4), round(y / height, 4), round(w / width, 4), round(h / height, 4)]


def normalize_vlm_result(raw: dict[str, Any], width: int, height: int) -> list[dict[str, Any]]:
    """paper_cut_edu_vlm 结果归一化（2026-12-04 实测形态）。

    qus_result[]: {qus_id, location: {qus_location: [x,y,w,h] 像素},
                   qus_elements: {qus_words 题干(LaTeX), qus_choices: [{choices_label,
                   choices_text, choices_box}], qus_ans: [{ans_words, ans_location}],
                   qus_media, subQs}}
    输出条目与 normalize_qus_result 同契约：question_text/options/answer_text/
    bbox/answer_bbox/confidence/qus_type。
    """
    questions: list[dict[str, Any]] = []
    for q in raw.get("qus_result") or []:
        if not isinstance(q, dict):
            continue
        elements = q.get("qus_elements") or {}
        stem = str(elements.get("qus_words") or "").strip()
        if not stem or _is_layout_noise(stem):
            continue
        choices = elements.get("qus_choices") or []
        options: dict[str, str] = {}
        for c in choices:
            if isinstance(c, dict) and str(c.get("choices_label") or "").strip():
                options[str(c["choices_label"]).strip()] = str(c.get("choices_text") or "").strip()
        answers = elements.get("qus_ans") or []
        answer_text = str(answers[0].get("ans_words") or "").strip() if answers else ""
        answer_bbox = None
        if answers:
            answer_bbox = _px_to_norm_xywh(answers[0].get("ans_location"), width, height)
        if options:
            qus_type = "choice"
        elif answers or elements.get("subQs"):
            qus_type = "qa"
        else:
            qus_type = "other"
        questions.append({
            "question_text": stem,
            "options": options,
            "answer_text": answer_text,
            "bbox": _px_to_norm_xywh((q.get("location") or {}).get("qus_location"), width, height),
            "answer_bbox": answer_bbox,
            "confidence": 0.9,  # VLM 引擎无逐题置信度字段，实测质量高取常数
            "qus_type": qus_type,
        })
    return questions


async def _read_paper_cut_vlm(image_data_url: str, settings: dict[str, Any]) -> dict[str, Any]:
    """paper_cut_edu_vlm 多模态切题引擎：create_task + get_result 异步轮询。

    error 6（应用未绑定该接口）自动降级 paper_cut_edu 同步引擎。
    """
    width, height = _decode_image_size(image_data_url)
    _, _, b64 = image_data_url.partition(",")
    if not b64:
        return {"ok": False, "questions": [], "raw": None, "error": "image 数据无效", "engine": "paper_cut_vlm"}
    t0 = time.monotonic()
    poll_interval = float(settings.get("vlm_poll_interval_s") or 2.0)
    poll_timeout = float(settings.get("vlm_poll_timeout_s") or 60.0)
    try:
        import httpx

        token = await _get_access_token(settings)
        body = {"image": b64}
        if settings.get("enhance"):
            body["enhance"] = True
        async with httpx.AsyncClient(timeout=float(settings.get("timeout_s") or 30.0), trust_env=False) as client:
            # aip 偶发连接重置（实测 ReadError 空消息）——重试一次再判失败
            last_exc: Exception | None = None
            data = None
            for attempt in range(2):
                try:
                    resp = await client.post(_VLM_CREATE_URL, params={"access_token": token}, json=body)
                    data = resp.json()
                    last_exc = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if attempt == 0:
                        await asyncio.sleep(1.0)
            if last_exc is not None:
                raise last_exc
            if isinstance(data, dict) and data.get("error_code"):
                return {"ok": False, "questions": [], "raw": data,
                        "error": f"error_code={data['error_code']} {str(data.get('error_msg') or '')[:120]}",
                        "engine": "paper_cut_vlm"}
            task_id = str((data.get("result") or {}).get("task_id") or "")
            if not task_id:
                return {"ok": False, "questions": [], "raw": data,
                        "error": "create_task 未返回 task_id", "engine": "paper_cut_vlm"}
            deadline = time.monotonic() + poll_timeout
            while True:
                await asyncio.sleep(poll_interval)
                poll = await client.post(
                    _VLM_RESULT_URL,
                    params={"access_token": token},
                    json={"task_id": task_id},
                )
                data = poll.json()
                result = data.get("result") or {}
                status = str(result.get("status") or "")
                # 轮询期 error_code 50/60 = Pending/Running（实测外层也带该码），非致命
                code = data.get("error_code")
                if code not in (None, 0, "0", 50, "50", 60, "60") and status not in ("Pending", "Running"):
                    return {"ok": False, "questions": [], "raw": data,
                            "error": f"error_code={code} {str(data.get('error_msg') or '')[:120]}",
                            "engine": "paper_cut_vlm"}
                if status == "Success":
                    break
                if status == "Failed":
                    return {"ok": False, "questions": [], "raw": data,
                            "error": f"vlm 任务失败 err_code={result.get('err_code')}",
                            "engine": "paper_cut_vlm"}
                if time.monotonic() > deadline:
                    return {"ok": False, "questions": [], "raw": data,
                            "error": f"vlm 轮询超时（>{poll_timeout:.0f}s, status={status or 'unknown'}）",
                            "engine": "paper_cut_vlm"}
    except Exception as exc:  # noqa: BLE001 — 网络/超时/HTTP 层错误统一回退
        return {"ok": False, "questions": [], "raw": None,
                "error": f"{type(exc).__name__}: {str(exc)[:160]}", "engine": "paper_cut_vlm"}
    result = data.get("result") or {}
    questions = normalize_vlm_result(result, width, height)
    return {"ok": bool(questions), "questions": questions, "raw": data,
            "error": "" if questions else "未识别到题目", "engine": "paper_cut_vlm",
            "paper_title": str(result.get("paper_title") or result.get("paperName") or ""),
            "latency_ms": int((time.monotonic() - t0) * 1000)}


# ─────────────────────────── 通道遥测 ───────────────────────────

#: 双通道 A/B 的量化依据：每次读题追加一条
#: {ts, channel, source, ok, n_problems, latency_ms, error, fallback}
#: 落 data/user/telemetry/reader_channel.jsonl（2MB 轮转，静默失败）。
_MAX_RECORD_BYTES = 2 * 1024 * 1024


def log_reader_event(
    *,
    channel: str,
    source: str,
    ok: bool,
    n_problems: int,
    latency_ms: int,
    error: str = "",
    fallback: bool = False,
    engine: str = "",
) -> None:
    try:
        base = os.environ.get("DEEPTUTOR_HOME") or "."
        target = Path(base) / "data" / "user" / "telemetry" / "reader_channel.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and target.stat().st_size >= _MAX_RECORD_BYTES:
            target.replace(target.with_suffix(".jsonl.1"))
        record = {
            "ts": round(time.time(), 3),
            "channel": str(channel or "")[:24],
            "source": str(source or "")[:24],
            "engine": str(engine or "")[:24],
            "ok": bool(ok),
            "n_problems": int(n_problems),
            "latency_ms": int(latency_ms),
            "error": str(error or "")[:160],
            "fallback": bool(fallback),
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — 遥测绝不挡主链路
        logger.debug("reader channel telemetry write failed", exc_info=True)


__all__ = [
    "DEFAULT_SETTINGS",
    "SETTINGS_NAME",
    "is_bearer_key",
    "is_configured",
    "load_settings",
    "save_settings",
    "resolve_engine",
    "resolve_reader_channel",
    "read_questions",
    "read_plain_text",
    "straighten_image",
    "normalize_qus_result",
    "normalize_vlm_result",
    "parse_qianfan_blocks",
    "group_qianfan_blocks",
    "normalize_handwriting_lines",
    "log_reader_event",
]
