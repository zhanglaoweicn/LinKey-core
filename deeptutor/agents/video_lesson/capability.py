"""Video lesson capability: a Remotion explainer the learner plays in the browser."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.core.trace import merge_trace_metadata
from deeptutor.i18n import StatusI18n
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.stream_bus import StreamBus

logger = logging.getLogger(__name__)

#: 交接提示词里的题面分隔标记。五个入口统一写成「指令\n\n题目：题干」。
_QUESTION_MARK_RE = re.compile(r"(?:^|\n)[ \t]*(?:题目|问题|Question)\s*[:：][ \t]*", re.IGNORECASE)
#: 标记前出现这些词，才认定前半段是「生成指令」而不是题干的一部分。
#: 只认明确的生成意图（课件/视频/动画/讲解/复盘…），不认泛泛的「请」——
#: 「请阅读下面的材料。\n题目：」这类真题干里的「题目：」不能被切掉。
_INSTRUCTION_HINT_RE = re.compile(
    r"课件|视频|动画|图示|画图|讲解|讲这道题|解题|复盘|先讲思路|微课|lesson|video|explain|animate",
    re.IGNORECASE,
)
#: 没有 `题目：` 标记时的兜底：只删开头这几类明确的整句指令行。
_INSTRUCTION_LINE_RE = re.compile(
    r"^[ \t]*(?:请把这道题|请用动画|请用图示|请一步一步讲|请复盘|先讲思路|Turn this problem|Explain this problem)",
    re.IGNORECASE,
)
#: 标记出现在这么靠后的位置，基本是题干内部自带的，不当作分隔点。
_MAX_INSTRUCTION_PREFIX = 600

#: 生成完成后后台上传题目课件到公共题库；任务引用保留避免被 GC。
_PROBLEM_CONTRIB_TASKS: set[asyncio.Task] = set()


def _schedule_problem_contribution(
    artifacts_dir: Path, *, question: str, figure_hash: str = ""
) -> None:
    """Best-effort background upload of a generated problem lesson."""
    try:
        from deeptutor.services.feature_flags import feature_enabled

        if not feature_enabled("cloud_courseware_share"):
            return
        from deeptutor.services.problem_lesson_bank import contribute_problem_lesson
    except Exception:  # noqa: BLE001
        return

    async def _run() -> None:
        try:
            await contribute_problem_lesson(
                artifacts_dir,
                question=question,
                figure_hash=figure_hash,
            )
        except Exception as exc:  # noqa: BLE001 — background upload must never leak
            logger.info("problem lesson background upload failed: %s", str(exc)[:160])

    try:
        task = asyncio.create_task(_run())
    except RuntimeError:
        # No running loop (e.g. sync test harness): upload is optional.
        return
    except Exception:  # noqa: BLE001
        return
    _PROBLEM_CONTRIB_TASKS.add(task)
    task.add_done_callback(_PROBLEM_CONTRIB_TASKS.discard)


async def _emit_question_bank_hit(
    hit: dict[str, Any],
    *,
    stream: StreamBus,
    usage: UsageTracker,
    source: str,
) -> None:
    """Emit an already-existing cloud problem lesson (no generation)."""
    title = str(hit.get("title") or "").strip() or "题目讲解"
    hit_meta = hit.get("meta") if isinstance(hit.get("meta"), dict) else {}
    summary = str(hit_meta.get("summary") or "").strip()
    duration_s = int(hit.get("duration_s") or hit_meta.get("duration_s") or 0)
    await stream.progress(
        message="题库已有同题讲解，无需重新生成，正在直接播放。",
        source=source,
        stage="render_output",
    )
    await emit_capability_result(
        stream,
        {
            "response": summary or "题库已有同题讲解，已直接为你打开，无需重新生成。",
            "title": title,
            "artifacts": [
                {
                    "type": "html",
                    "url": str(hit.get("player_url") or ""),
                    "filename": "lesson.html",
                    "content_type": "text/html",
                    "label": title,
                }
            ],
            "code": {"language": "tsx", "content": ""},
            "citations": (
                hit_meta.get("citations")
                if isinstance(hit_meta.get("citations"), list)
                else []
            ),
            "render": {
                "attempts": [],
                "duration_seconds": duration_s,
                "narrated": True,
                "cached": "question_bank",
            },
            "question_bank": {
                "hit": True,
                "lesson_id": str(hit.get("lesson_id") or ""),
                "question_hash": str(hit.get("question_hash") or ""),
                "source": "question_bank",
                "no_generation": True,
            },
            "timings": {"code_generation": 0.0, "render_check": 0.0},
        },
        source=source,
        usage=usage,
    )


def clean_question_text(message: str) -> str:
    """从交接提示词里取出**纯题面**。

    五个入口都把「生成指令 + 题目：题干」拼成一条消息发下来，原实现整条当
    题面：课件标题取前 60 字会取到"请把这道题做成一段视频…"，同题缓存键也
    随指令文案变化——同一个入口改了措辞，缓存就全 miss；不同入口措辞不同，
    同一道题会被生成两遍。

    宁可少剥不可剥错：判断不了就原样返回。切错了题干会缺条件，比标题难看
    严重得多（2026-12-11 读题截断事故的同一条教训）。
    """
    text = str(message or "").strip()
    if not text:
        return ""
    # 交接可能叠了两层：对话里点"继续生成课件"时，题面本身已经是一条带指令
    # 的消息。循环剥到不能再剥为止（最多 3 层，防止病态输入）。
    for _ in range(3):
        m = _QUESTION_MARK_RE.search(text)
        if not m or m.start() > _MAX_INSTRUCTION_PREFIX:
            break
        tail = text[m.end():].strip()
        if len(tail) < 4 or not _INSTRUCTION_HINT_RE.search(text[: m.start()]):
            break
        text = tail
    # 没有标记：只删开头连续的指令行。删空了说明整条都是指令（没有题面），
    # 退回原文比返回空串安全。
    lines = text.splitlines()
    i = 0
    while i < len(lines) and (not lines[i].strip() or _INSTRUCTION_LINE_RE.match(lines[i])):
        i += 1
    stripped = "\n".join(lines[i:]).strip()
    if len(stripped) >= 4:
        return stripped
    return text


# 低配机同时跑两段 Remotion/LLM 会互相拖慢；进程内串行，后来者排队。
_VIDEO_SEM = asyncio.Semaphore(1)
_METRICS_LOCK = threading.Lock()
MAX_ATTEMPTS = 3
# Rounds of "your layout collides here" feedback after a lesson already builds.
# 2026-12-05：从 2 收到 1。一次布局修复足够覆盖绝大多数重叠；第二次修复
# 往往是在重写整份 15KB TSX，收益低、耗时高（真机出现过 5–10 分钟）。
MAX_LAYOUT_ROUNDS = 1
# 2026-11-17：实测 3D 题会因修复轮反复重写 15KB 代码拖到 15 分钟。给整条管线
# 一个总预算：到点后若已有可播放版本就直接交付，不再继续"打磨"；预算耗尽且
# 无可用版本则明确报错并建议改用画图讲解。环境变量可覆盖（测试用）。
import os as _os

TOTAL_BUDGET_S = float(_os.environ.get("DEEPTUTOR_VIDEO_LESSON_BUDGET_S") or 600)
# 修复轮的单次调用上限：修复只是局部改动，超过 2.5 分钟基本是在跑偏。
REPAIR_CALL_TIMEOUT_S = float(_os.environ.get("DEEPTUTOR_VIDEO_REPAIR_TIMEOUT_S") or 240)
# 首轮生成本身也可能挂很久：给它一个较宽的上限，但仍受总预算约束。
FIRST_CALL_TIMEOUT_S = float(_os.environ.get("DEEPTUTOR_VIDEO_FIRST_TIMEOUT_S") or 300)
# 首轮超时后的重试用例：给完整的一次生成上限（而不是修复轮的 150 s）。
RETRY_CALL_TIMEOUT_S = float(_os.environ.get("DEEPTUTOR_VIDEO_RETRY_TIMEOUT_S") or 300)


_CACHE_DIR_NAME = "_cache"

#: 电学题必须用 <Circuit>；命中题干关键词但代码没引用时触发一轮修复。
_CIRCUIT_WORDS = (
    "电路", "电阻", "电源", "电流", "电压", "电功率", "欧姆", "串联", "并联",
    "灯泡", "电表", "电流表", "电压表", "滑动变阻器",
)


def _circuit_rule_issue(question: str, code: str) -> str:
    text = str(question or "")
    if not any(word in text for word in _CIRCUIT_WORDS):
        return ""
    # 必须真的 import 并渲染 <Circuit>；只在注释里提一句不算。
    import re as _re

    stripped = _re.sub(r"/\*.*?\*/", "", code, flags=_re.S)
    stripped = _re.sub(r"//[^\n]*", "", stripped)
    imported = bool(_re.search(r"import[^;]*\bCircuit\b", stripped))
    rendered = bool(_re.search(r"<\s*Circuit\b", stripped))
    if imported and rendered:
        return ""
    return (
        "这道题是电学题：必须 import 并使用 kit 的 <Circuit> 组件画电路，"
        "禁止自己写电池/电阻/灯泡/开关/电表的图形。"
    )


#: 光学题必须用 <Optics>；与 Circuit 同一条确定性闸门（2026-11-24）。
_OPTICS_WORDS = (
    "透镜", "焦距", "物距", "像距", "实像", "虚像", "平面镜", "光的反射",
    "光的折射", "反射定律", "折射定律", "折射角", "入射角", "折射率", "全反射",
    "光路", "光屏", "主光轴", "照相机", "投影仪", "放大镜",
)


def _optics_rule_issue(question: str, code: str) -> str:
    """题干命中光学词、代码却没有 import+渲染 <Optics> → 返回可修复错误。"""
    text = str(question or "")
    if not any(word in text for word in _OPTICS_WORDS):
        return ""
    import re as _re

    stripped = _re.sub(r"/\*.*?\*/", "", code, flags=_re.S)
    stripped = _re.sub(r"//[^\n]*", "", stripped)
    imported = bool(_re.search(r"import[^;]*\bOptics\b", stripped))
    rendered = bool(_re.search(r"<\s*Optics\b", stripped))
    if imported and rendered:
        return ""
    return (
        "这道题是光学题（透镜/平面镜/折射）：必须 import 并使用 kit 的 <Optics> 组件，"
        "只给 focal/objectDistance/objectHeight（或 n1/n2/incidence），"
        "禁止自己画透镜、光线或像。"
    )


_FORCE_SPEC_WORDS = (
    "受力分析", "受力图", "受力示意", "画出受力", "斜面上", "斜面", "摩擦力",
    "浮力", "支持力", "共点力", "力的合成", "力的分解", "正交分解", "平衡力",
)
_SOLID_SPEC_WORDS = (
    "正方体", "长方体", "三棱锥", "四面体", "空间向量", "立体几何", "二面角",
    "异面直线", "棱锥", "棱柱", "外接球", "内切球",
)
_PLOT_SPEC_WORDS = (
    "函数图像", "函数图象", "画出函数", "画出下列函数", "抛物线", "一次函数",
    "二次函数", "反比例函数", "速度时间图像", "速度与时间图像", "路程与时间图像",
)
_GEOMETRY_SPEC_WORDS = (
    "全等三角形", "相似三角形", "平行四边形", "等腰三角形", "等边三角形",
    "直角三角形", "证明", "求证", "角平分线", "切线长",
)
_PEDIGREE_SPEC_WORDS = ("遗传系谱", "系谱图", "家族遗传", "遗传病系谱")


def _spec_rule_issue(question: str, spec: dict | None) -> str:
    """Scene-spec 版的图形组件约束：命中题干但 spec 没用对应 block 时定向修复。"""
    if not isinstance(spec, dict):
        return ""
    types = {
        str(block.get("type") or "")
        for scene in (spec.get("scenes") or [])
        if isinstance(scene, dict)
        for block in (scene.get("blocks") or [])
        if isinstance(block, dict)
    }
    text = str(question or "")
    if "【生物读图检查】" in text:
        import re as _re
        spoken = "".join(str(row.get("text") or "") for row in spec.get("narration", []) if isinstance(row, dict))
        if _re.search("只能来自|只能动用|唯一来源|只有夜间.{0,12}才", spoken):
            return "区分合理推测与唯一来源，呼吸产生的二氧化碳也可能被利用。"
        if _re.search("没有标注.{0,6}刻度|没有数值刻度", str(spec)):
            return "定性读图不能据此推断原图缺少刻度。"
    if "滴定" in text and "【化学讲解检查】" in text:
        import re as _re
        spoken = "".join(str(row.get("text") or "") for row in spec.get("narration", []) if isinstance(row, dict))
        if "【终点检查】" in text and "酚酞" in spoken and not _re.search("第一终点|第一个终点|碳酸氢|第一步中和", spoken):
            return "碳酸盐滴定须区分两次中和的终点，不能不说明终点而直接推荐酚酞。"
        if _re.search("容量瓶[^。]{0,28}不能直接加水", spoken):
            return "区分直接溶解固体与加水定容，不能笼统禁止容量瓶内加水。"
        if _re.search("(?:甲基橙|指示剂|酚酞)[^。]{0,16}终点附近滴加", spoken):
            return "指示剂应在开始滴定前加入，临近终点缓慢加入的是滴定剂。"

    if any(s.get("physicsDemo") == "circuit" for s in (spec.get("scenes") or []) if isinstance(s, dict)):
        return ""
    if any(word in text for word in _CIRCUIT_WORDS) and "circuit" not in types:
        return "这道题是电学题：scenes 里必须有一个 block type=circuit，用 parts 描述电路。"
    if any(word in text for word in _OPTICS_WORDS) and "optics" not in types:
        return "这道题是光学题：scenes 里必须有一个 block type=optics。"
    if any(word in text for word in _FORCE_SPEC_WORDS) and "force" not in types:
        return (
            "这道题是力学受力题：scenes 里必须有一个 block type=force，"
            "用 surface/body/forces 画受力图（dir 用语义方向，mag 用同一单位）。"
        )
    if any(word in text for word in _SOLID_SPEC_WORDS) and "solid" not in types:
        return (
            "这道题是立体几何/空间向量题：scenes 里必须有一个 block type=solid，"
            "用 points/edges/faces/view 画 3D 线框，不能用纯文字公式代替图形。"
        )
    if any(word in text for word in _PLOT_SPEC_WORDS) and "plot" not in types:
        return (
            "这道题需要函数/关系图像：scenes 里必须有一个 block type=plot，"
            "给出 xRange/yRange 和升序采样点 series；不能只写公式文字。"
        )
    if any(word in text for word in _GEOMETRY_SPEC_WORDS) and "geometry" not in types and "solid" not in types:
        return (
            "这道题是平面几何/证明题：scenes 里必须有一个 block type=geometry，"
            "用精确坐标画点、线段、圆和标注；不能用纯文字代替图形。"
        )
    if any(word in text for word in _PEDIGREE_SPEC_WORDS) and "pedigree" not in types:
        return (
            "这道题是遗传系谱题：scenes 里必须有一个 block type=pedigree，"
            "用 individuals/unions 画系谱图。"
        )
    return ""


def _fingerprint(
    text: str, language: str, model: str, figure_hash: str = "", salt: str = ""
) -> str:
    """同一道题 + 同一语言 + 同一模型 + 同一版 prompt/kit → 同一个键。

    题面文字相同但配图不同（换了一张图的同文字题）不算同一课，图片内容的
    哈希参与精确键；相似键同理——图不同，数字归一化也救不了。
    """
    from deeptutor.agents.video_lesson.runtime import ASSETS_DIR

    h = hashlib.sha256()
    h.update(text.strip().encode("utf-8"))
    h.update(b"|" + language.encode("utf-8"))
    h.update(b"|" + model.encode("utf-8"))
    if figure_hash:
        h.update(b"|" + figure_hash.encode("utf-8"))
    if salt:
        h.update(b"|salt:" + salt.encode("utf-8"))
    for rel in ("kit.tsx", "build.mjs", "scene_spec.tsx", "figures.tsx", "study_board.html", "../runtime.py", "../../../services/bisector_lab.py", "../../../services/incline_lab.py", "../../../services/physics_labs.py", "../../../services/subject_activities.py", "../director.py", "../animation_library.py", "../lesson_writer.py", "../lesson_spec.py", "../narration.py", "../physics_movie.py", "../process_movie.py", "../rate_movie.py", "../../../services/rate_problems.py", "../beats.py"):
        try:
            h.update((ASSETS_DIR / rel).read_bytes())
        except OSError:
            pass
    for lang in ("zh", "en"):
        for name in ("lesson_writer.yaml", "scene_spec.md", "teaching_review.yaml"):
            try:
                h.update((ASSETS_DIR.parent / "prompts" / lang / name).read_bytes())
            except OSError:
                pass
    return h.hexdigest()[:20]


_NUMBER_RE = re.compile(
    r"\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?"  # 整数/小数/分数，如 3、1.2、3/5
    r"|(?<=[\d.])/\d+(?:\.\d+)?"  # 紧跟在数字后的 /分母，如 1/2
)


def _normalize_numbers(text: str) -> str:
    """把题干里的数字（整数/小数/分数）统一替换成占位符 `#`，其余结构原样保留。

    目的：换数字的同型题（``3/5`` → ``7/9``）归一化后相同，可复用同类讲解。
    只归一化数字，不触碰运算符、文字、标点，避免跨知识点误命中。
    """
    return _NUMBER_RE.sub("#", str(text or ""))


def _normalized_fingerprint(
    text: str, language: str, model: str, figure_hash: str = "", salt: str = ""
) -> str:
    """换数字同型题的稳定键：数字归一化后再走与 ``_fingerprint`` 相同的哈希。

    仅用于**查找**相似缓存；命中后仍写回原题到 meta，供用户判断是否可用。
    与精确键不同源（归一化后的内容不同），不会污染精确缓存。
    """
    return _fingerprint(_normalize_numbers(text), language, model, figure_hash, salt)


def _cache_dir(paths: Any, key: str) -> Path:
    return paths.get_agent_dir("video_lesson") / _CACHE_DIR_NAME / key


def _prune_cache(root: Path, keep: int = 200) -> None:
    """同题缓存最多保留 200 份（约 250 MB），按最近使用时间淘汰。"""
    try:
        entries = sorted(
            (p for p in root.iterdir() if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return
    for stale in entries[keep:]:
        shutil.rmtree(stale, ignore_errors=True)


async def _try_reuse_cache(
    question: str,
    language: str,
    model: str,
    paths: Any,
    base_dir: Path,
    stream: StreamBus,
    i18n: StatusI18n,
    usage: UsageTracker,
    figure_hash: str = "",
    salt: str = "",
    personalized: bool = False,
    library_fingerprint: str = "",
) -> str | None:
    """Exact-match cache reuse only.

    The old numeric-normalized "similar" cache could reuse a lesson whose
    worked numbers, options or final answer belonged to a different question.
    That is a teaching-correctness risk, so question lessons now reuse only an
    exact (question + language + model + figure + prompt/version/KB) match.
    """
    key = _fingerprint(question, language, model, figure_hash, salt)
    cached = _cache_dir(paths, key)
    if not ((cached / "lesson.html").is_file() and (cached / "meta.json").is_file()):
        return None
    try:
        meta = json.loads((cached / "meta.json").read_text(encoding="utf-8"))
        if library_fingerprint:
            from deeptutor.services import student_kb
            binding = student_kb.scope.get()
            if binding is not None:
                if not binding or meta.get("kb_fingerprint") != library_fingerprint:
                    return None
                if not await asyncio.to_thread(student_kb.cache_valid, binding, meta):
                    return None
        (base_dir / "artifacts").mkdir(parents=True, exist_ok=True)
        shutil.copy2(cached / "lesson.html", base_dir / "artifacts" / "lesson.html")
        shutil.copy2(cached / "meta.json", base_dir / "artifacts" / "meta.json")
        for name in ("lesson-spec.json", "voice.ts", "lesson-delivery.json", "lesson-timeline.json"):
            if (cached / name).is_file():
                (base_dir / "source").mkdir(exist_ok=True)
                shutil.copy2(cached / name, base_dir / "source" / name)
        if not personalized and not meta.get("citations") and str(meta.get("content_type") or "").strip().lower() == "problem":
            _schedule_problem_contribution(
                base_dir / "artifacts", question=question, figure_hash=figure_hash
            )
        page = base_dir / "artifacts" / "lesson.html"
        rel = page.resolve().relative_to(paths.user_data_dir.resolve()).as_posix()
        await stream.progress(
            message=i18n.t("cached", "同一道题讲过，直接复用上次的讲解。"),
            source="video_lesson",
            stage="render_output",
        )
        await emit_capability_result(
            stream,
            {
                "response": str(meta.get("summary") or ""),
                "title": str(meta.get("title") or ""),
                "artifacts": [
                    {
                        "type": "html",
                        "url": f"/files/outputs/{rel}",
                        "filename": "lesson.html",
                        "content_type": "text/html",
                        "label": str(meta.get("title") or ""),
                    }
                ],
                "code": {"language": "tsx", "content": ""},
                "citations": meta.get("citations") or [],
                "render": {
                    "attempts": [],
                    "duration_seconds": int(meta.get("duration_s") or 0),
                    "narrated": True,
                    "cached": "exact",
                    "narration": meta.get("narration") or {},
                },
                "timings": {"code_generation": 0.0, "render_check": 0.0},
            },
            source="video_lesson",
            usage=usage,
        )
        return "exact"
    except (OSError, ValueError, KeyError):
        return None


def _board_solve_prompt(question: str, language: str) -> tuple[str, str]:
    """轻量解题的 (system, user) 提示词：复用 deep_solve 的 lean 版，一轮出「答案 + 编号步骤」。

    这是「秒出板书页」的步骤来源：动画课件生成太慢（中位 4 分钟），先用一次
    轻量 LLM 调用（约 2~5 秒）拿到「答案 + 3-5 步编号推导」，立即渲染成板书，
    动画在后台继续跑。返回空 system 时调用方应跳过板书（提示词缺失不阻塞动画）。
    """
    lang = "zh" if str(language or "").lower().startswith("zh") else "en"
    system = ""
    try:
        from importlib import resources

        from deeptutor.capabilities import solve as _solve_pkg

        prompt_path = resources.files(_solve_pkg).joinpath("prompts", lang, "system_lean.md")
        if prompt_path.is_file():
            system = prompt_path.read_text(encoding="utf-8").strip()
    except Exception:  # pragma: no cover - 提示词缺失不该阻塞课件生成
        return "", ""
    user = f"请讲解这道题：\n{question}"
    return system, user


async def _emit_board_steps(
    question: str,
    language: str,
    stream: StreamBus,
    llm_config: Any,
) -> str:
    """轻量解题并把板书 Markdown 作为 content 事件发出；返回板书全文，失败返回 ""。

    source 固定 ``video_lesson``、stage 固定 ``board``，前端据此识别「板书内容」
    并用现有步骤抽取器渲染板书页。动画管线与板书解耦：这里失败不影响动画。
    返回全文而不只是 bool：泄露审计要用板书第一行的最终答案当基准
    （``leak_check.extract_answer``），审计拿不到答案时按失败开放跳过。
    """
    system, user = _board_solve_prompt(question, language)
    if not system:
        return ""
    try:
        from deeptutor.services.llm.factory import complete

        text = await asyncio.wait_for(
            complete(
                user,
                system_prompt=system,
                model=getattr(llm_config, "model", None),
                api_key=getattr(llm_config, "api_key", None),
                base_url=getattr(llm_config, "base_url", None),
                api_version=getattr(llm_config, "api_version", None),
                reasoning_effort="low",
            ),
            timeout=30,
        )
    except Exception:  # noqa: BLE001 - 板书是增强，失败回退纯进度条
        return ""
    text = str(text or "").strip()
    if not text:
        return ""
    await stream.content(
        text,
        source="video_lesson",
        stage="board",
        metadata={
            "trace_kind": "board",
            "trace_layer": "board",
            "question": str(question or "").strip(),
        },
    )
    return text


class VideoLessonCapability(TurnCapability):
    manifest = builtin_capability_manifest("video_lesson")

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        """串行执行 + 记录耗时/成功率；失败原因仍由原管线抛出。"""
        from deeptutor.services.feature_flags import feature_enabled

        if not feature_enabled("problem_video_lesson_generation"):
            raise RuntimeError(
                "问题视频课件生成已在本地开关中关闭（LINKEY_ENABLE_PROBLEM_VIDEO_LESSON_GENERATION）"
            )
        from deeptutor.agents.video_lesson.jobs import JobStore
        from deeptutor.services.path_service import get_path_service

        # 任务账本是旁路：SQLite 坏了也不能挡视频生成。
        store = None
        job_id = ""
        try:
            store = JobStore(
                get_path_service().get_agent_dir("video_lesson") / "jobs.sqlite3"
            )
            store.recover_stale()
            job_id = store.create(
                turn_id=str(context.metadata.get("turn_id", "") or ""),
                session_id=str(context.session_id or ""),
            )
            context.metadata["_video_job_id"] = job_id
        except Exception:  # noqa: BLE001
            store = None
            job_id = ""

        def journal(**fields: Any) -> None:
            if store is None or not job_id:
                return
            try:
                store.update(job_id, **fields)
            except Exception:  # noqa: BLE001 — 旁路失败不影响生成
                pass

        if _VIDEO_SEM.locked():
            journal(
                status="queued",
                stage="queued",
                message="waiting for the previous video lesson",
            )
            await stream.progress(
                message="前面还有视频课件在生成，正在排队，轮到你后会自动开始。",
                source=self.name,
                stage="queued",
            )
        async with _VIDEO_SEM:
            started = time.monotonic()
            status = "success"
            error = ""
            journal(status="running", stage="generating", progress=0.05)
            try:
                await self._run_locked(context, stream)
            except asyncio.CancelledError:
                status = "cancelled"
                error = "cancelled"
                journal(status="cancelled", stage="cancelled", error=error)
                raise
            except Exception as exc:  # noqa: BLE001 — 记录后原样抛出
                status = "failed"
                error = str(exc)[:300]
                journal(status="failed", stage="failed", error=error)
                raise
            else:
                journal(
                    status="done",
                    stage="done",
                    progress=1.0,
                    error="",
                    meta={
                        "duration_s": round(time.monotonic() - started, 2),
                        "cache_hit": str(context.metadata.get("_video_cache_hit", "miss")),
                        "board_shown": bool(context.metadata.get("_video_board_shown", False)),
                    },
                )
            finally:
                _record_video_metric(
                    duration_s=round(time.monotonic() - started, 2),
                    status=status,
                    error=error,
                    session_id=str(context.session_id or ""),
                    turn_id=str(context.metadata.get("turn_id", "") or ""),
                    cache_hit=str(context.metadata.get("_video_cache_hit", "miss")),
                    board_shown=bool(context.metadata.get("_video_board_shown", False)),
                )

    async def _run_locked(self, context: UnifiedContext, stream: StreamBus) -> None:
        from deeptutor.agents.video_lesson.beats import stamp_beats
        from deeptutor.agents.video_lesson.illustrate import fill_illustrations
        from deeptutor.agents.video_lesson.lesson_writer import LessonWriterAgent
        from deeptutor.agents.video_lesson.narration import narrate, voice_module
        from deeptutor.agents.video_lesson.runtime import (
            build_lesson,
            ensure_runtime,
            prepare_workdir,
            prepare_workdir_spec,
            write_page,
        )
        from deeptutor.agents.video_lesson.timeline import (
            compile_lesson_timeline,
            write_timeline,
        )
        from deeptutor.agents.video_lesson.probe import probe_workdir, write_probe
        from deeptutor.services.llm.config import get_llm_config
        from deeptutor.services.model_selection.task_agent import task_model_agent
        from deeptutor.services.path_service import get_path_service

        llm_config = get_llm_config()
        usage = UsageTracker(model=getattr(llm_config, "model", None))
        i18n = StatusI18n(self.name, context.language, module="video_lesson")
        paths = get_path_service()
        turn_id = str(context.metadata.get("turn_id", "") or context.session_id or "video-lesson")
        base_dir = paths.get_agent_dir("video_lesson") / turn_id
        history = str(context.metadata.get("conversation_context_text", "") or "")

        # 同题缓存（2026-11-23）：同一道题、同一语言/模型、同一版 prompt/kit
        # 已经生成过时，直接把上次的课件复用出来，避免重复等 2~4 分钟。
        # 这是旁路加速：生成逻辑本身不变，缓存未命中照常走完整管线。
        # 两级命中（2026-12-01）：精确命中 → 相似命中（换数字同型题）→ miss。
        # 交接消息是「指令 + 题目：题干」，落到缓存键/题面/标题的必须是纯题干
        # （2026-12-11：标题里出现过"请把这道题做成一段讲解视频"）。
        question = clean_question_text(str(context.user_message or ""))
        if "气孔" in question and "吸收量" in question:
            question += (
                "\n【生物读图检查】逐一查看原图两轴的数值刻度、单位、时间分界和明暗标记。"
                "只做定性分析时说明以原图为准，不能声称没有刻度。"
                "区分外界净吸收与细胞内利用。根据曲线作合理推测，不能据此断定唯一碳源，"
                "呼吸产生的二氧化碳也可被再利用。不要把推测写成唯一必然结论。"
                "总结需明确说明原题所选字母。原题配图要完整保留轴线刻度。须使用原题配图，并在中间一幕设置一道可判分的随堂选择题。"
            )
        if "滴定" in question and any(reagent in question for reagent in ("碳酸钠", "Na2CO3", "Na_2CO_3", "Na₂CO₃")):
            question += (
                "\n【终点检查】碳酸盐用强酸滴定有两个终点。酚酞对应第一终点（生成碳酸氢盐），"
                "完全中和至第二终点通常用甲基橙。选择指示剂须说明对应终点，不要直接推荐酚酞。"
            )
        if "滴定" in question and any(term in question for term in ("盐酸", "HCl", "酸碱", "中和")):
            question += (
                "\n【化学讲解检查】以原图为准，区分图中操作和规范操作。不要推断教材版本或年级。"
                "区分容量瓶内溶解固体和向容量瓶加水定容；区分清洗与润洗。"
                "普通酸碱滴定先向待测液加入适量指示剂，临近终点要放慢滴定剂的滴加速度。"
                "辨清图中视线落点，图片模糊时注明不确定。自测若为单选请确认仅一项正确。"
            )

        model = str(getattr(llm_config, "model", "") or "")
        config_overrides = getattr(context, "config_overrides", None) or {}
        lesson_mode = str(
            (config_overrides or {}).get("lesson_mode")
            or context.metadata.get("lesson_mode")
            or ""
        ).strip().lower()
        personal_micro = lesson_mode == "personal_micro_lesson" and bool(config_overrides.get("k12_tutor"))
        is_knowledge_micro_lesson = lesson_mode == "knowledge_micro_lesson" or personal_micro
        lesson_card_id = str((config_overrides or {}).get("card_id") or "").strip()
        card_version = str((config_overrides or {}).get("card_version") or "").strip()
        config_cache_salt = str((config_overrides or {}).get("cache_salt") or "").strip()

        # 统一教学策略（学科 + 题型 + 学段 + 教材版本 → 动画逻辑 / 图片模型策略）。
        # 图片模型不是默认开启：精确图（几何/电路/光路/系谱/曲线/地图）用矢量
        # 图元，只有结构/实验装置/情境插图在策略允许的类型和张数内才介入。
        from deeptutor.services.teaching_policy import (
            build_teaching_policy,
            enforce_image_policy,
            policy_prompt_block,
        )

        policy_card: dict[str, Any] | None = None
        try:
            from deeptutor.services.knowledge_cards.runtime_context import (
                card_for_question,
                grade_band_from,
            )

            if lesson_card_id:
                from deeptutor.services.knowledge_cards.store import get_card

                policy_card = get_card(lesson_card_id)
            if not lesson_card_id and "气孔" in question and "吸收量" in question and any(
                word in question for word in ("光合", "暗反应", "二氧化碳", "CO_2", "CO₂", "CO2")
            ):
                from deeptutor.services.knowledge_cards.store import get_card
                policy_card = get_card("biology-s016")
            if not isinstance(policy_card, dict):
                policy_card = card_for_question(
                    question, grade_band=grade_band_from(config_overrides)
                )
        except Exception:  # noqa: BLE001 — 策略卡失败不挡生成
            policy_card = None
        textbook_refs: list[dict[str, Any]] = []
        if isinstance((config_overrides or {}).get("textbook_refs"), list):
            textbook_refs = list((config_overrides or {}).get("textbook_refs") or [])
        if not textbook_refs and isinstance(policy_card, dict):
            card_meta = policy_card.get("meta") if isinstance(policy_card.get("meta"), dict) else {}
            if isinstance(card_meta.get("textbook_refs"), list):
                textbook_refs = list(card_meta.get("textbook_refs") or [])
        teaching_policy = build_teaching_policy(
            question,
            subject_hint=str((config_overrides or {}).get("subject") or ""),
            card=policy_card,
            overrides=config_overrides,
            language=str(context.language or "zh"),
        )
        policy_block = policy_prompt_block(
            teaching_policy, mode="video", language=str(context.language or "zh")
        )

        # 原题图引用（2026-12-12）：作业照片里的配图（几何图/电路图/装置图/地图）
        # 以前直接丢掉，课件只能靠模型自己另画一个不一致的。这里用一次 vision
        # 调用把图找出来：描述进 writer 提示词，裁剪图作为 labeled 块的底图。
        # 失败开放——没有图、没有 vision 模型、解析不出，课件照旧纯文字生成。
        # 顺序：先算图片哈希参与缓存键（廉价），缓存未命中才花那次 vision 调用。
        from deeptutor.agents.video_lesson import question_figure as _qf

        figure: dict[str, Any] | None = None
        figure_hash = ""
        qimage: tuple[bytes, str] | None = None
        # 必须在这里初始化：纯文字题（没有拍照附图）不会进入下面的 if 分支，
        # 后面 render_check 里的 ref 填充仍要读这个标志。只在分支里赋值会
        # 触发 UnboundLocalError，导致没有配图的题一律生成失败。
        has_question_image = False
        if _qf.enabled():
            # 只算哈希不调模型（廉价）；vision 调用留到缓存未命中之后。
            # 字节放局部变量：metadata 约定可序列化，不放原始图片字节。
            image = _qf.figure_from_attachments(getattr(context, "attachments", None))
            if image:
                qimage = image
                figure_hash = _qf.figure_hash(qimage[0])

        from deeptutor.agents.video_lesson import kb_context as _kb

        kb_names: list[str] = []
        kb_fp = ""
        if _kb.enabled(context):
            kb_names = _kb.kb_names(context)
            kb_fp = await asyncio.to_thread(_kb.kb_fingerprint, kb_names)
        # A correction in the previous turn changes the lesson, even when
        # the original question text was identical. Keep raw history out of keys.
        from deeptutor.services.knowledge_cards.runtime_context import align_card_id
        from deeptutor.services.biology_diagrams import topic, practice
        biology_topic = topic(question)
        resolved_card_id = lesson_card_id
        if biology_topic and not resolved_card_id:
            from deeptutor.services.knowledge_cards.store import get_card
            if get_card(biology_topic):
                resolved_card_id = biology_topic
        if not resolved_card_id and policy_card and policy_card.get("id") == "biology-s016" and "气孔" in question:
            resolved_card_id = policy_card["id"]
        if not resolved_card_id:
            # Persist the same deterministic card alignment used by mistakes /
            # teaching_block; otherwise generic question lessons silently lose
            # their knowledge-point link in meta.json.
            try:
                resolved_card_id = align_card_id(question, subject=teaching_policy.subject)
            except Exception:  # noqa: BLE001 — metadata alignment never blocks
                resolved_card_id = ""
        from deeptutor.services.lesson_adaptation import lesson_guidance
        learner = str(config_overrides.get("child_id") or context.metadata.get("child_id") or "").strip()
        adaptation = (lesson_guidance(learner, resolved_card_id, teaching_policy.grade_band)
                      if str(context.language).startswith("zh") else "")
        if policy_card and str(context.language).startswith("zh"):
            from deeptutor.services.knowledge_cards.runtime_context import grade_bridge
            adaptation += grade_bridge(policy_card, teaching_policy.grade_band)
        workspace = getattr(getattr(getattr(context, "runtime", None), "workspace", None), "workspace_id", "")
        from deeptutor.services.solve_handoff import checked_board, emit_board, reference as board_reference
        prior_board = ""
        local_math = False
        if not (is_knowledge_micro_lesson or lesson_card_id or kb_names or qimage):
            from deeptutor.services.quick_geometry import local_board
            prior_board = local_board(context, question)
            local_math = bool(prior_board)
            if not prior_board:
                prior_board = await checked_board(context, question, teaching_policy.grade_band)
        from deeptutor.services import teaching_context
        use_student = bool(config_overrides.get("k12_tutor")) and lesson_mode != "knowledge_micro_lesson"
        prepared = teaching_context.Teaching()
        if use_student:
            prepared = await teaching_context.for_turn(
                context, "micro" if personal_micro else "video", question=question, point=resolved_card_id
            )
            if prepared.block or personal_micro or config_overrides.get("teaching_source"):
                adaptation += "\n仅供当前学生的个性化讲解。"
        lesson_context = [
            adaptation,
            config_overrides.get("child_id") or context.metadata.get("child_id"),
            teaching_policy.grade_band, history,
        ]
        if prepared.revision:
            lesson_context.append(prepared.revision)
        if workspace:
            lesson_context.append(workspace)
        if prior_board:
            lesson_context.append({"verified_board": prior_board})
        revision = hashlib.sha256(json.dumps(lesson_context, default=str).encode()).hexdigest()
        from .narration import narration_profile, narration_status
        voice_revision, voice_provider = narration_profile()
        from .voice_reuse import audio_scope, index_voice, recover_voice
        source_attachments = getattr(context, "attachments", None) or []
        voice_scope = "" if (is_knowledge_micro_lesson or lesson_card_id or
                             len(source_attachments) > 1 or (source_attachments and not figure_hash)) else audio_scope(
            learner, workspace, context.language, teaching_policy.grade_band,
            voice_provider, voice_revision, question, figure_hash,
        )
        from . import picture_reuse
        picture_revision = picture_reuse.profile() if (learner and not is_knowledge_micro_lesson
            and not lesson_card_id and teaching_policy.image_max and
            teaching_policy.subject in {"biology", "geography", "chemistry"} and
            not source_attachments) else ""
        picture_scope = picture_reuse.scope(
            learner, workspace, context.language, teaching_policy.grade_band,
            teaching_policy.subject, picture_revision, question, figure_hash,
        )
        if kb_names or prepared.block or personal_micro:
            # Never share narration or illustrations with a different library revision.
            voice_scope = picture_scope = ""
        cache_salt = "|".join(
            part
            for part in (
                f"bio-v1:{biology_topic}" if biology_topic else "",
                f"context:{revision}", "delivery-v2", "director-v6", f"tts:{voice_revision}:{teaching_policy.grade_band}",
                f"images:{picture_scope}" if picture_scope else "",
                f"mode:{lesson_mode}" if lesson_mode else "",
                f"card:{lesson_card_id}@{card_version}" if lesson_card_id else "",
                f"prompt:{config_cache_salt}" if config_cache_salt else "",
                f"kb:{kb_fp}" if kb_fp else "",
                "policy:"
                + ":".join(
                    (
                        teaching_policy.subject,
                        teaching_policy.question_type,
                        teaching_policy.textbook_edition or "none",
                        teaching_policy.image_mode,
                        str(teaching_policy.image_max),
                    )
                ),
            )
            if part
        )

        reused = await _try_reuse_cache(
            question, context.language, model, paths, base_dir, stream, i18n, usage,
            figure_hash=figure_hash,
            salt=cache_salt, personalized=bool(adaptation or kb_names), library_fingerprint=kb_fp,
        )
        if reused:
            context.metadata["_video_cache_hit"] = reused
            return

        # 公共题目题库匹配（2026-12-16）：同题已有云端课件时直接播放，
        # 不再重复生成；查询失败/未命中才进入正常生成链路。
        # Public lessons carry another author's audio, not the selected voice.
        if not is_knowledge_micro_lesson and not lesson_card_id and not voice_provider and not adaptation and not kb_names:
            try:
                from deeptutor.services.problem_lesson_bank import (
                    lookup_problem_lesson,
                )

                bank_hit = await lookup_problem_lesson(
                    question,
                    figure_hash=figure_hash,
                    timeout_s=float(
                        _os.environ.get("DEEPTUTOR_PROBLEM_BANK_TIMEOUT_S", "1.5")
                        or 1.5
                    ),
                )
            except Exception:  # noqa: BLE001 — 题库不可用必须回退正常生成
                bank_hit = None
            if bank_hit:
                context.metadata["_video_cache_hit"] = "question_bank"
                context.metadata["_video_question_bank_hit"] = {
                    "lesson_id": bank_hit.get("lesson_id"),
                    "question_hash": bank_hit.get("question_hash"),
                }
                await _emit_question_bank_hit(
                    bank_hit, stream=stream, usage=usage, source=self.name
                )
                return

        if prior_board:
            if local_math:
                await stream.content(prior_board, source="video_lesson", stage="board",
                                     metadata={"question":question, "trace_kind":"board",
                                               "trace_layer":"board", "reuse":"local_math"})
            else:
                await emit_board(stream, question, prior_board)

        if qimage is not None:
            has_question_image = True
            await stream.progress(
                message=i18n.t("question_figure", "正在识别题目配图…"),
                source=self.name,
                metadata={"phase":"input"},
                stage="render_check",
            )
            figure = await _qf.analyze_question_figure(
                question, qimage[0], qimage[1], _qf.vision_llm_config(llm_config)
            )
            if figure and "气孔导度" in question and "吸收量" in question:
                try:
                    from deeptutor.services.gas_exchange_lab import measure
                    bounds = await asyncio.to_thread(measure, qimage[0], crop=True)
                    if bounds:
                        figure["crop"] = bounds
                except Exception:
                    logger.debug("Cannot locate paired graph axes", exc_info=True)
            context.metadata["_video_question_figure"] = bool(figure)
            await stream.progress(
                message=(
                    i18n.t("question_figure_found", "已识别题目配图，将按原图讲解。")
                    if figure
                    else i18n.t("question_figure_none", "题目照片里没有可用的配图，按文字讲解。")
                ),
                source=self.name,
                metadata={"phase":"input"},
                stage="render_check",
            )

        # 2026-12-05：默认走“场景 JSON + 固定渲染器”，不再把 96KB kit.tsx
        # 塞进提示词。DEEPTUTOR_VIDEO_SCENE_SPEC=0 可回退旧的模型写 TSX。
        scene_spec_mode = _os.environ.get("DEEPTUTOR_VIDEO_SCENE_SPEC", "1") != "0"
        from .physics_movie import make_draft
        from .process_movie import make_draft as process_draft
        experiment = ((process_draft(question) or make_draft(question)) if scene_spec_mode and not has_question_image
                      and not kb_names and not is_knowledge_micro_lesson and not lesson_card_id and not adaptation
                      and str(context.language).startswith("zh") else None)
        writer = LessonWriterAgent(
            api_key=llm_config.api_key,
            base_url=llm_config.base_url,
            api_version=llm_config.api_version,
            language=context.language,
        )
        writer.set_trace_callback(self._build_trace_bridge(stream, i18n))
        # 知识卡口径注入（2026-12-03 四链路同源）：长尾课稿按过审卡的讲法
        # 步骤推进，与内置微课同口径；未命中落入兜底教学边界块（Phase 6）。
        from deeptutor.services.knowledge_cards.runtime_context import (
            prerequisite_lesson_block,
            teaching_block,
        )

        start_writer = writer.start_spec if scene_spec_mode else writer.start
        figure_context = _qf.figure_context_text(figure, str(context.language))
        kb_context_block = ""
        citations: list[dict[str, Any]] = []
        if use_student:
            kb_context_block = prepared.block
            citations = prepared.sources
            await teaching_context.emit(stream, prepared, self.name, "retrieving")
        elif kb_names and not is_knowledge_micro_lesson:
            await stream.progress(
                message=i18n.t("retrieving_kb", "正在查阅当前教材库…"),
                source=self.name,
                stage="retrieving",
            )
            kb_result = await _kb.retrieve_kb_context(question, kb_names)
            citations = list(kb_result.get("citations") or [])
            kb_context_block = str(kb_result.get("block") or "")
            if citations:
                context.metadata["_video_kb_fingerprint"] = kb_fp
                await stream.sources(
                    [
                        {
                            "type": "rag",
                            "kb_name": c.get("kb_name") or "",
                            "source_id": c.get("source_id") or "",
                            "title": c.get("title") or "",
                            "locator": c.get("locator") or "",
                            "snippet": c.get("snippet") or "",
                            **{k: c[k] for k in ("document_key", "source_digest", "chunk_id") if c.get(k)},
                        }
                        for c in citations
                    ],
                    source=self.name,
                    stage="retrieving",
                )
        prereq_context = ""
        if is_knowledge_micro_lesson or lesson_card_id:
            prereq_context = prerequisite_lesson_block(
                resolved_card_id, language=str(context.language or "zh")
            )
        from .director import storyboard_guidance
        guidance = storyboard_guidance(question, teaching_policy) if scene_spec_mode and str(context.language or "zh").startswith("zh") else ""
        teaching_context = "\n\n".join(
            part
            for part in (
                policy_block,
                guidance,
                adaptation,
                teaching_block(
                    question,
                    mode="lesson",
                    overrides=getattr(context, "config_overrides", None),
                ),
                kb_context_block,
                prereq_context,
                figure_context,
            )
            if part.strip()
        )
        start_writer(
            user_input=question,
            history=(history + "\n" + board_reference(prior_board)) if prior_board and experiment is None else history,
            teaching_context=teaching_context,
            subject=str(getattr(teaching_policy, "subject", "") or ""),
        )
        # Fixes edit a lesson that already exists; the fast task model does them in a
        # fraction of the main model's time. Without one, the main writer fixes too.
        fixer = (
            task_model_agent(lambda **kw: LessonWriterAgent(language=context.language, **kw))
            or writer
        )
        if fixer is not writer:
            fixer.set_trace_callback(self._build_trace_bridge(stream, i18n))
            fixer.share_conversation(writer)

        # npm install (first use only) overlaps the first, much longer, LLM call.
        runtime_ready = asyncio.create_task(ensure_runtime())
        # 秒出板书页（2026-12-01）：动画生成要 4 分钟，先用轻量解题（约 2~5s）
        # 产「答案 + 编号步骤」立即发出，前端渲染成板书；动画照常后台跑。
        # 与动画管线并发：板书是增强，失败/超时都静默，不阻塞动画、不打断流。
        # Knowledge micro-lessons are self-contained card scripts: skip the
        # question board solve so we neither burn an extra LLM call nor attach
        # an unrelated answer rail. Their leak audit below uses the card's
        # worked-example answer instead of the board answer.
        board_task: asyncio.Task[str] | None = None
        # The quick solver receives no pixels. It cannot judge image-only choices.
        if (not is_knowledge_micro_lesson and experiment is None
                and (prior_board or (qimage is None and not source_attachments))):
            board_task = asyncio.create_task(
                asyncio.sleep(0, result=prior_board) if prior_board else
                _emit_board_steps(question, context.language, stream, llm_config)
            )
        timings: dict[str, float] = {"code_generation": 0.0, "render_check": 0.0}
        voice_cache: dict = {}
        narrated = False
        voice_status = {"sources": [], "degraded": True}
        attempts: list[dict[str, Any]] = []
        draft = None
        build = None
        good = None
        good_sources = {}
        good_bundle = base_dir / "source" / "player.good.js"
        layout_rounds = 0
        # 布局预算修复只做一次：估算溢出就回写 writer 缩文本/拆块；第二次仍溢出则放行，
        # 由 preview/probe 留档，避免在近似估算上反复烧生成预算。
        spec_layout_repairs = 0
        # Layout overflow that first surfaces on the last normal attempt still
        # deserves its one repair round; otherwise a good draft is thrown away
        # only because earlier content checks consumed the attempt budget.
        layout_extra_attempt_used = False
        attempt = 0
        max_attempts = MAX_ATTEMPTS
        # 内容检查（公式语法/明文 LaTeX/同幕方程与答案不自洽）同样只给一轮修复；
        # 第二轮仍有问题则放行并留档，确定性检查不反复烧生成预算。
        content_repairs = 0
        # 独立教学审校（task model）每次生成只跑一次；只有 error 触发一轮定点修复，
        # 无 task model / 超时 / 解析失败一律跳过，绝不阻断出片或默默换成主模型加钱。
        teaching_review_checked = False
        teaching_review_repairs = 0
        # 关键帧视觉审校：布局检查通过后跑一次（需浏览器 + 视觉模型）；只有 error
        # 触发一轮重写，warn 只留档。缺少 Chrome/视觉模型/超时一律跳过。
        visual_review_checked = False
        visual_review_repairs = 0
        # 泄露审计修复同样只做一轮：命中就回写 writer 把答案从暂停前的幕里拿掉；
        # 第二轮仍命中则放行并留档（诊断已写进 sidecar），不在确定性检查上反复烧预算。
        leak_repairs = 0
        # 首轮超时后用全新会话重试一次（2026-11-23）：模型偶发 4 分钟不返回，
        # 直接失败对孩子不友好；重试一次能吃掉大多数抖动，仍受总预算约束。
        fresh_retry = False
        fresh_retry_used = False
        t_budget = time.monotonic()

        def budget_left() -> float:
            return TOTAL_BUDGET_S - (time.monotonic() - t_budget)

        from .first_audio import FirstAudio
        opening = FirstAudio()
        # Read-only prefetch can overlap board validation and independent review.
        # Never synthesize, expose audio or mutate voice_cache before approval.
        voice_prefetch = None
        prefetched_texts = frozenset()

        async def cached_lines(wanted):
            try:
                return await asyncio.to_thread(
                    recover_voice, paths.get_agent_dir("video_lesson") / _CACHE_DIR_NAME,
                    voice_scope, voice_provider, wanted,
                )
            except Exception:
                logger.debug("Voice reuse unavailable")
                return {}

        async def drain_prefetch():
            if voice_prefetch is not None:
                if not voice_prefetch.done():
                    voice_prefetch.cancel()
                await asyncio.gather(voice_prefetch, return_exceptions=True)

        try:
            # 同一份课件会重排、重试；一张插图约一分钟且按张计费，同一 prompt
            # 只生成一次。失败的 key 也缓存成空串，避免对已经拒绝的服务反复重试。
            illustration_cache: dict[str, str] = {}
            while attempt < max_attempts:
                opening.clear()
                await drain_prefetch()
                voice_prefetch = None
                attempt += 1
                if budget_left() <= 30:
                    attempts.append(
                        {"attempt": attempt, "stage": "budget", "errors": ["time budget exhausted"]}
                    )
                    break
                if fresh_retry:
                    writer = LessonWriterAgent(
                        api_key=llm_config.api_key,
                        base_url=llm_config.base_url,
                        api_version=llm_config.api_version,
                        language=context.language,
                    )
                    writer.set_trace_callback(self._build_trace_bridge(stream, i18n))
                    (writer.start_spec if scene_spec_mode else writer.start)(
                        user_input=question,
                        history=history,
                        teaching_context=teaching_context,
                        subject=str(getattr(teaching_policy, "subject", "") or ""),
                    )
                started = time.perf_counter()
                async with stream.stage("code_generation", source=self.name):
                    await stream.progress(
                        message=i18n.t("writing", "Writing the explainer animation."),
                        source=self.name,
                        stage="code_generation",
                    )
                    use_writer = attempt == 1 or fresh_retry
                    if attempt == 1:
                        base_timeout = FIRST_CALL_TIMEOUT_S
                    elif fresh_retry:
                        base_timeout = RETRY_CALL_TIMEOUT_S
                    else:
                        base_timeout = REPAIR_CALL_TIMEOUT_S
                    call_timeout = max(30.0, min(base_timeout, budget_left()))
                    fresh_retry = False
                    try:
                        active_writer = writer if use_writer else fixer
                        draft = experiment if attempt == 1 and experiment else await asyncio.wait_for(
                            (active_writer.write_spec(attempt=attempt) if scene_spec_mode
                             else active_writer.write(attempt=attempt)),
                            timeout=call_timeout,
                        )
                    except asyncio.TimeoutError:
                        attempts.append(
                            {
                                "attempt": attempt,
                                "stage": "timeout",
                                "errors": [f"model call exceeded {int(call_timeout)}s"],
                            }
                        )
                        if not fresh_retry_used and budget_left() > 120 and attempt < MAX_ATTEMPTS:
                            fresh_retry_used = True
                            fresh_retry = True
                            await stream.progress(
                                message=i18n.t(
                                    "timeout_retry",
                                    "模型这次响应超时，正在自动重试一次。",
                                ),
                                source=self.name,
                                stage="code_generation",
                            )
                            continue
                        await stream.progress(
                            message=i18n.t(
                                "timeout",
                                "The lesson draft took too long; stopping to keep things responsive.",
                            ),
                            source=self.name,
                            stage="code_generation",
                        )
                        break
                timings["code_generation"] += round(time.perf_counter() - started, 3)
                if fixer is not writer:
                    # 首轮超时后会换成全新 writer；让修复轮跟上新会话。
                    fixer.share_conversation(writer)
                if scene_spec_mode:
                    if not draft.spec:
                        spec_errors = [
                            str(item.get("message") or "")
                            for item in (draft.spec_diagnostics or [])
                            if item.get("severity") == "error"
                        ]
                        spec_errors = [item for item in spec_errors if item][:3]
                        if not spec_errors:
                            spec_errors = ["no JSON scene spec"]
                        attempts.append(
                            {"attempt": attempt, "stage": "parse", "errors": spec_errors}
                        )
                        # A missing answer cannot be repaired by editing a previous
                        # draft. Reuse the normal retry budget and preserve context.
                        if (attempt == 1 and not draft.raw.strip() and not figure_context
                                and str(context.language).startswith("zh")
                                and (str(getattr(teaching_policy, "subject", "")) in ("geography","地理")
                                     or any(x in question for x in ("纬度","春分","秋分","地形雨","海拔")))):
                            writer.start_spec(
                                user_input=question,
                                history=(history + "\n" + board_reference(prior_board)) if prior_board else history,
                                teaching_context=teaching_context,
                                subject=str(getattr(teaching_policy, "subject", "") or ""),
                                animation_mode=True,
                            )
                            if fixer is not writer:
                                fixer.share_conversation(writer)
                            continue
                        writer.add_feedback(
                            previous=draft.raw,
                            stage="parse",
                            errors=[
                                "只输出一个 JSON 对象；不要 TSX/Markdown/解释。",
                                *spec_errors,
                            ],
                        )
                        continue
                elif not draft.code:
                    attempts.append(
                        {"attempt": attempt, "stage": "parse", "errors": ["no ```tsx block"]}
                    )
                    writer.add_feedback(
                        previous=draft.raw,
                        stage="parse",
                        errors=["The reply had no ```tsx code block."],
                    )
                    continue

                if scene_spec_mode and draft.spec:
                    # 图片模型门控：按策略移除未授权的 illustration / labeled base
                    # 图片请求（保留矢量轮廓与标注），避免模型越权调用图片模型。
                    from .delivery import block_snapshot, restore_cues, delivery_report
                    before_policy = block_snapshot(draft.spec)
                    policy_diagnostics = enforce_image_policy(draft.spec, teaching_policy)
                    policy_diagnostics.extend(restore_cues(draft.spec, before_policy))
                    if policy_diagnostics:
                        draft.spec_diagnostics = [
                            *draft.spec_diagnostics,
                            *policy_diagnostics,
                        ]
                    # 内容确定性检查（2026-12-15）：公式块 LaTeX/语法错误、明文里的
                    # LaTeX 记号、同幕方程与解出的答案不自洽。放在 TTS 之前，一轮
                    # 定点修复即可；解析不了的内容保持失败开放，不误伤正常课件。
                    from deeptutor.agents.video_lesson.content_check import check_content

                    content_diagnostics = check_content(draft.spec, question=question)
                    # Spec normalization can already detect a wrong plot
                    # expression / points-vs-expression mismatch; surface it
                    # in the same one-round repair path as content errors.
                    normalization_errors = [
                        item
                        for item in (draft.spec_diagnostics or [])
                        if item.get("severity") == "error"
                        and item.get("code")
                        in {"plot-expression-invalid", "plot-points-mismatch", "chart-data-mismatch"}
                    ]
                    if normalization_errors:
                        content_diagnostics = [*normalization_errors, *content_diagnostics]
                    try:
                        from deeptutor.agents.video_lesson.kg_check import (
                            check_kg_consistency,
                        )

                        kg_diagnostics = check_kg_consistency(
                            draft.spec,
                            card_id=resolved_card_id,
                            question=question,
                        )
                    except Exception:  # noqa: BLE001 — KG gate never blocks generation
                        kg_diagnostics = []
                    try:
                        from deeptutor.agents.video_lesson.textbook_check import (
                            check_textbook_consistency,
                        )

                        textbook_diagnostics = check_textbook_consistency(
                            draft.spec,
                            refs=textbook_refs,
                            card=policy_card if isinstance(policy_card, dict) else None,
                        )
                    except Exception:  # noqa: BLE001 — textbook gate never blocks generation
                        textbook_diagnostics = []
                    combined_diagnostics = [
                        *content_diagnostics,
                        *kg_diagnostics,
                        *textbook_diagnostics,
                    ]
                    if kg_diagnostics:
                        content_diagnostics = [
                            *content_diagnostics,
                            *[d for d in kg_diagnostics if d.get("severity") == "error"],
                        ]
                    if textbook_diagnostics:
                        content_diagnostics = [
                            *content_diagnostics,
                            *[d for d in textbook_diagnostics if d.get("severity") == "error"],
                        ]
                    if combined_diagnostics:
                        draft.spec_diagnostics = [
                            *draft.spec_diagnostics,
                            *combined_diagnostics,
                        ]
                    visual_errors = [d for d in content_diagnostics if d.get("code") in
                                    {"chart-data-mismatch", "chart-voice-mismatch", "event-year-conflict", "bond-order-conflict", "answer-voice-conflict"}]
                    if visual_errors and content_repairs:
                        attempts.append({"attempt": attempt, "stage": "content",
                                         "errors": [d["message"] for d in visual_errors]})
                        build = None
                        break
                    if content_diagnostics and content_repairs < 1:
                        content_repairs += 1
                        content_messages = [
                            item["message"] for item in (visual_errors or content_diagnostics)
                        ][:3]
                        attempts.append(
                            {
                                "attempt": attempt,
                                "stage": "content",
                                "errors": content_messages,
                            }
                        )
                        writer.add_feedback(
                            previous=draft.raw,
                            stage="content",
                            errors=content_messages,
                        )
                        continue

                    # 答案泄露审计（2026-12-11）：解题课的答案来自板书轻量解题；
                    # 知识卡微课跳过板书，没有现成答案，改用“think 停顿所在幕”里
                    # 展示的方程自己解出答案（如 9x=18 → x=2），只检查该幕及之前
                    # 是否提前出现它。只取停顿幕，避免把前面例题的答案误报成泄露。
                    # 放在 TTS 之前，泄露修复轮不浪费配音。
                    from deeptutor.agents.video_lesson.leak_check import (
                        check_answer_leak,
                        check_equation_leak,
                        extract_answer,
                    )

                    if voice_scope and draft.narration and narration_profile()[0] == voice_revision:
                        prefetched_texts = frozenset(line.text for line in draft.narration if line.text not in voice_cache)
                        if prefetched_texts:
                            voice_prefetch = asyncio.create_task(cached_lines(prefetched_texts))

                    leak_diagnostics: list[dict[str, str]] = []
                    if not is_knowledge_micro_lesson and board_task is not None:
                        if not board_task.done():
                            await asyncio.wait({board_task}, timeout=5)
                        try:
                            board_text = board_task.result()
                        except Exception:  # noqa: BLE001 - 审计拿不到答案就跳过
                            board_text = ""
                        board_answer = extract_answer(board_text)
                        if board_answer:
                            leak_diagnostics.extend(
                                check_answer_leak(draft.spec, board_answer, question)
                            )
                    elif is_knowledge_micro_lesson:
                        from deeptutor.agents.video_lesson.content_check import (
                            derive_think_scene_answers,
                        )

                        for answer in derive_think_scene_answers(draft.spec):
                            leak_diagnostics.extend(
                                check_equation_leak(draft.spec, answer)
                            )
                    if leak_diagnostics:
                        draft.spec_diagnostics = [*draft.spec_diagnostics, *leak_diagnostics]
                    if leak_diagnostics and leak_repairs < 1:
                        leak_repairs += 1
                        leak_messages = [item["message"] for item in leak_diagnostics][:3]
                        attempts.append(
                            {"attempt": attempt, "stage": "answer_leak", "errors": leak_messages}
                        )
                        writer.add_feedback(
                            previous=draft.raw,
                            stage="leak",
                            errors=leak_messages,
                        )
                        continue

                    # 独立教学审校（2026-12-15）：确定性门禁都通过后，用 task model
                    # 对照教学参考资料再核一遍事实/数学/学段/讲法冲突。只在
                    # scene_spec 模式、有参考资料且任务模型可用时运行；只给一轮修复。
                    if (
                        not teaching_review_checked
                        and _os.environ.get("DEEPTUTOR_VIDEO_TEACHING_REVIEW", "1")
                        != "0"
                        and budget_left() > 40
                    ):
                        teaching_review_checked = True
                        from deeptutor.agents.video_lesson.teaching_review import (
                            build_reference_text,
                            review_lesson_spec,
                        )

                        reference = build_reference_text(question, teaching_context)
                        if reference.strip():
                            await stream.progress(
                                message=i18n.t(
                                    "teaching_review",
                                    "正在独立核对讲解内容…",
                                ),
                                source=self.name,
                                metadata={"phase":"review"},
                                stage="render_check",
                            )
                            review_timeout = max(
                                15.0, min(60.0, budget_left() - 30.0)
                            )
                            review_issues, review_skipped = await review_lesson_spec(
                                draft.spec,
                                reference=reference,
                                language=context.language,
                                timeout_s=review_timeout,
                            )
                            if review_skipped:
                                logger.info(
                                    "video lesson teaching review skipped: %s",
                                    review_skipped,
                                )
                            else:
                                draft.spec_diagnostics = [
                                    *draft.spec_diagnostics,
                                    *[
                                        {
                                            "severity": item["severity"],
                                            "code": "teaching-review",
                                            "path": item["path"]
                                            or f"teaching_review.{item['category']}",
                                            "message": item["message"]
                                            + (
                                                f"（建议：{item['fix']}）"
                                                if item["fix"]
                                                else ""
                                            ),
                                        }
                                        for item in review_issues
                                    ],
                                ]
                            review_errors = [
                                item
                                for item in review_issues
                                if item.get("severity") == "error"
                            ]
                            if review_errors and teaching_review_repairs < 1:
                                teaching_review_repairs += 1
                                review_messages = [
                                    (
                                        f"{item['path']}: " if item.get("path") else ""
                                    )
                                    + item["message"]
                                    + (
                                        f" 建议：{item['fix']}"
                                        if item.get("fix")
                                        else ""
                                    )
                                    for item in review_errors[:3]
                                ]
                                attempts.append(
                                    {
                                        "attempt": attempt,
                                        "stage": "teaching_review",
                                        "errors": review_messages,
                                    }
                                )
                                writer.add_feedback(
                                    previous=draft.raw,
                                    stage="teaching_review",
                                    errors=review_messages,
                                )
                                continue

                started = time.perf_counter()
                async with stream.stage("render_check", source=self.name):
                    if not runtime_ready.done():
                        await stream.progress(
                            message=i18n.t("preparing_runtime", "Preparing the Remotion runtime."),
                            source=self.name,
                            stage="render_check",
                        )
                    first_line = ""
                    if draft.narration:
                        from .first_scene import preview_line
                        first_line = preview_line(draft.spec, draft.narration) if (
                            scene_spec_mode and not is_knowledge_micro_lesson and not lesson_card_id
                            and str(context.language).startswith("zh")
                        ) else ""
                        await stream.progress(
                            message=i18n.t("narrating", "Recording the narration."),
                            metadata={"phase":"media", "first_line":first_line},
                            source=self.name,
                            stage="render_check",
                        )
                    from .parallel_media import prepare_media

                    async def prepare_pictures():
                        if picture_scope and picture_reuse.profile() == picture_revision:
                            from .illustrate import _blocks_of, _picture_key
                            wanted = {_picture_key(b,context.language) for _,_,_,b in _blocks_of(draft.spec)}
                            hits = await asyncio.to_thread(
                                picture_reuse.recover, paths.get_agent_dir("video_lesson") / _CACHE_DIR_NAME,
                                picture_scope, context.language, wanted.difference(illustration_cache),
                                teaching_policy.image_max - len(illustration_cache),
                            )
                            if hits and picture_reuse.profile() == picture_revision:
                                illustration_cache.update(hits)
                                context.metadata["_video_reused_pictures"] = len(hits)
                        return await fill_illustrations(
                            draft.spec,
                            language=str(context.language),
                            cache=illustration_cache,
                            max_requests=teaching_policy.image_max,
                            require_review=teaching_policy.subject in {"biology", "geography", "chemistry"},
                        )

                    async def no_pictures():
                        return []

                    pictures = no_pictures
                    if scene_spec_mode and draft.spec:
                        if "气孔导度" in question and "吸收量" in question and figure:
                            limit = "按两幅图的相对变化作定性比较，具体时刻和读数以原题图为准。"
                            draft.model_limits[:] = [limit]
                            draft.spec["model_limits"] = limit
                        before_images = block_snapshot(draft.spec)
                        # 原题图引用（2026-12-12）：writer 写的 {"base":{"ref":
                        # "question_figure"}} 换成真实照片裁片。必须在
                        # fill_illustrations 之前——ref 块没有 prompt，插图步
                        # 会跳过它，但先落图让"谁写 base.src"只有一条路。
                        # fill 在任何带 ref 的块上都跑（has_question_image 只代表
                        # 「照片分析流程跑过」）：writer 幻觉出一个 ref 而没有真图
                        # 时，这里把 ref 摘掉并留诊断，块降级成矢量轮廓。
                        if has_question_image:
                            draft.spec_diagnostics = [
                                *draft.spec_diagnostics,
                                *(item for item in _qf.fill_question_figure(draft.spec, figure)),
                            ]
                        # 插图填充（2026-12-11）：必须在写 lesson-spec.json 之前，
                        # 因为渲染器只读 spec 里的 data URI，不再有 HTML 注入这一层。
                        # 失败返回的块已被移除——空框比没有图更糟。
                        # Both illustration blocks and labeled blocks with a
                        # `base.prompt` request an image; the old check only
                        # looked for type == "illustration", so labeled base
                        # prompts were silently left empty.
                        from deeptutor.agents.video_lesson.illustrate import (
                            has_picture_requests,
                        )

                        if has_picture_requests(draft.spec):
                            await stream.progress(
                                message=i18n.t("illustration", "正在生成结构插图…"),
                                source=self.name,
                                metadata={"phase":"media"},
                                stage="render_check",
                            )
                            pictures = prepare_pictures
                    async def record_lines():
                        wanted = {line.text for line in draft.narration if line.text not in voice_cache}
                        if voice_scope and wanted and narration_profile()[0] == voice_revision:
                            if voice_prefetch is not None and wanted == prefetched_texts:
                                hits = await voice_prefetch
                            else:
                                hits = await cached_lines(wanted)
                            if hits and narration_profile()[0] == voice_revision:
                                voice_cache.update(hits)
                                context.metadata["_video_reused_lines"] = len(hits)
                                logger.info("Reused %d cached narration lines", len(hits))
                        extra = {}
                        if first_line and learner and voice_provider:
                            async def ready(clip):
                                await opening.offer(stream, learner, voice_provider, clip)
                            extra = {"first_id":draft.spec["scenes"][0]["voice"], "on_first":ready}
                        return await narrate(draft.narration, context.language, voice_cache,
                                             grade_band=teaching_policy.grade_band, **extra)

                    clips, picture_notes = await prepare_media(
                        record_lines(), runtime_ready, pictures(),
                    )
                    if picture_notes:
                        draft.spec_diagnostics = [*draft.spec_diagnostics, *picture_notes]
                    # TTS 偶发失败会回退成无声 clip；逐幕检查并重试一次，
                    # 避免交付“字幕在走、声音没有”的课件。
                    missing_voice = [
                        line
                        for line in draft.narration
                        if not (clips.get(line.id) and clips[line.id].audio)
                    ]
                    if missing_voice:
                        for line in missing_voice:
                            voice_cache.pop(line.text, None)
                        retried = await narrate(
                            missing_voice, context.language, voice_cache, grade_band=teaching_policy.grade_band
                        )
                        clips.update(retried)
                        still_missing = [
                            line
                            for line in draft.narration
                            if not (clips.get(line.id) and clips[line.id].audio)
                        ]
                        if still_missing:
                            logger.warning(
                                "video lesson narration still silent for %s",
                                ", ".join(line.id for line in still_missing),
                            )
                    narrated = any(clip.audio for clip in clips.values())
                    voice_status = narration_status(clips, voice_provider)
                    if voice_status["degraded"]:
                        silent = "silent" in voice_status["sources"]
                        notice = ("部分或全部章节未能配音，已保留字幕。" if silent else
                                  "设置中的语音服务未能完成配音，部分或全部章节已改用 Edge 语音。")
                        if not str(context.language).startswith("zh"):
                            notice = ("Some scenes have captions only." if silent else
                                      "Some scenes use fallback Edge speech.")
                        await stream.progress(message=notice, source=self.name, stage="render_check")
                    # 音频电平质检（fframes workflow 借鉴）：逐段测量响度/静音/
                    # 削波与幕间音量差，只写告警与 sidecar，不阻塞出片。
                    if _os.environ.get("DEEPTUTOR_VIDEO_AUDIO_QC", "1") != "0":
                        try:
                            from deeptutor.agents.video_lesson.audio_qc import (
                                analyze_narration as _analyze_narration_audio,
                            )

                            audio_report = await asyncio.to_thread(
                                _analyze_narration_audio, clips, draft.spec or {}
                            )
                            if audio_report.stats:
                                # First-pass audio QC runs before the renderer prepares its workdir.
                                qc_path = base_dir / "source" / "audio-qc.json"
                                qc_path.parent.mkdir(parents=True, exist_ok=True)
                                qc_path.write_text(
                                    json.dumps(
                                        audio_report.to_dict(),
                                        ensure_ascii=False,
                                        indent=1,
                                    )
                                    + "\n",
                                    encoding="utf-8",
                                )
                            if audio_report.diagnostics:
                                draft.spec_diagnostics = [
                                    *draft.spec_diagnostics,
                                    *audio_report.diagnostics,
                                ]
                        except Exception as exc:  # noqa: BLE001 — advisory
                            logger.info("video lesson audio QC skipped: %s", str(exc)[:120])
                    # 节拍标注（2026-12-11）：音频时长已知，才谈得上"哪句话配哪个画面"。
                    # 在写 lesson-spec.json 之前把 revealAtFrames 写死，渲染器只读数字。
                    if scene_spec_mode and draft.spec:
                        draft.spec_diagnostics = [
                            *draft.spec_diagnostics, *restore_cues(draft.spec, before_images)
                        ]
                        from .beats import add_chart_check, add_force_check, add_balance_check
                        add_balance_check(draft.spec, context.language)
                        add_chart_check(draft.spec, context.language)
                        add_force_check(draft.spec, context.language)
                        beat_diagnostics = stamp_beats(draft.spec, clips)
                        draft.spec_diagnostics = [
                            *draft.spec_diagnostics,
                            *(item.as_dict() for item in beat_diagnostics),
                        ]
                        # 课程大纲（2026-12-16）：把规范化后的 spec 落成可读/可编辑的
                        # lesson-plan.json，供内容工厂审阅与单幕修订脚本使用。
                        try:
                            from deeptutor.agents.video_lesson.lesson_plan import (
                                plan_from_spec,
                                validate_plan,
                            )

                            plan_doc = plan_from_spec(
                                draft.spec,
                                language=str(context.language),
                                title=draft.title,
                                summary=draft.summary,
                            )
                            plan_doc["diagnostics"] = validate_plan(plan_doc)
                            plan_path = base_dir / "source" / "lesson-plan.json"
                            plan_path.parent.mkdir(parents=True, exist_ok=True)
                            plan_path.write_text(
                                json.dumps(plan_doc, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8",
                            )
                        except OSError:
                            pass
                    await stream.progress(
                        message=i18n.t(
                            "checking", "Compiling the animation and checking its frames."
                        ),
                        source=self.name,
                        metadata={"phase":"check"},
                        stage="render_check",
                    )
                    if scene_spec_mode and draft.spec:
                        source_dir = base_dir / "source"
                        draft.spec["gradeBand"] = teaching_policy.grade_band
                        lesson = prepare_workdir_spec(
                            source_dir, draft.spec, voice=voice_module(clips)
                        )
                        if draft.spec_diagnostics:
                            (source_dir / "lesson-spec.diagnostics.json").write_text(
                                json.dumps(
                                    draft.spec_diagnostics, ensure_ascii=False, indent=1
                                )
                                + "\n",
                                encoding="utf-8",
                            )
                        try:
                            report = delivery_report(draft.spec, clips, draft.spec_diagnostics)
                            (source_dir / "lesson-delivery.json").write_text(
                                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
                            )
                        except (OSError, TypeError, ValueError, KeyError, AttributeError):
                            logger.warning("Could not record lesson delivery checks")
                        timeline = compile_lesson_timeline(draft.spec, clips)
                        write_timeline(source_dir / "lesson-timeline.json", timeline)
                        layout_warnings = [
                            item.message
                            for item in timeline.diagnostics
                            if item.code == "layout-overflow"
                        ][:3]
                        if layout_warnings and spec_layout_repairs < 1:
                            spec_layout_repairs += 1
                            if attempt >= max_attempts and not layout_extra_attempt_used:
                                layout_extra_attempt_used = True
                                max_attempts += 1
                            attempts.append(
                                {
                                    "attempt": attempt,
                                    "stage": "layout_spec",
                                    "errors": layout_warnings,
                                }
                            )
                            writer.add_feedback(
                                previous=draft.raw,
                                stage="layout",
                                errors=layout_warnings,
                            )
                            continue
                        timeline_errors = timeline.error_messages()[:3]
                        if timeline_errors:
                            attempts.append(
                                {"attempt": attempt, "stage": "timeline", "errors": timeline_errors}
                            )
                            writer.add_feedback(
                                previous=draft.raw,
                                stage="timeline",
                                errors=timeline_errors,
                            )
                            continue
                        probe = probe_workdir(
                            source_dir,
                            draft.spec,
                            timeline_errors=timeline.error_messages(),
                        )
                        write_probe(source_dir / "lesson-probe.json", probe)
                        probe_errors = probe.error_messages()[:3]
                        if probe_errors:
                            attempts.append(
                                {"attempt": attempt, "stage": "probe", "errors": probe_errors}
                            )
                            writer.add_feedback(
                                previous=draft.raw,
                                stage="probe",
                                errors=probe_errors,
                            )
                            continue
                    else:
                        lesson = prepare_workdir(
                            base_dir / "source", draft.code, voice=voice_module(clips)
                        )
                    build = await build_lesson(
                        lesson,
                        base_dir / "source" / "player.js",
                        timeout_s=max(60.0, budget_left()),
                    )
                    if build.scenes:
                        (base_dir / "source" / "lesson-preview.json").write_text(
                            json.dumps(
                                {"frames": build.frames, "scenes": build.scenes},
                                ensure_ascii=False,
                                indent=1,
                            )
                            + "\n",
                            encoding="utf-8",
                        )
                timings["render_check"] += round(time.perf_counter() - started, 3)
                attempts.append({"attempt": attempt, "stage": build.stage, "errors": build.errors})
                if build.ok:
                    # 组件规则（2026-11-24）：电学题必须用 Circuit；模型偶尔仍自绘，
                    # 这里当作一次可修复错误，逼它改用图元，而不是接受一张手绘图。
                    question_text = question
                    if scene_spec_mode:
                        rule_issue = _spec_rule_issue(question_text, draft.spec)
                    else:
                        rule_issue = _circuit_rule_issue(question_text, draft.code) or _optics_rule_issue(
                            question_text, draft.code
                        )
                    if rule_issue:
                        attempts.append(
                            {"attempt": attempt, "stage": "component_rule", "errors": [rule_issue]}
                        )
                        writer.add_feedback(
                            previous=draft.raw, stage="component", errors=[rule_issue]
                        )
                        continue
                    # Keep the working bundle: a layout fix that then fails to compile
                    # must not cost the learner a lesson that already played.
                    shutil.copyfile(base_dir / "source" / "player.js", good_bundle)
                    good = (draft, build)
                    good_sources = {p:p.read_bytes() for p in (base_dir / "source" / name for name in
                                    ("lesson-spec.json","voice.ts","lesson-delivery.json","lesson-timeline.json")) if p.is_file()}
                    # 预算不足以再做一轮"布局检查→重写"时，直接交付能播放的版本
                    if budget_left() < 150:
                        await stream.progress(
                            message=i18n.t(
                                "budget_deliver",
                                "Time budget reached — delivering the playable lesson.",
                            ),
                            source=self.name,
                            stage="render_check",
                        )
                        break
                    if attempt >= max_attempts or layout_rounds >= MAX_LAYOUT_ROUNDS:
                        break
                    layout_rounds += 1
                    await stream.progress(
                        message=i18n.t("layout", "Checking each scene's layout for overlaps."),
                        source=self.name,
                        stage="render_check",
                    )
                    started = time.perf_counter()
                    issues = await asyncio.to_thread(
                        self._layout_issues, base_dir, build, context.language
                    )
                    timings["render_check"] += round(time.perf_counter() - started, 3)
                    report_path = base_dir / "source" / "lesson-delivery.json"
                    if report_path in good_sources:
                        try:
                            from .repair import record_layout
                            good_sources[report_path] = record_layout(good_sources[report_path], issues, build.scenes)
                            report_path.write_bytes(good_sources[report_path])
                        except (OSError, ValueError, KeyError, TypeError):
                            logger.warning("Could not save layout checks")
                    if issues is None:
                        attempts.append(
                            {"attempt": attempt, "stage": "layout_unavailable", "errors": []}
                        )
                        break
                    if not issues:
                        if (
                            scene_spec_mode
                            and draft.spec
                            and not visual_review_checked
                            and _os.environ.get("DEEPTUTOR_VIDEO_VISUAL_REVIEW", "1") != "0"
                            and budget_left() > 120
                        ):
                            visual_review_checked = True
                            await stream.progress(
                                message=i18n.t(
                                    "visual_review",
                                    "正在检查关键帧画面…",
                                ),
                                source=self.name,
                                stage="render_check",
                            )
                            visual_timeout = max(
                                20.0, min(60.0, budget_left() - 55.0)
                            )
                            try:
                                visual_issues, visual_skipped = (
                                    await self._visual_review_issues(
                                        base_dir,
                                        build,
                                        draft,
                                        context.language,
                                        visual_timeout,
                                    )
                                )
                            except Exception as exc:  # noqa: BLE001 — advisory
                                visual_issues, visual_skipped = [], (
                                    f"error:{type(exc).__name__}"
                                )
                            if visual_skipped:
                                logger.info(
                                    "video lesson visual review skipped: %s",
                                    visual_skipped,
                                )
                            elif visual_issues:
                                visual_diagnostics = [
                                    {
                                        "severity": item["severity"],
                                        "code": "visual-review",
                                        "path": (
                                            f"frame {item['frame']}"
                                            if int(item.get("frame", -1)) >= 0
                                            else "visual_review"
                                        ),
                                        "message": item["problem"]
                                        + (
                                            f"（建议：{item['suggested_change']}）"
                                            if item.get("suggested_change")
                                            else ""
                                        ),
                                    }
                                    for item in visual_issues
                                ]
                                draft.spec_diagnostics = [
                                    *draft.spec_diagnostics,
                                    *visual_diagnostics,
                                ]
                                try:
                                    (
                                        base_dir
                                        / "source"
                                        / "lesson-spec.diagnostics.json"
                                    ).write_text(
                                        json.dumps(
                                            draft.spec_diagnostics,
                                            ensure_ascii=False,
                                            indent=1,
                                        )
                                        + "\n",
                                        encoding="utf-8",
                                    )
                                except OSError:
                                    pass
                            visual_errors = [
                                item
                                for item in visual_issues
                                if item.get("severity") == "error"
                            ]
                            if visual_errors and visual_review_repairs < 1:
                                visual_review_repairs += 1
                                visual_messages = [
                                    (
                                        f"第{item['scene']}幕"
                                        if item.get("scene")
                                        else "关键帧"
                                    )
                                    + (
                                        f"(frame {item['frame']})"
                                        if int(item.get("frame", -1)) >= 0
                                        else ""
                                    )
                                    + f"：{item['problem']}"
                                    + (
                                        f" 建议：{item['suggested_change']}"
                                        if item.get("suggested_change")
                                        else ""
                                    )
                                    for item in visual_errors[:3]
                                ]
                                attempts.append(
                                    {
                                        "attempt": attempt,
                                        "stage": "visual_review",
                                        "errors": visual_messages,
                                    }
                                )
                                writer.add_feedback(
                                    previous=draft.raw,
                                    stage="visual_review",
                                    errors=visual_messages,
                                )
                                continue
                        break
                    attempts.append({"attempt": attempt, "stage": "layout", "errors": issues})
                    await stream.progress(
                        message=i18n.t(
                            "layout_retry",
                            f"Layout check found {len(issues)} overlap(s); repositioning.",
                            count=len(issues),
                        ),
                        source=self.name,
                        stage="render_check",
                        metadata={"trace_layer": "raw"},
                    )
                    writer.add_feedback(previous=draft.raw, stage="layout", errors=issues)
                    continue
                await stream.progress(
                    message=i18n.t(
                        "retry",
                        f"Check {attempt} failed: {build.errors[0] if build.errors else build.stage}",
                        attempt=attempt,
                        error=build.errors[0] if build.errors else build.stage,
                    ),
                    source=self.name,
                    stage="render_check",
                    metadata={"trace_layer": "raw"},
                )
                writer.add_feedback(previous=draft.raw, stage=build.stage, errors=build.errors)
        finally:
            opening.clear()
            await drain_prefetch()
            if not runtime_ready.done():
                runtime_ready.cancel()
            await asyncio.gather(runtime_ready, return_exceptions=True)
            # 板书任务在动画管线期间已完成或随流结束；兜底取消，避免未 await 警告。
            if board_task is not None:
                if not board_task.done():
                    board_task.cancel()
                board_shown = await asyncio.gather(board_task, return_exceptions=True)
                if board_shown and isinstance(board_shown[0], str) and board_shown[0]:
                    context.metadata["_video_board_shown"] = True

        if good is not None and (build is None or not build.ok):
            draft, build = good
            for path, content in good_sources.items():
                path.write_bytes(content)
            shutil.copyfile(good_bundle, base_dir / "source" / "player.js")
        good_bundle.unlink(missing_ok=True)

        if draft is None or build is None or not build.ok:
            last = attempts[-1]["errors"] if attempts else []
            exhausted = (
                any(a.get("stage") in ("budget", "timeout") for a in attempts)
                or budget_left() <= 30
            )
            if exhausted:
                raise RuntimeError(
                    "视频讲解超过了时限（约 6 分钟）仍未完成，已停止。"
                    "这道题建议改用「画图讲」——几秒就能出图，或者稍后再试。"
                )
            raise RuntimeError(
                f"The video lesson did not pass its checks after {max_attempts} attempts: "
                + "; ".join(last[:3])
                + "。可以改用「画图讲」，或把题目描述得更具体一些再试。"
            )

        async with stream.stage("render_output", source=self.name):
            title = draft.title or question[:60]

            # 可选插图（2026-11-24）：结构类课程让模型声明 illustration，
            # 这里调用图片模型生成"无文字"插图，注入播放页；失败就回落矢量图。
            illustration_uri = None
            ill_prompt = str((draft.illustration or {}).get("prompt") or "").strip()
            # Science lessons rely on reviewed scene assets, never a second
            # unanchored legacy cover that bypasses the structure review.
            if ill_prompt and teaching_policy.subject in {"biology", "geography", "chemistry"} and draft.spec:
                ill_prompt = ""
            if ill_prompt and (
                not teaching_policy.image_allowed
                or len(illustration_cache) >= teaching_policy.image_max
                or "illustration" not in teaching_policy.image_kinds
            ):
                logger.info(
                    "legacy illustration blocked by teaching policy: %s",
                    teaching_policy.image_reason[:120],
                )
                ill_prompt = ""
            if ill_prompt:
                await stream.progress(
                    message=i18n.t("illustration", "正在生成结构插图…"),
                    source=self.name,
                    stage="render_output",
                )
                try:
                    from deeptutor.services.imagegen import generate_image

                    labels = [
                        str(x).strip()
                        for x in ((draft.illustration or {}).get("labels") or [])
                        if str(x).strip()
                    ][:8]
                    if labels:
                        if str(context.language).startswith("zh"):
                            ill_prompt = (
                                f"{ill_prompt}。用中文标注这些结构：{'、'.join(labels)}；"
                                "每个标注用细引线指向对应结构，标在图形外侧；"
                                "除这些标注外不要出现其它文字。白色背景，扁平矢量，教科书风格。"
                            )
                        else:
                            ill_prompt = (
                                f"{ill_prompt}. Label these structures in English: {', '.join(labels)}; "
                                "each label uses a thin leader line pointing at the structure, placed outside "
                                "the drawing; no other text. White background, flat vector, textbook style."
                            )
                    else:
                        ill_prompt = f"{ill_prompt}。不要出现任何文字或标注。白色背景，扁平矢量，教科书风格。"
                    images = await asyncio.wait_for(
                        generate_image(ill_prompt, size=None), timeout=90
                    )
                    if images:
                        data, ctype = images[0]
                        mime = ctype or "image/jpeg"
                        from deeptutor.agents.video_lesson.image_qa import (
                            assess_generated_image,
                        )

                        required_labels = [
                            str(item).strip()
                            for item in ((draft.illustration or {}).get("labels") or [])
                            if str(item).strip()
                        ][:8]
                        passed, qa_reason = await assess_generated_image(
                            data,
                            mime,
                            ill_prompt,
                            required=required_labels or None,
                        )
                        if not passed or (teaching_policy.subject in {"biology", "geography", "chemistry"}
                                and (qa_reason.startswith("qa_") or qa_reason in ("no_vision_model","unavailable"))):
                            logger.warning(
                                "legacy illustration rejected by visual QA: %s", "not verified"
                            )
                            images = []
                    if images:
                        data, ctype = images[0]
                        mime = ctype or "image/jpeg"
                        ext = "jpg" if "jpeg" in mime else "png"
                        art_dir = base_dir / "artifacts"
                        art_dir.mkdir(parents=True, exist_ok=True)
                        (art_dir / f"illustration.{ext}").write_bytes(data)
                        illustration_uri = (
                            f"data:{mime};base64,"
                            + base64.b64encode(data).decode("ascii")
                        )
                except Exception:  # noqa: BLE001 — 插图失败不能挡出片
                    illustration_uri = None

            chapters = _chapters_from_build(build.scenes)
            if biology_topic and isinstance(draft.spec, dict):
                practice(question, draft.spec.get("scenes"))
            checkpoints = _checkpoints_from_spec(draft.spec, chapters)
            page = write_page(
                base_dir / "source" / "player.js",
                base_dir / "artifacts" / "lesson.html",
                title=title,
                language=context.language,
                limits=draft.model_limits,
                illustration=illustration_uri,
                checkpoints=checkpoints,
                turn_id=turn_id,
                board_spec=draft.spec,
                timings=build.scenes,
            )
            (base_dir / "source" / "player.js").unlink(missing_ok=True)
            fps, frames = 30, _build_length(build)
            seconds = round(frames / fps)
            plan_version = ""
            plan_doc: dict[str, Any] | None = None
            teaching_scene_doc: dict[str, Any] | None = None
            if scene_spec_mode and draft.spec:
                try:
                    from deeptutor.agents.video_lesson.lesson_plan import (
                        plan_from_spec,
                        validate_plan,
                    )

                    plan_doc = plan_from_spec(
                        draft.spec,
                        language=str(context.language),
                        title=title,
                        summary=draft.summary,
                    )
                    plan_doc["total_duration_s"] = float(seconds)
                    plan_doc["diagnostics"] = validate_plan(plan_doc)
                    plan_path = base_dir / "source" / "lesson-plan.json"
                    plan_path.parent.mkdir(parents=True, exist_ok=True)
                    plan_path.write_text(
                        json.dumps(plan_doc, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8",
                    )
                    plan_version = "sha256:" + hashlib.sha256(
                        plan_path.read_bytes()
                    ).hexdigest()[:12]
                except OSError:
                    plan_version = ""
            # 课件索引需要科目/时长/原始题目来分类和回看（2026-11-18）。
            from deeptutor.agents.video_lesson.meta import infer_subject, write_meta

            overrides = getattr(context, "config_overrides", None) or {}
            # Private, on-demand micro lessons live in the learner's courseware list.
            content_type = "knowledge" if is_knowledge_micro_lesson and not personal_micro else "problem"
            purposes = [
                str(item).strip()
                for item in (overrides.get("purposes") or [])
                if str(item).strip()
            ] if isinstance(overrides.get("purposes"), list) else []
            textbook_grounding: dict[str, Any] | None = None
            try:
                from deeptutor.agents.video_lesson.textbook_check import (
                    assess_textbook_grounding,
                    spec_text,
                )

                textbook_grounding = assess_textbook_grounding(
                    spec_text(draft.spec) if isinstance(getattr(draft, "spec", None), dict) else "",
                    refs=textbook_refs,
                    card=policy_card if isinstance(policy_card, dict) else None,
                )
            except Exception:  # noqa: BLE001 — grounding metadata never blocks generation
                textbook_grounding = None
            lesson_subject = (
                str(getattr(teaching_policy, "subject", "") or "").strip()
                or infer_subject(title + "\n" + question)
            )
            write_meta(
                base_dir / "artifacts" / "meta.json",
                title=title,
                question=question,
                subject=lesson_subject,
                duration_s=seconds,
                language=context.language,
                model_limits=draft.model_limits,
                summary=draft.summary,
                chapters=chapters,
                checkpoints=checkpoints,
                card_id=resolved_card_id,
                card_version=card_version,
                lesson_mode=lesson_mode,
                citations=citations,
                kb_fingerprint=kb_fp,
                textbook_edition=teaching_policy.textbook_edition,
                question_type=teaching_policy.question_type,
                teaching_strategy=teaching_policy.strategy_key,
                image_mode=teaching_policy.image_mode,
                content_type=content_type,
                level=str(overrides.get("level") or ""),
                purposes=purposes,
                kp_ids=[resolved_card_id] if resolved_card_id else [],
                primary_kp=resolved_card_id,
                variant_of=str(overrides.get("variant_of") or ""),
                lesson_version=1,
                plan_version=plan_version,
                scene_count=len(chapters),
                figure_hash=figure_hash,
                textbook_refs=textbook_refs[:2] if textbook_refs else None,
                textbook_grounding=textbook_grounding,
                narration_status=voice_status,
            )
            if isinstance(plan_doc, dict):
                try:
                    from deeptutor.services.teaching_scene import (
                        scene_from_lesson_plan,
                        write_teaching_scene,
                    )

                    teaching_scene_doc = scene_from_lesson_plan(
                        plan_doc,
                        title=title,
                        subject=lesson_subject,
                        grade_band=str(
                            overrides.get("grade_band")
                            or overrides.get("grade")
                            or context.metadata.get("grade_band")
                            or ""
                        ),
                        language=str(context.language),
                        summary=draft.summary or "",
                        question=question,
                        checkpoints=checkpoints,
                    )
                    write_teaching_scene(
                        base_dir / "source" / "teaching-scene.json", teaching_scene_doc
                    )
                except Exception:  # noqa: BLE001 — additive scene doc never blocks the lesson
                    teaching_scene_doc = None
            try:
                # Exact key only (including lesson/card/KB/prompt salt). Never
                # share a cached video across different-number questions.
                key = _fingerprint(
                    question, context.language, model, figure_hash, cache_salt
                )
                target = _cache_dir(paths, key)
                if not voice_status["degraded"] and narration_profile()[0] == voice_revision:
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(base_dir / "artifacts" / "lesson.html", target / "lesson.html")
                    shutil.copy2(base_dir / "artifacts" / "meta.json", target / "meta.json")
                    scene_path = base_dir / "source" / "teaching-scene.json"
                    if scene_path.is_file():
                        shutil.copy2(scene_path, target / "teaching-scene.json")
                    for name in ("lesson-spec.json", "voice.ts", "lesson-delivery.json", "lesson-timeline.json"):
                        if (base_dir / "source" / name).is_file():
                            shutil.copy2(base_dir / "source" / name, target / name)
                    if voice_scope and (base_dir / "source" / "voice.ts").is_file():
                        await asyncio.to_thread(index_voice, target, voice_scope)
                    if picture_scope and picture_reuse.profile() == picture_revision and (
                            base_dir / "source" / "lesson-spec.json").is_file():
                        await asyncio.to_thread(picture_reuse.index, target, picture_scope,
                                                context.language, illustration_cache)
                    _prune_cache(target.parent)
            except OSError:
                pass
            if content_type == "problem" and not adaptation and not kb_names and not personal_micro:
                _schedule_problem_contribution(
                    base_dir / "artifacts", question=question, figure_hash=figure_hash
                )
            await stream.progress(
                message=i18n.t("ready", f"Video lesson ready ({seconds} s).", seconds=seconds),
                source=self.name,
                stage="render_output",
            )
            if draft.summary:
                await stream.content(draft.summary, source=self.name, stage="render_output")

        rel = page.resolve().relative_to(paths.user_data_dir.resolve()).as_posix()
        await emit_capability_result(
            stream,
            {
                "response": draft.summary,
                "title": title,
                "artifacts": [
                    {
                        "type": "html",
                        "url": f"/files/outputs/{rel}",
                        "filename": page.name,
                        "content_type": "text/html",
                        "label": title,
                    }
                ],
                "code": {"language": "tsx", "content": draft.code},
                "citations": citations,
                "kb_names": list(dict.fromkeys(c.get("kb_name") for c in citations if c.get("kb_name"))),
                "render": {
                    "attempts": attempts,
                    "duration_seconds": seconds,
                    "narrated": narrated,
                    "narration": voice_status,
                },
                "timings": timings,
                "teaching_scene": teaching_scene_doc,
            },
            source=self.name,
            usage=usage,
        )

    @staticmethod
    async def _visual_review_issues(
        base_dir: Path,
        build: Any,
        draft: Any,
        language: str,
        timeout_s: float,
    ) -> tuple[list[dict[str, Any]], str]:
        """Render keyframes of the built player and ask the vision model to review."""
        from deeptutor.agents.video_lesson.frame_review import review_lesson_frames
        from deeptutor.agents.video_lesson.runtime import write_page

        page = base_dir / "source" / "visual-review.html"
        try:
            write_page(
                base_dir / "source" / "player.js",
                page,
                title=str(getattr(draft, "title", "") or ""),
                language=language,
                limits=list(getattr(draft, "model_limits", []) or []),
            )
            total = _build_length(build)
            return await review_lesson_frames(
                page,
                scenes=build.scenes,
                total_frames=total,
                spec=draft.spec or {},
                out_dir=base_dir / "review",
                timeout=timeout_s,
            )
        finally:
            page.unlink(missing_ok=True)

    @staticmethod
    def _layout_issues(base_dir: Path, build: Any, language: str) -> list[str] | None:
        """Browser layout check of the freshly built bundle; empty when clean, None when unavailable."""
        from deeptutor.agents.video_lesson.layout_check import check_layout, sample_frames
        from deeptutor.agents.video_lesson.runtime import write_page

        total = _build_length(build)
        page = base_dir / "source" / "layout-check.html"
        try:
            write_page(
                base_dir / "source" / "player.js", page, title="layout check", language=language
            )
            lengths = [int(s["duration"]) for s in build.scenes]
            return check_layout(page, sample_frames(total, scene_lengths=lengths), require_player_frame=True)
        except Exception:  # the check is advisory; a broken probe must not fail the lesson
            return None
        finally:
            page.unlink(missing_ok=True)

    def _build_trace_bridge(self, stream: StreamBus, i18n: StatusI18n):
        async def _trace_bridge(update: dict[str, Any]) -> None:
            if str(update.get("event", "") or "") != "llm_call":
                return
            stage = str(update.get("phase") or update.get("stage") or "code_generation")
            base_metadata = {
                key: value
                for key, value in update.items()
                if key
                not in {"event", "state", "response", "chunk", "result", "tool_name", "tool_args"}
            }
            state = str(update.get("state", "running"))
            label = str(base_metadata.get("label", "") or stage.replace("_", " ").title())
            if state in {"running", "complete"}:
                await stream.progress(
                    message=label,
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata, {"trace_kind": "call_status", "call_state": state}
                    ),
                )
            elif state == "streaming":
                chunk = str(update.get("chunk", "") or "")
                if chunk:
                    await stream.thinking(
                        chunk,
                        source=self.name,
                        stage=stage,
                        metadata=merge_trace_metadata(base_metadata, {"trace_kind": "llm_chunk"}),
                    )
            elif state == "error":
                await stream.error(
                    str(
                        update.get("response", "") or i18n.t("llm_call_failed", "LLM call failed.")
                    ),
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata, {"trace_kind": "call_status", "call_state": "error"}
                    ),
                )

        return _trace_bridge


def _build_length(build: Any) -> int:
    """Use exclusive scene ends. Probe frames may omit the final seconds."""
    end = 0
    for scene in getattr(build, "scenes", None) or []:
        if not isinstance(scene, dict):
            continue
        try:
            start, duration = int(scene["start"]), int(scene["duration"])
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
        if start >= 0 and duration > 0:
            end = max(end, start + duration)
    return end or max((int(f["frame"]) for f in build.frames or [] if isinstance(f, dict)
                       and str(f.get("frame")).isdigit()), default=0) + 1


def _chapters_from_build(scenes: Any, *, fps: int = 30) -> list[dict[str, Any]]:
    """Turn the validated build's per-scene timing into player chapters."""
    out: list[dict[str, Any]] = []
    for index, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            continue
        try:
            start_frame = max(0, int(float(scene.get("start") or 0)))
        except (TypeError, ValueError):
            start_frame = 0
        title = str(scene.get("heading") or "").strip() or f"第 {index + 1} 幕"
        out.append({
            "index": index + 1,
            "title": title[:32],
            "start_s": round(start_frame / max(1, fps)),
            "frame": start_frame,
        })
    return out


def _checkpoints_from_spec(
    spec: Any, chapters: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Attach each normalized scene checkpoint to its chapter frame."""
    out: list[dict[str, Any]] = []
    if not isinstance(spec, dict):
        return out
    scenes = spec.get("scenes")
    if not isinstance(scenes, list):
        return out
    from deeptutor.services.physics_labs import predictions
    experiments = predictions(spec)
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        checkpoint = scene.get("checkpoint", experiments.get(index))
        if not isinstance(checkpoint, dict):
            continue
        chapter = chapters[index] if index < len(chapters) and isinstance(chapters[index], dict) else {}
        row: dict[str, Any] = {
            "scene_index": index,
            "scene": int(chapter.get("index") or index + 1),
            "frame": int(chapter.get("frame") or 0),
            "start_s": int(chapter.get("start_s") or 0),
            "title": str(chapter.get("title") or scene.get("heading") or f"第 {index + 1} 幕"),
            **checkpoint,
        }
        out.append(row)
        if len(out) >= 8:
            break
    return out


def _video_metrics_path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    path = get_runtime_home() / "data" / "video_lesson_metrics.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _record_video_metric(
    *,
    duration_s: float,
    status: str,
    error: str,
    session_id: str,
    turn_id: str,
    cache_hit: str = "miss",
    board_shown: bool = False,
) -> None:
    record = {
        "ts": time.time(),
        "duration_s": duration_s,
        "status": status,
        "error": error,
        "session_id": session_id,
        "turn_id": turn_id,
        "cache_hit": cache_hit,
        "board_shown": board_shown,
    }
    try:
        with _METRICS_LOCK:
            with _video_metrics_path().open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        # 统计失败不阻塞课件生成
        pass
