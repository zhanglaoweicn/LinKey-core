"""Homework Reader Agent —— 高拍仪/照片 → 结构化题目（WP3 T3.1）。

单次视觉调用 + 门控修复（照 vision_solver 模式）：图片 → 多题结构化 JSON
（题干文本/LaTeX、手写作答、版面框、置信度）。批改判对错在 T3.4 的
独立 validator（生成-验证分离），本 agent 只负责"读"。
"""

from __future__ import annotations

import asyncio
import json
import os

from deeptutor.services.mistakes.structure import match_structure
from pathlib import Path
import re

from loguru import logger
from typing import Any

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.agents.homework_reader.diagram_templates import build_template_scene3d
from deeptutor.agents.homework_reader.reader_cleanup import (
    looks_like_paper_title,
    repair_problem_bboxes,
    split_inline_options,
    strip_printed_answer,
)
from deeptutor.agents.llm_json import extract_json

# ───────────────────── 图注契约（与 web/components/kid/fetch-json.ts 严格同源）──
#
# 坐标：归一化 [x, y, w, h]，左上原点，以**图片像素矩形**为参照系。
#   模型侧要求输出**对象形** `{"x":..,"y":..,"w":..,"h":..}`，值用 0–1000 整数栅格。
#   为什么不让模型写数组：`[400, 210, 200, 60]` 到底该读成 xywh 还是 x1y1x2y2，
#   光看数字分不出来 —— 猜错就是框整体挪位，而且不报错。对象形的键名自带解释，
#   数组形只作为历史数据的兼容（一律按 x1,y1,x2,y2 读）。
#
# 为什么不留着让前端兼容：bbox 与 image.url 必须成对生产、成对消费。
# 任何一端"顺手兼容一下"，都会在换模型/换 prompt 时静默错位 —— 画在
# 图外的方框不会报错，只会让孩子看到一个莫名其妙的红圈。

MARK_TYPES = frozenset({"circle", "underline", "cross", "caret", "box"})

#: 视觉门禁的结构化错误（error_kind 供前端给出可行动引导，而非"再拍一张"死循环）。
_NO_VISION_RESULT: dict[str, Any] = {
    "ok": False,
    "problems": [],
    "marks": [],
    "subject": "",
    "error_kind": "no_vision",
    "error": "当前 AI 模型不会看图（配的是纯文本模型）。请家长在设置里换一个会看图的模型（如 GLM-4V、Qwen-VL）。",
}


#: 未配置任何模型/密钥时的门禁文案（与"配了纯文本模型"区分话术，2026-12-09）：
#  孩子看到"换一个会看图的模型"却没有配过任何模型时根本无从下手。
_NO_VISION_UNCONFIGURED_ERROR = "还没有配置 AI 模型。请家长在设置里填写模型服务与密钥后再拍题。"


def _load_vision_catalog() -> dict[str, Any] | None:
    """加载 model_catalog；失败返回 None（门禁按"未配置"话术处理）。"""
    try:
        from deeptutor.services.config.model_catalog import ModelCatalogService

        return ModelCatalogService.get_instance().load()
    except Exception:  # noqa: BLE001 — 读不到配置按"无视觉模型"处理
        return None


def no_vision_result(catalog: dict[str, Any] | None) -> dict[str, Any]:
    """按 catalog 现状生成 no_vision 结构化错误（error_kind 结构与 _NO_VISION_RESULT 一致）。

    话术区分（2026-12-09）：配了密钥但没有声明 vision:true 的模型 → "配的是
    纯文本模型"；没有任何带密钥的 profile（或 catalog 为空/加载失败）→
    "还没有配置 AI 模型"。否则孩子被引导去"换模型"，可设置里压根没配过。
    """
    result = dict(_NO_VISION_RESULT)
    configured = False
    if isinstance(catalog, dict):
        service = (catalog.get("services") or {}).get("llm") or {}
        for profile in service.get("profiles") or []:
            if isinstance(profile, dict) and profile.get("api_key"):
                configured = True
                break
    if not configured:
        result["error"] = _NO_VISION_UNCONFIGURED_ERROR
    return result


#: 专职视觉配置的名字标记（2026-12-09）：用户在设置里把某个 profile 命名成
#: 「智谱视觉（读题）」这类名字时，明确表达了"这个配置专职看图"的意图。
#: 多个 vision:true 并存时（如 AgentPlan 主配置也带了视觉模型），选择器应
#: 优先尊重这个意图，而不是按配置顺序碰运气。
_VISION_HINT_RE = None  # 惰性编译，见 _is_dedicated_vision_profile


def _is_dedicated_vision_profile(profile: dict[str, Any]) -> bool:
    """profile 名字/ID 是否带专职视觉标记（vision / 视觉 / 读题）。"""
    global _VISION_HINT_RE
    if _VISION_HINT_RE is None:
        import re as _re

        _VISION_HINT_RE = _re.compile(r"vision|视觉|读题", _re.IGNORECASE)
    tag = f"{profile.get('name') or ''} {profile.get('id') or ''}"
    return bool(_VISION_HINT_RE.search(tag))


def _vision_candidate(profile: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    raw_limit = model.get("max_output_tokens")
    limit = int(raw_limit) if isinstance(raw_limit, (int, float)) else None
    return {
        "profile_id": profile.get("id"),
        "binding": profile.get("binding") or "openai",
        "base_url": profile.get("base_url") or "",
        "api_key": profile.get("api_key"),
        "api_version": profile.get("api_version"),
        "model": str(model.get("model")),
        "max_output_tokens": limit,
    }


def select_vision_profile(
    catalog: dict[str, Any] | None = None,
    *,
    min_output_tokens: int = 0,
) -> dict[str, Any] | None:
    """从 model_catalog 选读题的视觉模型：声明 ``capabilities.vision: true``
    且带 api_key 的 (profile, model) 条目；多个并存时优先"专职视觉"命名
    （名字/ID 带 vision/视觉/读题），否则按配置顺序取第一个。

    分工纪律：读题/视觉任务走声明了 vision 的专用模型；辅导、批改等纯文本功能
    继续用主模型（active）——两者互不挤占。返回 None = 配置里没有任何会看图的
    模型（门禁据此给 no_vision）。

    ``min_output_tokens``：整页多题读题需要足够输出预算。GLM-4V-Flash 这类
    免费视觉模型 max_output_tokens=1024，只够单题裁图，整页 JSON 必被截断；
    此时跳过它改选输出预算足够的视觉模型，只有全都预算不足时才退回原选择。
    """
    if catalog is None:
        try:
            from deeptutor.services.config.model_catalog import ModelCatalogService

            catalog = ModelCatalogService.get_instance().load()
        except Exception:  # noqa: BLE001 — 读不到配置按"无视觉模型"处理
            return None
    service = (catalog.get("services") or {}).get("llm") or {}
    # 两段扫描：先找专职视觉的配置，找不到再按顺序（旧行为兜底）。
    ordered = [
        p for p in (service.get("profiles") or [])
        if isinstance(p, dict) and p.get("api_key")
    ]

    def collect(enforce_budget: bool) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        rows: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for profile in ordered:
            for model in profile.get("models") or []:
                if not isinstance(model, dict):
                    continue
                if (model.get("capabilities") or {}).get("vision") is not True or not model.get("model"):
                    continue
                limit = model.get("max_output_tokens")
                if (
                    enforce_budget
                    and min_output_tokens
                    and isinstance(limit, (int, float))
                    and int(limit) < min_output_tokens
                ):
                    continue
                rows.append((profile, model))
        return rows

    candidates = collect(enforce_budget=True)
    if not candidates:
        candidates = collect(enforce_budget=False)
    active_id = str(service.get("active_profile_id") or "")
    dedicated = [row for row in candidates if _is_dedicated_vision_profile(row[0])]
    active = [
        row for row in candidates
        if active_id and str(row[0].get("id") or "") == active_id
    ]
    others = [
        row for row in candidates
        if row not in dedicated and row not in active
    ]
    picked = (dedicated + active + others)[:1]
    if not picked:
        return None
    return _vision_candidate(picked[0][0], picked[0][1])

def _legacy_bbox_grid(legacy: dict[str, Any]) -> list[float] | None:
    """legacy bbox（对象形 {x,y,w,h}）→ 0-1000 栅格，按分量判单位。

    模型偶发把整页 bbox 用 0-1 归一化输出（如 y=0.728）；下游按 0-1000 栅格
    消费，直接透传会把整框缩成千分之一。|v|<=1.5 视为 0-1 归一化 ×1000，
    否则视为已是栅格原值（与 _bbox_unit_fix 的按分量判同一纪律）。
    """
    vals: list[float] = []
    for key in ("x", "y", "w", "h"):
        try:
            v = float(legacy[key])
        except (TypeError, ValueError):
            return None
        vals.append(v * 1000.0 if abs(v) <= 1.5 else v)
    return vals


def _tail_y_full(y: float, crop_frac: float, lowest_top: float) -> float:
    """尾题裁剪内 0-1000 栅格 y → 整页 0-1000 栅格 y（2026-12-09 修锚点）。

    裁剪从整页栅格 max(0, lowest_top-60) 处开始（_split_tail_band 的 y0），
    裁剪图自身的 0-1000 栅格按 crop_frac（裁剪高度占整页比例）缩放后平移到
    裁剪原点。旧实现拿 lowest_bottom 反推还减 20 的补偿 hack 已删——那会把
    框整体推到最低题之下，与裁剪起点根本对不上。
    """
    return y * crop_frac + max(0.0, lowest_top - 60)


#: hint_key 闭集 —— 每个键对应一句**不含答案**的"该看哪里"。
#: 模型只能从这里挑；给不在集合里的键，宁可整条 mark 丢掉（fail-closed），
#: 也不能让前端拿着未知键去渲染一个没有文案的空标注。
#:
#: 前 11 个键是第一版按小学算术视角定的：进位退位、数位对齐、余数、分数占谁的 ——
#: 这些词在初中几何与高中物理里一个也用不上。于是中高年级的标注层**结构性地**
#: 只能对着物理题说"这里数位对齐了吗"，或者干脆一条都不给（模型找不到合适的键）。
#: 后 3 个键补的是"图上信息"与"方向/符号"这两类，覆盖几何辅助线、受力图、电路图。
MARK_HINT_KEYS = frozenset({
    "reread_question",   # 题干看一遍
    "check_unit",        # 单位
    "check_condition",    # 条件漏了
    "recalc_step",       # 这一步重算
    "borrow_carry",      # 进位/退位
    "align_columns",     # 数位对齐
    "copy_number",       # 数字抄错
    "fraction_whole",    # 分数的"整体"
    "remainder_written", # 余数
    "label_lines",       # 图上标线/对应
    "compare_which",     # 比谁多/谁少
    "draw_aux_line",     # 该添一条辅助线（几何）
    "check_sign",        # 正负号 / 方向（代数、物理矢量）
    "check_diagram",     # 回到图上核一处（受力图、电路、函数图像）
})

#: 学科闭集（模型判，不让孩子选）。
#: 为什么让模型判而不是加一个学科选择器：拍一页作业时孩子手里只有作业本，
#: 让他先回答"这是什么科目"是把系统的分类工作推给孩子。而且一页里混着
#: 数学和英语抄写是常态，选择器只能给一个值，模型能逐题给。
SUBJECTS = frozenset({
    "math", "chinese", "english", "physics", "chemistry", "biology",
    "geography", "history", "politics",
    "other",
})

#: 学段 → prompt 里的说法。空串（未设置）走"按图上难度自行判断"，
#: 而不是默认成小学 —— 默认小学会让高中卷子的读法整体退化。
_BAND_LABEL = {
    "primary_low": "小学 1–2 年级",
    "primary_high": "小学 3–6 年级",
    "junior": "初中 7–9 年级",
    "senior_high": "高中 10–12 年级",
}

_SUBJECT_LABEL = {
    "math": "数学",
    "chinese": "语文",
    "english": "英语",
    "physics": "物理",
    "chemistry": "化学",
    "biology": "生物",
    "geography": "地理",
    "history": "历史",
    "politics": "道德与法治/思想政治",
    "biology": "生物",
    "other": "其他",
}

_MIN_BOX_SIDE = 0.01


def _focus_box_prompt(box: dict[str, float]) -> str:
    """框选范围的 prompt 段（2026-11-04：裁切双输入）。

    要点不是"只看框里"，而是"**只读框里的题，但框外照样看**"。
    只写前半句，模型就会把框当成新的一页纸：题干缺条件也照读，
    读出来是一道"看起来完整"的残题 —— 这比读不出来更坏。
    """
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    return f"""

## 本页的框选范围（focus_box）

家长或孩子用鼠标框出了整页中的一块区域，意思是「我要读的是这块里的题」：

- 左上角 x={x:.3f}、y={y:.3f}，宽 {w:.3f}、高 {h:.3f}
- 坐标相对**整页**归一化（0–1，原点在左上角）

判读规则，三条都要守：

1. **只为这块区域里的题输出 `problems`**。框外别的题不要输出。
2. **框外不是无关内容，必须看**。若框内题干出现「如图」「已知…」「接上题」
   「(2)」这类编号、或条件明显不完整（缺已知量、缺图形、缺单位），
   就要回看框外与整页把条件补齐，再写进 `question_text`。
   宁可多看一眼整页，也不能交出一道缺条件的题干。
3. `bbox` / `answer_bbox` 仍按**整页**归一化坐标给出，不是相对框。
"""

#: 判定"这是 0–1000 栅格而不是 0–1 归一化"的阈值。
#: 取 1.5 而不是 1.0：模型偶尔给出 1.02、1.05 这种略微越界的归一化框，
#: 按 1.0 判会被当成栅格除以 1000 直接退化成画不出来 —— 那等于把一个
#: 「只需要夹一下」的框判死。栅格值最小也是几十，1.5 这个坎不会误伤。
_GRID_THRESHOLD = 1.5


def _clamp_box(x: float, y: float, w: float, h: float) -> list[float] | None:
    """把 [x,y,w,h] 夹进图内；退化到画不出来就返回 None。"""
    if not all(map(lambda v: v == v, (x, y, w, h))):  # NaN 检查
        return None
    if w <= 0 or h <= 0:
        return None
    w += min(x, 0.0)
    h += min(y, 0.0)
    x = max(0.0, min(x, 1.0))
    y = max(0.0, min(y, 1.0))
    w = min(w, 1.0 - x)
    h = min(h, 1.0 - y)
    if w < _MIN_BOX_SIDE or h < _MIN_BOX_SIDE:
        return None
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


def _apply_region_overrides(analysis: Any) -> None:
    """网格锚定后处理（2026-11-14，in place）：region/answer_region 的边界线
    标签换算成 0–1000 栅格 bbox，覆盖模型自估的数值。

    主读路径每题两个字段都吃锚定：``region`` → bbox（题目框）、
    ``answer_region`` → answer_bbox（手写块）。标签缺失/畸形时不动原值
    ——网格是精度增强，回退模型自估（旧行为）。
    """
    from deeptutor.agents.homework_reader.grid_anchoring import region_to_bbox

    if not isinstance(analysis, dict):
        return
    for pr in analysis.get("problems") or []:
        if not isinstance(pr, dict):
            continue
        anchored = region_to_bbox(pr.get("region"))
        if anchored is not None:
            pr["bbox"] = dict(zip(("x", "y", "w", "h"), anchored))
        answer_anchored = region_to_bbox(pr.get("answer_region"))
        if answer_anchored is not None:
            pr["answer_bbox"] = dict(zip(("x", "y", "w", "h"), answer_anchored))


def _work_review(raw: Any, answer: str) -> dict[str, Any] | None:
    """Only use a complete transcription of the student's effective work."""
    if not isinstance(raw, dict) or not answer.strip():
        return None
    lines = raw.get("steps")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 12:
        return None
    if not all(isinstance(s, str) and s.strip() and len(s) <= 300 and not s.strip("；; ") == "" for s in lines):
        return None
    def compact(s):
        return "".join(s.split()).replace("；", "").replace(";", "")
    if compact("".join(lines)) != compact(answer):
        return None
    result = {"steps": [s.strip() for s in lines]}
    idx, reason = raw.get("suspect"), raw.get("reason")
    if type(idx) is int and 1 <= idx <= len(lines) and reason in ("计算","列式","单位","推理","抄写"):
        result.update(suspect=idx-1, reason=reason)
    return result


def _teaching_cues(raw: Any, question: str) -> list[dict[str, str]]:
    """Keep only grounded, short excerpts from this question."""
    result = []
    seen = set()
    for cue in raw[:12] if isinstance(raw, list) else []:
        if not isinstance(cue, dict) or cue.get("role") not in ("条件", "已知量", "求解目标"):
            continue
        value = cue.get("text")
        if not isinstance(value, str):
            continue
        value = value.strip()
        if 0 < len(value) <= 60 and value in question and value not in seen:
            result.append({"role": cue["role"], "text": value})
            seen.add(value)
            if len(result) == 3:
                break
    return result


def _to_xywh(value: Any) -> list[float] | None:
    """把模型给的任意一种框收成归一化 [x, y, w, h]；收不动就 None。

    对象形按 ``x/y/w/h`` 读（当前 prompt 的写法），数组形按 ``x1,y1,x2,y2`` 读
    （历史写法）。两种都可能来自 0–1 归一化或 0–1000 栅格，**按分量**判单位
    （2026-12-09：模型偶发在同一数组里混用两种单位，如 [0, 0.728, 1000, 0.272]
    —— 整组判会把 0.728 当成栅格 0.07%，框退化成画不出来）。
    """
    if isinstance(value, dict):
        try:
            nums = [float(value["x"]), float(value["y"]),
                    float(value["w"]), float(value["h"])]
        except (KeyError, TypeError, ValueError):
            return None
        x, y, w, h = (v / 1000.0 if abs(v) > _GRID_THRESHOLD or
                      (i < 2 and abs(v) == 1 and nums[i+2] > _GRID_THRESHOLD)
                      else v for i, v in enumerate(nums))
        return _clamp_box(x, y, w, h)

    if isinstance(value, (list, tuple)) and len(value) == 4:
        try:
            x1, y1, x2, y2 = (float(v) for v in value)
        except (TypeError, ValueError):
            return None
        x1, y1, x2, y2 = (v / 1000.0 if abs(v) > _GRID_THRESHOLD else v for v in (x1, y1, x2, y2))
        # [x1,y1,x2,y2] → 允许倒着写（右下到左上）
        return _clamp_box(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    return None


def _coerce_options(raw: Any) -> dict[str, str]:
    """选择题选项收口：键=选项字母（A–H），值=选项正文。

    接受 {"A": "..."} 对象或 ["A. ...", "B. ..."] 行数组（历史/宽松写法）；
    收不动的条目丢弃，非选择题返回空对象。键统一大写单字母。
    """
    options: dict[str, str] = {}
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, list):
        items = []
        for item in raw:
            text = str(item or "").strip()
            if not text:
                continue
            # 2026-12-05：中国试卷大量使用全角括号选项「（A）80°」，
            # 只认 A./A、 会把四个选项都吞成空，必须单独识别。
            paren = re.match(r"^[（(]\s*([A-H])\s*[）)]\s*(.*)$", text, re.I)
            if paren:
                items.append((paren.group(1).upper(), paren.group(2).strip() or text))
                continue
            # "A．匀速直线运动" / "A. ..." / "A、..." → 拆字母与正文
            stem = text.split("．", 1)[0].split(".", 1)[0].split("、", 1)[0]
            letter = stem.strip().upper()
            if len(letter) == 1 and "A" <= letter <= "H":
                body = text[len(stem):].lstrip("．.、:： ")
                # 2026-12-11：正文为空时**不要拿标号本身兜底**——"C." 存成
                # options["C"]="C." 会让孩子看到「C. C」这种不存在的选项，
                # 讲题也会把它当真实选项推理。宁可缺项，标出来让人重读。
                items.append((letter, body))
            else:
                items.append((None, text))
    else:
        return options
    for letter, body in items:
        if letter is None:
            key = chr(ord("A") + len(options))
        else:
            key = str(letter).strip().upper()[:1]
            if not ("A" <= key <= "H"):
                continue
        body = str(body or "").strip()
        if not body:
            continue
        # 值只是标号自身（"C." "D."）等同于没读出来
        if re.fullmatch(r"[A-H]\s*[.．、]?", body, re.I):
            continue
        options[key] = body[:300]
    return options


def _coerce_marks(raw: Any) -> list[dict[str, Any]]:
    """图注收口：只留**能画出来且文案已知**的标注。

    fail-closed 的两道门：`type` 不在闭集 → 丢；`hint_key` 不在闭集 → 丢。
    框收不动（缺失/退化/超界到画不出）→ 丢。丢掉的标注不补默认值，
    因为一条"位置靠猜、文案靠猜"的红圈比没有红圈更伤信任。
    """
    if not isinstance(raw, list):
        return []
    marks: list[dict[str, Any]] = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        mark_type = str(m.get("type") or "").strip().lower()
        hint_key = str(m.get("hint_key") or "").strip()
        box = _to_xywh(m.get("bbox"))
        if mark_type not in MARK_TYPES or hint_key not in MARK_HINT_KEYS or box is None:
            continue
        label = str(m.get("label") or "").strip()[:24]
        marks.append({
            "type": mark_type,
            "bbox": box,
            "hint_key": hint_key,
            "label": label,
        })
    return marks


def _coerce_id(raw: Any, index: int) -> str:
    """题目 id：模型给了就用（限字符集），没给就按序号造，保证页面内唯一。"""
    text = re.sub(r"[^a-z0-9_-]", "", str(raw or "").strip().lower())[:24]
    return text or f"p{index + 1}"


def _coerce_subject(raw: Any, *, fallback: str = "") -> str:
    """学科：模型给的值必须在闭集内，否则退回调用方给的先验，再不行退 ``other``。

    为什么退 ``other`` 而不是退 ``math``：这个值会一路写进错题本（``Mistake.subject``），
    错标成数学会让家长侧按科目统计失真；``other`` 至少是诚实的"没认出来"。
    """
    value = str(raw or "").strip().lower()
    if value in SUBJECTS:
        return value
    return fallback if fallback in SUBJECTS else "other"


#: 图形讲解 spec（docs/k12/diagram-spec.md）的 kind 闭集与大小上限
#: 2026-11-03：补 geometry（平面几何，替代 GeoGebra）与 mermaid / plot——
#: 读题 prompt 第 10 条本来就让模型对文科出 mermaid、对函数出 plot，
#: 但白名单只放行四种，等于模型乖乖输出了却被后端静默丢掉（提示与闸门不一致）。
_DIAGRAM_KINDS = frozenset(
    {"bar", "venn", "table", "scene3d", "geometry", "plot", "mermaid", "force"}
)
_DIAGRAM_MAX_JSON = 6000  # spec 上限；超限丢弃——宁可没有图，不画失控的图


#: 立体几何题面关键词：命中且读题未出图 → 定向补生成 scene3d
_SOLID_GEOMETRY_RE = re.compile(
    "四面体|三棱锥|正方体|长方体|平行六面体|棱柱|棱锥|棱台|圆锥|圆柱|圆台"
    "|球体|空间向量|空间直角坐标系|异面直线|共面|三视图"
)

#: 三视图题：题面给的是“三个投影”，不是一个可自由摆放的立体。
#: 模型手写的 scene3d 坐标没有和原图投影对齐的校验，画出来“像”但俯视图
#: 常常与原题不一致（2026-12-06 真机：小正方体组合体，3D 俯视图多/少一格）。
#: 没有确定性模板就不画 3D——原卷裁片已经随题保留，宁可不出图，也不出
#: 一张会让孩子看错的图。
_THREE_VIEWS_RE = re.compile("三视图|俯视图|左视图|主视图|正视图")

_FORCE_PROMPT = """你是受力图生成器。根据题面输出一个 force spec JSON，让学生一眼看清"哪些力、朝哪、多大"。

要求：
- {"kind":"force","surface":{"type":"incline","angle":30},"body":{"shape":"block","label":"m"},
  "forces":[{"id":"G","dir":"down","mag":10},{"id":"N","dir":"normal","mag":8.7},
  {"id":"f","dir":"alongUp","mag":5}],"checks":[...]}
- **不要写坐标，也不要写角度**：方向用语义锚 dir，取 down / up / left / right /
  normal（垂直支持面）/ alongDown / alongUp / horizontal，渲染器自己按倾角算；
- surface.type 取 incline（必须给 angle，物理真实的倾角）/ horizontal；悬空不写；
- mag 写真实物理量（N）；同一题内所有力用同一单位，否则长度比例是错的；
- 支持面反力从接触点画起：{"origin":"contact"}；
- 正交分解写 decompose: [{"of":"G","axes":"along-perp"}]；
- checks **必须**包含 {"kind":"equilibrium"}，再补 angle / perpendicular / ratio 至少一条；
- 力的大小算不出来就输出 {}（空对象），不要编数字；
- 只输出一个 JSON 对象，不要 <think>，不要任何多余文字。

题面：
{question_text}
"""

#: 受力题面关键词（模型漏声明 visualization 时的兜底路由）
_FORCE_RE = re.compile(
    "受力|受力图|斜面|摩擦|重力|支持力|拉力|推力|浮力|平衡|匀速下滑|沿斜面|正交分解|弹力|静摩擦|滑动摩擦|牛顿"
)

#: 平面几何题面关键词（模型漏声明 visualization 时的兜底路由）
_GEOMETRY_RE = re.compile(
    "全等|相似|三角形|四边形|平行四边形|矩形|菱形|正方形|梯形|圆|切线|弦|圆心角|圆周角"
    "|等腰|等边|直角|垂直|平行|中点|中线|高|角平分线|勾股|证明|求证|坐标几何|平面直角坐标"
    "|△|⊙|Rt△"
)

_GEOMETRY_PROMPT = """你是平面几何可视化器。根据题面输出一个 geometry spec JSON，让学生看到比例正确的平面图形。

要求：
- {{"kind":"geometry","points":[{{"id":"A","at":[x,y]}}],"segments":[{{"from":"A","to":"B"}}],
  "circles":[{{"center":"O","through":"A"}}],"angles":[{{"vertex":"B","from":"A","to":"C","right":true}}],
  "ticks":[{{"edge":["A","B"],"count":1}}],"checks":[…]}}
- points[].at 是 [x,y]，**y 轴向上**，单位随意但比例必须真实——直角要真 90°、中点要真中点，
  否则孩子会看着图算错；坐标凑不齐就输出 {{}}（空对象），不要"大概画一个"。
- 边写 segments；圆写 circles（半径优先写 "through":"圆上一点"，不要自己算半径）；
  直角写 angles[].right: true；等长边写 ticks[].count；
  题目里看不见的线写 "style":"dashed"、老师加的辅助线写 "style":"aux"。
- checks **必须≥2 条**，逐条写可验证的几何事实：
  {{"kind":"perpendicular","a":["A","B"],"b":["B","C"]}}、
  {{"kind":"length","edge":["A","B"],"equals":5}}、
  {{"kind":"angle","vertex":"B","from":"A","to":"C","deg":90}}、
  {{"kind":"collinear","points":["A","O","B"]}}、
  {{"kind":"onCircle","point":"A","center":"O","through":"B"}}。
- 只输出一个 JSON 对象，不要 <think>，不要任何多余文字。

题面：
{question_text}
"""

_SCENE3D_PROMPT = """你是立体几何可视化器。根据题面输出一个 scene3d spec JSON，让学生看到可拖旋的立体图。

**第一选择：模板参数（强烈优先）**。题面是下列标准形体之一时，只输出
{{"kind":"scene3d","template":{{"kind":"cuboid","params":{{...}}}}}}——
坐标由系统确定性构造（同一道题每次画出来完全一样），**不要自己写 points/edges/faces/checks**：
- cuboid（正方体/长方体）：params {{a, b, c}} 是三条棱长（题给数值；**没给就省略**，
  系统用标准比例，不要目测；正方体只给 a）。题面用 A′B′C′D′ 时加 "top_suffix":"prime"。
- parallelepiped（平行六面体）：params {{a:"AB", b:"AD", c:"AA₁",
  bad:"∠BAD 度数", baa:"∠BAA₁ 度数", daa:"∠DAA₁ 度数"}}（直角写 90，没给的角省略）。
- quadrilateral3d（空间四边形 O-A-B-C）：params {{vertices:["O","A","B","C"],
  extra_points:[{{"id":"M","on":["O","A"],"ratio":2}},{{"id":"N","mid":["B","C"]}}],
  segments:[["M","N"]]}}——ratio 表示 |O→M| : |M→A| = 2；mid 表示中点；
  segments 是题目要求连的线（如"求 MN"）。
- tetrahedron（三棱锥/四面体）：params {{side:底边, height:高,
  vertices:["O","A","B","C"]}}（第一个是顶点）；正四面体加 "regular":true。
- prism（直棱柱）：params {{sides:3, side:底边, height:高}}。
- pyramid（正棱锥）：params {{sides:4, side:底边, height:高, apex:"P"}}。
- **题给长度与所求目标（必须）**：题给的每段长度标到棱上——
  params.edge_labels:{{"AB":"4","AD":"3","AA1":"3"}}（键=两端点连写，方向无关）；
  题目所求的线段写 params.target:{{"from":"A","to":"C1"}}——渲染器画成
  金色虚线并自动标 "AC₁ = ?"。**没给长度的棱绝不编数字。**

不是以上标准形体（圆锥/球/台体/组合体/斜棱柱/非标准四面体…）才手写坐标：
- {{"kind":"scene3d","points":[{{"id":"A","at":[x,y,z]}}],"edges":[{{"from":"A","to":"B"}}],"faces":[{{"ids":["A","B","C"]}}],"checks":[…]}}
- points[].at 是 [x,y,z]，z 轴向上；坐标必须严格满足题给的长度/角度/中点/平行关系；
- faces 每面 {{"ids":[…]}} = 该面点的 id 数组（≥3 个），不要写 vertices 等别名；
- 看不见的棱写 "style":"dashed"；faces 逐面列出顶点（让渲染器画半透明面）；
- checks 逐条写出可验证的几何事实（仅四种：{{"kind":"length","edge":["A","B"],"equals":4}}、
  {{"kind":"angle","vertex":"A","from":"B","to":"C","deg":60}}、
  {{"kind":"ratio","path":["O","M"],"of":["M","A"],"ratio":2}}、
  {{"kind":"dot","a":["A","B"],"b":["A","D"],"equals":0}}）。
- 题目用空间坐标系/向量时加 axes: {{"origin":"O","length":5,"ticks":2}}；
- 可选「一个可调参数」（仅手写坐标的 spec）：题目在讨论"某点在线段上移动 / 某个角变化"时，
  加 "param"，让孩子拖一个滑块看整张图怎么变：
    "param": {{"point":"P","label":"拖动改变 P 在 AB 上的位置",
              "from":[x0,y0,z0],"to":[x1,y1,z1],"min":0,"max":1,"value":0.5,"unit":""}}
  point 必须是已存在的点；from/to 是该点移动的两个端点位置；**默认位置必须让 checks 全部成立**；
  一个 spec 最多一个 param，不要给无关的点加。
- 用模板时仍可给 steps（3-5 步，每步 {{"claim","view":{{"yaw","pitch"}},"focus":[点id]}}），
  focus 用模板里的点 id（如 A、B、C、M、N）。
- 只输出一个 JSON 对象，不要 <think>，不要任何多余文字。

题面：
{question_text}
"""


def _expand_scene3d_template(raw: dict[str, Any]) -> dict[str, Any] | None:
    """``{"kind":"scene3d","template":{kind,params}}`` → 确定性构造的完整 spec。

    WP9-13（2026-11-09）：坐标不再由模型目测。模板只接管几何体本身
    （points/edges/faces/checks/view）；读题模型给的 title/caption/steps 是
    "讲解语义"，仍然保留——但 steps 的 focus 必须落在模板真实存在的点上，
    否则该步丢弃（指向不存在点的聚焦等于没聚焦）。
    """
    built = build_template_scene3d(raw.get("template"))
    if built is None:
        return None
    for key in ("title", "caption"):
        text = raw.get(key)
        if isinstance(text, str) and text.strip():
            built[key] = text.strip()[:40]
    steps = raw.get("steps")
    if isinstance(steps, list) and steps:
        label_to_id = {
            str(p.get("label")): str(p.get("id"))
            for p in built.get("points", [])
            if p.get("label") and p.get("id")
        }
        ids = {str(p.get("id")) for p in built.get("points", []) if p.get("id")}
        kept: list[dict[str, Any]] = []
        for st in steps:
            if not isinstance(st, dict):
                continue
            claim = str(st.get("claim") or "").strip()
            view = st.get("view")
            if not claim or not isinstance(view, dict):
                continue
            yaw, pitch = view.get("yaw"), view.get("pitch")
            if not isinstance(yaw, (int, float)) or not isinstance(pitch, (int, float)):
                continue
            focus_raw = st.get("focus") if isinstance(st.get("focus"), list) else []
            focus = []
            for name in focus_raw:
                pid = label_to_id.get(str(name), str(name))
                if pid in ids and pid not in focus:
                    focus.append(pid)
            step: dict[str, Any] = {
                "claim": claim[:60],
                "view": {"yaw": float(yaw), "pitch": float(pitch)},
                "focus": focus,
            }
            zoom = view.get("zoom")
            if isinstance(zoom, (int, float)):
                step["view"]["zoom"] = float(zoom)
            kept.append(step)
        if kept:
            built["steps"] = kept[:5]
    if "axes" not in built and isinstance(raw.get("axes"), dict):
        built["axes"] = raw["axes"]
    constraints = raw.get("constraints")
    if isinstance(constraints, list):
        cleaned = [str(x).strip()[:40] for x in constraints if str(x).strip()]
        if cleaned:
            built["constraints"] = cleaned[:5]
    return built


def _coerce_diagram(raw: Any) -> dict[str, Any] | None:
    """读题输出的图形讲解 spec 白名单化（整页级第一道闸）。

    丢弃策略（宁缺毋滥）：kind 不在闭集、不是 dict、序列化超限——一律 None。
    spec 内部结构由前端 isDiagramSpec + 渲染器兜底，这里只拦"模型把自由文本
    塞进 diagram"这类失控输出。

    WP9-13：scene3d 带 ``template`` 时在这里就地展开成确定性坐标。模板展开
    失败且模型没写 points → None（不要一张只剩 template 字段的空图）。
    """
    if not isinstance(raw, dict):
        return None
    if str(raw.get("kind") or "") not in _DIAGRAM_KINDS:
        return None
    if raw.get("kind") == "scene3d" and raw.get("template") is not None:
        expanded = _expand_scene3d_template(raw)
        if expanded is not None:
            raw = expanded
        elif not raw.get("points"):
            return None
    if raw.get("kind") == "scene3d" and isinstance(raw.get("steps"), list):
        # steps focus 归一化：每步 focus 必须是字符串数组（anatomy 式分步消隐）
        raw["steps"] = [
            {**st, "focus": [x for x in st.get("focus", []) if isinstance(x, str)]}
            if isinstance(st, dict) and isinstance(st.get("focus"), list) else st
            for st in raw["steps"]
        ]
    if raw.get("kind") == "scene3d" and isinstance(raw.get("faces"), list):
        # face 字段归一化：LLM 曾输出 "vertices"（真机 2026-11-04 崩溃源），
        # 渲染器契约是 "ids"。别名映射在此完成，缓存里的历史响应也随之修复。
        raw["faces"] = [
            {**f, "ids": f.get("ids") if isinstance(f.get("ids"), list) else f.get("vertices")}
            if isinstance(f, dict) else f
            for f in raw["faces"]
        ]
    try:
        payload = json.dumps(raw, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    if len(payload) > _DIAGRAM_MAX_JSON:
        return None
    return raw


class HomeworkReaderAgent(BaseAgent):
    """Read homework photos into structured problems (multi-problem pages)."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        vision_model: str | None = None,
        language: str = "zh",
        **kwargs: Any,
    ):
        super().__init__(
            module_name="homework_reader",
            agent_name="homework_reader_agent",
            api_key=api_key,
            base_url=base_url,
            model=model,
            language=language,
            **kwargs,
        )
        self.vision_model = vision_model or model
        #: 视觉模型的输出上限（模型条目可声明 max_output_tokens；glm-4v-flash 等免费
        #: 视觉模型上限 1024——超限智谱直接 400 码 1210，整个读题挂掉）。
        self.vision_max_tokens: int | None = None
        #: 读题延迟纪律（2026-11-08 真机复盘）：deepseek-flash 是混合推理模型，
        #: 默认开思考，同一张图读题 107s。必须传 **"none"**（关思考哨兵值）——
        #: 链路按 reasoning_params 把它翻译成 extra_body thinking.type=disabled
        #: （实测 1.2s）。传 "low" 会落在关思考哨兵集之外，反而显式开启思考。
        # 2026-11-27：volcengine（火山方舟 AgentPlan）的 GLM/DeepSeek flash 同样默认
        # 开思考——一张整页卷读题会跑到 60–100 秒。读题是感知任务，关思考后
        # 实测回到数秒级；binding 在 reasoning_params 里翻译成 thinking.type=disabled。
        self.read_effort: str | None = (
            "none"
            if str(getattr(self, "binding", "") or "").lower()
            in {"deepseek", "volcengine", "byteplus"}
            else None
        )
        prompt_file = Path(__file__).parent / "prompts" / "homework_reader.md"
        self._prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else ""
        if not self._prompt:
            # 提示词缺失 = 安装损坏：绝不静默继续（静默失败会让前端"转圈后无结果"）
            raise RuntimeError(f"homework_reader 提示词缺失: {prompt_file}")

    # ==================== Public API ====================

    async def split_page(self, image_base64: str) -> dict[str, Any]:
        """逐题分析第 1 步：整页轻调用**只切题**（题号 + bbox + 摘要，不解题）。

        输出极小（每题 ~40 tokens），数秒返回——用户先看到"这页有几道题、
        各在哪"，随后逐题精读增量出现（WP9-12 逐题分析管线）。

        网格锚定（2026-11-14）：发出的图叠加了带标签的参考网格，模型报告
        每题的边界线标签（region），本方法换算回 0–1000 栅格 bbox——真机
        复盘证明模型直接估 bbox 会输出均匀假网格（cc8707be9bd0 会话）。
        region 缺失/畸形时回退模型自估的 bbox（旧行为）。
        """
        prompt_file = Path(__file__).parent / "prompts" / "homework_split.md"
        prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else "识别这页作业里的每道题，输出 subject 与 problems[{id,region,bbox,brief}] JSON。"
        from deeptutor.agents.homework_reader.grid_anchoring import (
            draw_anchor_grid,
            region_to_bbox,
        )

        send_image = draw_anchor_grid(image_base64)
        chunks: list[str] = []
        async for chunk in self.stream_llm(
            reasoning_effort=self.read_effort,
            user_prompt="",
            system_prompt="",
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": send_image}},
                ],
            }],
            temperature=0.1,
            model=self.vision_model or self.get_model(),
            max_tokens=self.vision_max_tokens or 2000,
        ):
            chunks.append(chunk)
        raw = "".join(chunks)
        try:
            analysis = extract_json(raw)
        except Exception as exc:  # noqa: BLE001 — JSON 语法错：带错重试一次
            retry_prompt = prompt + (
                f"\n\n**重试：上一轮输出不是合法 JSON（{str(exc)[:80]}）。"
                "重新输出完整闭合的 JSON 对象，保持字段不变，brief 只保留前 20 字。**"
            )
            chunks2: list[str] = []
            async for chunk2 in self.stream_llm(
                reasoning_effort=self.read_effort,
                user_prompt="",
                system_prompt="",
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": retry_prompt},
                        {"type": "image_url", "image_url": {"url": send_image}},
                    ],
                }],
                temperature=0.1,
                model=self.vision_model or self.get_model(),
                max_tokens=self.vision_max_tokens or 2000,
            ):
                chunks2.append(chunk2)
            try:
                analysis = extract_json("".join(chunks2))
            except Exception:  # noqa: BLE001 — 两轮都失败才报错
                return {"ok": False, "error": f"切题输出无法解析: {str(exc)[:80]}",
                        "subject": "other", "problems": []}
        if not isinstance(analysis, dict):
            return {"ok": False, "error": "切题输出无法解析", "subject": "other", "problems": []}
        problems = []
        for i, pr in enumerate(analysis.get("problems") or []):
            if not isinstance(pr, dict):
                continue
            # 网格锚定优先:region 标签换算出的 bbox 比模型自估准得多
            anchored = region_to_bbox(pr.get("region"))
            if anchored is not None:
                bbox = dict(zip(("x", "y", "w", "h"), anchored))
            else:
                bbox = pr.get("bbox") or {}
            if not all(k in bbox for k in ("x", "y", "w", "h")):
                continue
            problems.append({
                "id": str(pr.get("id") or f"p{i + 1}"),
                "bbox": {k: bbox[k] for k in ("x", "y", "w", "h")},
                "brief": str(pr.get("brief") or "")[:80],
            })
        # 尾题检测(2026-11-14):对页面底部区域再切一次,按题号去重合并。
        # 阈值 940:box 底部超过 94% 才跳过——真机复盘,split 对页尾题时切时漏
        # (题21 两次提交一次有一次没有),且模型给最低题框的高度忽大忽小,
        # 紧阈值会整段失效;底部复查是轻调用,靠题号去重防重复。
        if len(problems) >= 3:
            lowest = max(float(p["bbox"]["y"]) + float(p["bbox"]["h"]) for p in problems)
            if lowest <= 940:
                import re as _re

                def _bno(t: str) -> int | None:
                    m = _re.match(r"\s*(\d{1,2})[．.、]", (t or "").strip())
                    return int(m.group(1)) if m else None

                known = {_bno(p["brief"]) for p in problems}
                known_nums = sorted(n for n in known if n is not None)
                lowest_pr = max(problems, key=lambda q: float(q["bbox"]["y"]) + float(q["bbox"]["h"]))
                lowest_top = float(lowest_pr["bbox"]["y"])
                for cand in await self._split_tail_band(image_base64, lowest_top, lowest,
                                                        known_numbers=known_nums):
                    n = _bno(cand["brief"])
                    if n is not None and n in known:
                        continue  # 题号重复 = 同题,不合并
                    problems.append(cand)
        return {
            "ok": bool(problems),
            "subject": str(analysis.get("subject") or "other"),
            "problems": problems,
        }

    async def _split_tail_band(self, image_base64: str, lowest_top: float,
                               lowest_bottom: float,
                               known_numbers: list[int] | None = None) -> list[dict[str, Any]]:
        """尾题检测(2026-11-14):主切题后页面下沿仍有大段未覆盖 → 只对底部
        区域再切一次。真机复盘:八上期末卷第 4 页题21 漏切,而漏题检测依赖
        题号连续性,最大题号之后缺号根本探不到——底部带重切是兜底防线。

        返回换算回整页 0-1000 栅格的候选题(id 加 tail 前缀防撞)。
        lowest_bottom 保留在签名里兼容调用方，但坐标映射只认裁剪原点
        （lowest_top-60），见 _tail_y_full。"""
        try:
            import base64 as _b64
            import io as _io
            import time as time_mod

            from PIL import Image as _Image

            from deeptutor.agents.homework_reader.grid_anchoring import (
                draw_anchor_grid,
                region_to_bbox,
            )

            header, _, b64 = image_base64.partition(",")
            img = _Image.open(_io.BytesIO(_b64.b64decode(b64))).convert("RGB")
            W, H = img.size
            # 从最低题框的**顶部**上方 6% 裁起:漏切的题在最低题附近或下方,
            # 从底部裁起只会看到漏切题的下半截(真机复盘 2026-11-14)——
            # 连最低题一起进裁剪图,靠题号去重把它剔掉。
            y0 = max(0, int((lowest_top / 1000 - 0.06) * H))
            band = img.crop((0, y0, W, H))
            buf = _io.BytesIO()
            band.save(buf, "JPEG", quality=88)
            crop_url = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode()
            crop_frac = (H - y0) / H  # 裁剪图占整页高度的比例

            prompt_file = Path(__file__).parent / "prompts" / "homework_split.md"
            prompt = (
                prompt_file.read_text(encoding="utf-8")
                + "\n\n**本次输入是某页底部区域的裁剪放大图**——主切题可能漏掉了这里的题。"
                  "只切这张图里的题;若图里没有完整题目,返回空 problems。"
            )
            if known_numbers:
                prompt += (
                    f"\n\n**主切题已切出的题号:{known_numbers}。**这张底部区域里"
                    "如果还有其它题号的题(比如紧随其后的下一题),必须完整切出来——"
                    "漏题是本任务最严重的错误。"
                )
            send = draw_anchor_grid(crop_url)
            chunks: list[str] = []
            async for chunk in self.stream_llm(
                reasoning_effort=self.read_effort,
                user_prompt="",
                system_prompt="",
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": send}},
                ]}],
                temperature=0.1,
                model=self.vision_model or self.get_model(),
                max_tokens=self.vision_max_tokens or 2000,
            ):
                chunks.append(chunk)
            analysis = extract_json("".join(chunks))
            if not isinstance(analysis, dict):
                analysis = {}
            problems_raw = analysis.get("problems") or []
            # 模型非确定性(2026-11-14):底部复查偶发空手——带已知题号提示重试一次
            if not problems_raw and known_numbers:
                retry_cap: list[str] = []
                async for chunk in self.stream_llm(
                    reasoning_effort=self.read_effort,
                    user_prompt="",
                    system_prompt="",
                    messages=[{"role": "user", "content": [
                        {"type": "text", "text": prompt
                         + "\n\n**重申:上一轮你返回了空 problems,但底部区域大概率"
                           "有未切的题。仔细看图,逐题检查。**"},
                        {"type": "image_url", "image_url": {"url": send}},
                    ]}],
                    temperature=0.1,
                    model=self.vision_model or self.get_model(),
                    max_tokens=self.vision_max_tokens or 2000,
                ):
                    retry_cap.append(chunk)
                analysis2 = extract_json("".join(retry_cap))
                problems_raw = analysis2.get("problems") or [] if isinstance(analysis2, dict) else []
            out = []
            for i, pr in enumerate(problems_raw):
                if not isinstance(pr, dict):
                    continue
                bbox = region_to_bbox(pr.get("region"))
                if bbox is None:
                    legacy = pr.get("bbox") or {}
                    if not all(k in legacy for k in ("x", "y", "w", "h")):
                        continue
                    bbox = _legacy_bbox_grid(legacy)
                    if bbox is None:
                        continue
                # 裁剪图坐标 → 整页坐标(y 按比例平移,x 不变)
                x, y, w, h = (float(v) for v in bbox)
                y_full = _tail_y_full(y, crop_frac, lowest_top)
                out.append({
                    "id": f"tail{i + 1}",
                    "bbox": {"x": x, "y": max(0, y_full), "w": w, "h": h},
                    "brief": str(pr.get("brief") or "")[:80],
                })
            return out
        except Exception:  # noqa: BLE001 — 尾题检测是兜底,失败绝不影响主流程
            return []

    async def locate_handwriting(self, image_base64: str) -> list[dict[str, Any]]:
        """空白卷还原专用：一次视觉调用列出整页所有手写/红笔区域。

        与逐题读题的 answer_bbox 互补——大片解答过程的手写块、答题卡圈改、
        老师红笔批注都在这里框出来（reader 的 answer_bbox 每题只有一个、
        大片手写经常没有框）。输出 regions[{bbox{x,y,w,h}, kind}]。
        """
        prompt_file = Path(__file__).parent / "prompts" / "homework_blank.md"
        prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else "框出这页试卷上所有手写与红笔内容，输出 {regions:[{bbox:{x,y,w,h},kind}]} JSON。"
        analysis: dict[str, Any] | None = None
        raw = ""
        # 视觉调用偶发瞬断/空响应（实测 2026-11-13）：最多两发，仍失败退回兜底蒙版
        for attempt in range(2):
            chunks: list[str] = []
            try:
                async for chunk in self.stream_llm(
                    # 定位是纯感知任务不需要推理——推理型视觉模型会把预算烧在
                    # <think> 里导致 JSON 被截断（实测两连败），必须关掉思考。
                    reasoning_effort="minimal",
                    user_prompt="",
                    system_prompt="",
                    messages=[{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": image_base64}},
                        ],
                    }],
                    temperature=0.1,
                    model=self.vision_model or self.get_model(),
                    max_tokens=max(self.vision_max_tokens or 0, 4000),
                ):
                    chunks.append(chunk)
            except Exception as exc:  # noqa: BLE001 — 单发失败重试
                logger.warning("handwriting locate attempt {} errored: {}", attempt + 1, exc)
                continue
            raw = "".join(chunks)
            try:
                parsed = extract_json(raw)
            except Exception as exc:  # noqa: BLE001 — 空响应/坏 JSON 不上抛，走重试
                logger.warning(
                    "handwriting locate attempt {} unparsable ({} chars): {} | {}",
                    attempt + 1, len(raw), raw[:120], exc,
                )
                continue
            if isinstance(parsed, dict):
                analysis = parsed
                break
        if not isinstance(analysis, dict):
            return []
        regions: list[dict[str, Any]] = []
        for r in analysis.get("regions") or []:
            if not isinstance(r, dict):
                continue
            bbox = r.get("bbox") or {}
            if not all(k in bbox for k in ("x", "y", "w", "h")):
                continue
            regions.append({
                "bbox": {k: bbox[k] for k in ("x", "y", "w", "h")},
                "kind": str(r.get("kind") or "answer"),
            })
        return regions

    async def read_single(
        self,
        image_base64: str,
        *,
        grade_band: str = "",
        subject: str = "",
        brief: str = "",
        page_no: str = "p1",
    ) -> dict[str, Any]:
        """逐题分析第 2 步：单题精读（配裁剪图使用——调用方先把 bbox 裁出来）。

        复用读题主 prompt + "只有一道题"注记；输出与 process 同形（单题数组）。
        """
        hint = (
            f"（系统注：这张图是整页作业裁出的一道题（原题号 {page_no}），里面只有一道题。"
            "转写四条铁律："
            "① question_text 必须是**原题完整叙述**——保留「如图」「已知」「则…应满足（）」"
            "这些句子，一个字不许精简；"
            "② 题干与选项里的**数学式一律写成 $…$ 包裹的 LaTeX**（$\\frac{1}{2}a$、"
            "$\\sqrt{53}$、$\\angle BAA_1=60°$），不要写 1/2a 这种斜式；"
            "③ 选择题的选项**每行以 A．B．C．D．开头**（与原题版式一致），"
            "选项内容逐字照抄，不许把四个选项拼成一行；"
            "④ 绝不改写、绝不补全、绝不新编。）"
        )
        result = await self.process(
            image_base64,
            hint_text=hint + (f" 题干开头应为：{brief[:40]}" if brief else ""),
            grade_band=grade_band,
            subject=subject,
            # 单题裁块：坐标系必须原样保留（调用方要把它反映射回整页），
            # 且通道开关走 read_single 自己的配置位。
            entry="read_single",
            allow_straighten=False,
        )
        return result

    def _vision_gate(self) -> dict[str, Any] | None:
        """没有可用视觉模型时返回结构化错误；有则 None。

        声明驱动（2026-11-08）：读题执行者 = model_catalog 里声明
        ``capabilities.vision: true`` 的模型条目（select_vision_profile），
        与"辅导/批改用的主模型"分工——主模型是纯文本不再阻塞读题，
        只要配置里有任何一个会看图的模型。

        话术区分（2026-12-09）：没配任何模型/密钥与"配了纯文本模型"给不同文案。
        """
        catalog = _load_vision_catalog()
        if select_vision_profile(catalog) is None:
            return no_vision_result(catalog)
        return None

    async def _read_via_baidu(
        self,
        image_base64: str,
        *,
        grade_band: str = "",
        subject: str = "",
        focus_box: dict[str, float] | None = None,
        prepared: Any = None,
        entry: str = "read_paper",
    ) -> dict[str, Any] | None:
        """百度 OCR 通道（读题双通道的 PRIMARY，2026-12-04）。

        ``prepared`` 是 ``vision_pipeline.Prepared``：``image_base64`` 已经是它
        预处理后的图（矫正图或原图），本方法只负责"用哪张图"的如实回报——
        返回体的 ``image.space`` 必须与 bbox 的参照系一致。

        OCR 拿到的是**纯文本题干**（无 LaTeX、无 steps、无 diagram 声明），
        归一化后仍走 _coerce_problems 同一闸门；scene3d/force/geometry 的
        定向补生成继续生效（它们吃 question_text 文本，与读图无关）。
        失败且 ``fallback_to_vision`` 开启时返回 None → 调用方回退 vision
        直读；关闭时返回结构化 ocr_failed 错误。每次调用落通道遥测。
        """
        import time as _time

        from deeptutor.agents.homework_reader.baidu_ocr import (
            load_settings,
            log_reader_event,
            read_questions,
        )
        from deeptutor.agents.homework_reader.vision_pipeline import (
            log_event as log_vision_event,
        )

        settings = load_settings()
        started = _time.monotonic()
        # 参照系随图走：矫正过就回报矫正图，前端/归档/标注全用它，不能各用一张。
        image_block = (
            {"space": prepared.space, "url": prepared.image}
            if prepared is not None and prepared.straightened
            else {"space": "original", "url": None}
        )
        outcome = await read_questions(image_base64, settings)
        latency_ms = int((_time.monotonic() - started) * 1000)
        questions = outcome.get("questions") or []
        ok = bool(outcome.get("ok")) and bool(questions)
        engine = str(outcome.get("engine") or "")
        log_reader_event(
            channel="baidu_ocr",
            source="process",
            ok=ok,
            n_problems=len(questions),
            latency_ms=latency_ms,
            error=str(outcome.get("error") or ""),
            engine=engine,
        )
        # 全入口统一视图（与 reader_channel 并存：后者是读题专属的历史指标）
        log_vision_event(
            entry=entry,
            channel="primary",
            engine=engine,
            ok=ok,
            latency_ms=latency_ms,
            straightened=bool(prepared is not None and prepared.straightened),
            error=str(outcome.get("error") or ""),
            chars=len(questions),
        )
        if not ok:
            self.logger.warning(
                "baidu_ocr read failed (fallback=%s, %d ms): %s",
                settings.get("fallback_to_vision"), latency_ms, outcome.get("error"),
            )
            if settings.get("fallback_to_vision", True):
                return None
            return {
                "ok": False,
                "problems": [],
                "marks": [],
                "subject": "",
                "error_kind": "ocr_failed",
                "error": f"百度试卷切题识别失败：{outcome.get('error') or '未知错误'}",
                "reader_channel": "baidu_ocr",
                "corrected": bool(prepared is not None and prepared.straightened),
                "image": image_block,
            }
        # OCR 条目已按读题 schema 归一化，直接进同一闸门（bbox xywh、选项收口等）
        problems = _coerce_problems(questions)
        if focus_box and problems:
            problems = _keep_problems_in_box(problems, focus_box, self.logger)
        page_subject = _coerce_subject("", fallback=subject)
        self.logger.info(
            "baidu_ocr read completed - problems: %d subject: %s (%d ms)",
            len(problems), page_subject, latency_ms,
        )
        result: dict[str, Any] = {
            "ok": bool(problems),
            "problems": problems,
            "marks": [],  # OCR 通道无图注（红圈标注）能力
            "subject": page_subject,
            "paper_title": str(outcome.get("paper_title") or ""),
            "diagram": None,
            "corrected": bool(prepared is not None and prepared.straightened),
            "image": image_block,
            "reader_channel": "baidu_ocr",
            "reader_engine": engine,
            "raw": outcome.get("raw"),
        }
        # 2026-12-05：OCR 通道默认不再做读题期几何/3D/受力补图。
        # 真机 8 页八下数学：5 道几何题并行补图 + 每题 2 次校验，单页从
        # 2s 拖到 29–57s；而原卷裁剪图本来就随题保留，详情/讲题直接看原图。
        # 需要结构化图形时由“画图讲”按需生成，不再让读题替它买单。
        if os.environ.get("DEEPTUTOR_OCR_SUPPLEMENTS", "0") == "1":
            await self._supplement_scene3d(problems)
            await self._supplement_force(problems)
            await self._supplement_geometry(problems)
        return result

    async def process(
        self,
        image_base64: str,
        hint_text: str = "",
        session_id: str = "default",
        *,
        grade_band: str = "",
        subject: str = "",
        focus_box: dict[str, float] | None = None,
        entry: str = "read_paper",
        allow_straighten: bool = True,
    ) -> dict[str, Any]:
        """读一页作业，返回结构化题目列表 + 图上标注。

        ``grade_band`` / ``subject`` 是**家长侧已知的先验**，不是必填：学段从设置里来，
        学科多数时候空着（由模型从图里判，见 ``SUBJECTS``）。两者都会写进 prompt，
        让"读"这件事知道自己在读几年级的什么科目 —— 同一句"求 x"，小学是解方程、
        高中是函数零点，读法不同，框的位置也不同。

        Returns::

            {
              "ok": bool,
              "problems": [{id, question_text, question_latex, answer_text,
                            bbox, answer_bbox, confidence}],
              "marks": [{type, bbox, hint_key, label}],
              "subject": str,          # 学科闭集值，逐页一个
              "corrected": bool,
              "image": {space: "original" | "corrected", url: str | None},
            }

        `bbox` / `answer_bbox` / `marks[].bbox` 全是归一化 ``[x, y, w, h]``（0–1），
        参照系为 ``image.url`` 指向的那张图。拍照卷走 PRIMARY 通道时先做文档
        矫正，此时返回 ``image.space="corrected"`` + 矫正图 url（``corrected=True``），
        前端与归档都必须用这张图做参照系；未矫正/LEGACY 通道仍为
        ``space="original"`` + ``url=None``（沿用"本地同一份像素"，normalizeShot
        已保证预览图与上传图同源）。
        """
        # 读题双通道（2026-12-04 统一网关版）：PRIMARY = 文档矫正 + OCR 结构化，
        # LEGACY = vision 直读原图。通道与预处理由 vision_pipeline 统一决定（见其
        # 模块头：入口级开关、降级规则、遥测）。
        # 注意矫正只对整页拍照生效 —— 框选裁切图的 bbox 要反映射回原图，坐标系
        # 再变一次必然错位，所以 focus_box 场景跳过矫正。
        # 2026-12-04：单题精读（read_single）同样跳过 —— 调用方拿到的是"整页裁
        # 出来的一块"，之后要用裁剪矩形把 bbox 反映射回整页；若这里对裁块再做
        # 一次透视矫正，图的尺寸/内容都变了，反映射就成了一次纯错位（vlm 引擎
        # 才会触发，paper_cut_edu 不矫正所以之前没暴露）。
        from deeptutor.agents.homework_reader.vision_pipeline import (
            prepare_image,
            resolve_entry_channel,
        )

        prepared = None
        if resolve_entry_channel(entry) == "primary":
            if not focus_box and allow_straighten:
                prepared = await prepare_image(image_base64, entry=entry)
            ocr_result = await self._read_via_baidu(
                prepared.image if prepared else image_base64,
                grade_band=grade_band,
                subject=subject,
                focus_box=focus_box,
                prepared=prepared,
                entry=entry,
            )
            if ocr_result is not None:
                return ocr_result
            # OCR 失败降级 vision：沿用同一张图（摆正对视觉模型同样有利，且与
            # OCR 结果同参照系），image.space 会如实标注 corrected。
            if prepared is not None and prepared.straightened:
                image_base64 = prepared.image

        import time as _time
        _started = _time.monotonic()

        gate = self._vision_gate()
        if gate is not None:
            # 视觉能力门禁（2026-11-08 真机复盘）：纯文本模型"看不见"作业图，
            # 会按 prompt 的"图里不是题目"分支返回 subject=other + 空数组——
            # 孩子看到"没找到题，再拍一张"，拍一百张也不会好（同 T5.1 教训：
            # 这是系统的问题，不是这张图的问题）。发模型前拦下，给可行动的错误。
            return gate
        # 网格锚定（2026-11-14）：发给模型的图叠加带标签的参考网格，模型按
        # region 标签报告边界、系统换算回数值（见 grid_anchoring 模块头）——
        # 直接估 bbox 实测会输出均匀假网格（cc8707be9bd0 会话复盘）。
        from deeptutor.agents.homework_reader.grid_anchoring import draw_anchor_grid

        image_for_model = draw_anchor_grid(image_base64)
        analysis = await self._analyze(
            hint_text,
            image_for_model,
            grade_band=grade_band,
            subject=subject,
            focus_box=focus_box,
        )
        _apply_region_overrides(analysis)
        problems = _coerce_problems(_grid_answers(analysis))
        if not problems:
            # 门控修复：仅当首轮无可用题目时触发一次
            self.logger.info("homework read - no problems, running repair pass")
            analysis = await self._analyze(
                hint_text,
                image_for_model,
                repair=True,
                grade_band=grade_band,
                subject=subject,
                focus_box=focus_box,
            )
            _apply_region_overrides(analysis)
            problems = _coerce_problems(_grid_answers(analysis))

        # 焦点框的**后置兜底**：模型可能只在框内找题而漏掉"条件在框上方"的情况。
        # 框选时题目数量应显著少于整页（框只圈一两道），若框选结果仍给出整页那么多题，
        # 说明模型忽略了框 —— 这时按 bbox 中心做一次几何过滤，比纠正 prompt 更确定。
        if focus_box and problems:
            problems = _keep_problems_in_box(problems, focus_box, self.logger)

        # 立体几何题定向补生成 scene3d（读题未出图时的兜底，并行）
        await self._supplement_scene3d(problems)
        # 物理受力题定向补生成 force（同上；两类互不冲突，各查各的题）
        await self._supplement_force(problems)
        # 平面几何题定向补生成 geometry（同上；第三类兜底）
        await self._supplement_geometry(problems)
        marks = _coerce_marks(analysis.get("marks")) if problems else []
        page_subject = _coerce_subject(analysis.get("subject"), fallback=subject)
        self.logger.info(
            "homework read completed - problems: %d marks: %d subject: %s",
            len(problems), len(marks), page_subject,
        )
        # vision 通道遥测（与 baidu_ocr 对称，双通道 A/B 的量化依据）
        from deeptutor.agents.homework_reader.baidu_ocr import log_reader_event

        _latency_ms = int((_time.monotonic() - _started) * 1000) if _started else 0
        log_reader_event(
            channel="vision_llm",
            source="process",
            ok=bool(problems),
            n_problems=len(problems),
            latency_ms=_latency_ms,
        )
        return {
            "ok": bool(problems),
            "problems": problems,
            "marks": marks,
            "subject": page_subject,
            # 卷名（2026-11-15）：页眉的试卷标题，整卷会话命名优先用它（比"首题前 18 字"可读）
            "paper_title": str(analysis.get("paper_title") or "").strip(),
            # 图形讲解 spec（整页级，可缺省）：T5.3/T5.4 渲染器的数据来源
            "diagram": _coerce_diagram(analysis.get("diagram")),
            "reader_channel": "vision_llm",
            "corrected": bool(prepared is not None and prepared.straightened),
            # 参照系必须与 bbox 一致：矫正过就把矫正图交出去，否则前端画框会
            # 整体偏移（2026-12-04 统一网关接入时明确的一条硬约束）。
            "image": (
                {"space": prepared.space, "url": prepared.image}
                if prepared is not None and prepared.straightened
                else {"space": "original", "url": None}
            ),
            "raw": analysis,
        }

    # ==================== Internals ====================

    @staticmethod
    def _verify_scene3d(spec: dict) -> tuple[int, int, list[str]]:
        """spec.checks 数值校验（与 web verify.ts 同语义/同容差）。

        返回 (passed, total, 失败摘要)。畸形 check 项跳过不计。
        """
        import math as _math

        pts: dict[str, list[float]] = {}
        for p in spec.get("points") or []:
            if isinstance(p, dict) and isinstance(p.get("at"), list) and len(p["at"]) == 3:
                pid = str(p.get("id") or p.get("name") or "")
                if pid:
                    pts[pid] = [float(x) for x in p["at"]]

        def vec(a: str, b: str) -> list[float]:
            return [pts[b][i] - pts[a][i] for i in range(3)]

        def norm3(v: list[float]) -> float:
            return _math.sqrt(sum(x * x for x in v)) or 1e-9

        def rel_tol(expected: float, tol: Any) -> float:
            return float(tol) if isinstance(tol, (int, float)) else max(0.05, abs(expected) * 0.02)

        passed = total = 0
        fails: list[str] = []
        for c in spec.get("checks") or []:
            if not isinstance(c, dict):
                continue
            kind = c.get("kind")
            ok = False
            detail = ""
            try:
                if kind == "length":
                    a, b = c["edge"]
                    actual = norm3(vec(a, b))
                    ok = abs(actual - float(c["equals"])) <= rel_tol(float(c["equals"]), c.get("tol"))
                    detail = f"|{a}{b}|={actual:.3f} 期望 {c['equals']}"
                elif kind == "ratio":
                    p1, p2, q1, q2 = c["path"][0], c["path"][1], c["of"][0], c["of"][1]
                    num, den = norm3(vec(p1, p2)), norm3(vec(q1, q2))
                    actual = num / den
                    ok = den > 0 and abs(actual - float(c["ratio"])) <= rel_tol(float(c["ratio"]), c.get("tol"))
                    detail = f"|{p1}{p2}|/|{q1}{q2}|={actual:.3f} 期望 {c['ratio']}"
                elif kind == "angle":
                    v, a, b = c["vertex"], c["from"], c["to"]
                    va, vb = vec(v, a), vec(v, b)
                    cosv = sum(x * y for x, y in zip(va, vb)) / (norm3(va) * norm3(vb))
                    actual = _math.degrees(_math.acos(max(-1.0, min(1.0, cosv))))
                    tol = c.get("tol") if isinstance(c.get("tol"), (int, float)) else 2.5
                    ok = abs(actual - float(c["deg"])) <= tol
                    detail = f"∠{a}{v}{b}={actual:.1f}° 期望 {c['deg']}°"
                elif kind == "dot":
                    a1, a2, b1, b2 = c["a"][0], c["a"][1], c["b"][0], c["b"][1]
                    va, vb = vec(a1, a2), vec(b1, b2)
                    actual = sum(x * y for x, y in zip(va, vb))
                    ok = abs(actual - float(c["equals"])) <= rel_tol(max(1.0, abs(float(c["equals"]))), c.get("tol"))
                    detail = f"{a1}{a2}·{b1}{b2}={actual:.3f} 期望 {c['equals']}"
                elif kind == "perpendicular":
                    a1, a2, b1, b2 = c["a"][0], c["a"][1], c["b"][0], c["b"][1]
                    va, vb = vec(a1, a2), vec(b1, b2)
                    cosv = sum(x * y for x, y in zip(va, vb)) / (norm3(va) * norm3(vb))
                    ok = abs(cosv) <= 0.05
                    detail = f"{a1}{a2}⊥{b1}{b2}: cos={cosv:.3f}"
                elif kind == "parallel":
                    a1, a2, b1, b2 = c["a"][0], c["a"][1], c["b"][0], c["b"][1]
                    va, vb = vec(a1, a2), vec(b1, b2)
                    cosv = sum(x * y for x, y in zip(va, vb)) / (norm3(va) * norm3(vb))
                    ok = abs(cosv) >= 0.995
                    detail = f"{a1}{a2}∥{b1}{b2}: cos={cosv:.3f}"
                elif kind == "collinear":
                    a, b, c3 = c["points"]
                    u, v = vec(a, b), vec(a, c3)
                    cosv = sum(x * y for x, y in zip(u, v)) / (norm3(u) * norm3(v))
                    ok = abs(cosv) >= 0.995
                    detail = f"{a}{b}{c3} 共线: cos={cosv:.3f}"
                elif kind == "onCircle":
                    d1 = norm3(vec(c["point"], c["center"]))
                    d2 = norm3(vec(c["through"], c["center"]))
                    ok = abs(d1 - d2) <= rel_tol(d2, c.get("tol"))
                    detail = f"|{c['point']}{c['center']}|={d1:.3f} =|{c['through']}{c['center']}|={d2:.3f}"
                else:
                    continue
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                ok = False
                detail = "check 数据不完整"
            total += 1
            if ok:
                passed += 1
            else:
                fails.append(detail)
        return passed, total, fails

    @staticmethod
    def _verify_geometry(spec: dict) -> tuple[int, int, list[str]]:
        """平面几何 spec.checks 数值校验（2D，与 scene3d 校验同语义/同容差）。

        平面几何坐标错误对孩子算题影响更直接（直角要真 90°、中点要真中点），
        所以与 scene3d 一样走"校验驱动"，不合格的图不塞。
        """
        import math as _math

        pts: dict[str, list[float]] = {}
        for p in spec.get("points") or []:
            if isinstance(p, dict) and isinstance(p.get("at"), list) and len(p["at"]) >= 2:
                pid = str(p.get("id") or p.get("name") or "")
                if pid:
                    pts[pid] = [float(p["at"][0]), float(p["at"][1])]

        def vec(a: str, b: str) -> list[float]:
            return [pts[b][0] - pts[a][0], pts[b][1] - pts[a][1]]

        def norm2(v: list[float]) -> float:
            return _math.sqrt(v[0] * v[0] + v[1] * v[1]) or 1e-9

        def rel_tol(expected: float, tol: Any) -> float:
            return float(tol) if isinstance(tol, (int, float)) else max(0.05, abs(expected) * 0.02)

        passed = total = 0
        fails: list[str] = []
        for c in spec.get("checks") or []:
            if not isinstance(c, dict):
                continue
            kind = c.get("kind")
            ok = False
            detail = ""
            try:
                if kind == "length":
                    a, b = c["edge"]
                    actual = norm2(vec(a, b))
                    ok = abs(actual - float(c["equals"])) <= rel_tol(float(c["equals"]), c.get("tol"))
                    detail = f"|{a}{b}|={actual:.3f} 期望 {c['equals']}"
                elif kind == "ratio":
                    p1, p2, q1, q2 = c["path"][0], c["path"][1], c["of"][0], c["of"][1]
                    num, den = norm2(vec(p1, p2)), norm2(vec(q1, q2))
                    actual = num / den
                    ok = den > 0 and abs(actual - float(c["ratio"])) <= rel_tol(float(c["ratio"]), c.get("tol"))
                    detail = f"|{p1}{p2}|/|{q1}{q2}|={actual:.3f} 期望 {c['ratio']}"
                elif kind == "angle":
                    v, a, b = c["vertex"], c["from"], c["to"]
                    va, vb = vec(v, a), vec(v, b)
                    cosv = (va[0] * vb[0] + va[1] * vb[1]) / (norm2(va) * norm2(vb))
                    actual = _math.degrees(_math.acos(max(-1.0, min(1.0, cosv))))
                    tol = c.get("tol") if isinstance(c.get("tol"), (int, float)) else 2.5
                    ok = abs(actual - float(c["deg"])) <= tol
                    detail = f"∠{a}{v}{b}={actual:.1f}° 期望 {c['deg']}°"
                elif kind == "perpendicular":
                    a1, a2, b1, b2 = c["a"][0], c["a"][1], c["b"][0], c["b"][1]
                    va, vb = vec(a1, a2), vec(b1, b2)
                    cosv = (va[0] * vb[0] + va[1] * vb[1]) / (norm2(va) * norm2(vb))
                    ok = abs(cosv) <= 0.05
                    detail = f"{a1}{a2}⊥{b1}{b2}: cos={cosv:.3f}"
                elif kind == "parallel":
                    a1, a2, b1, b2 = c["a"][0], c["a"][1], c["b"][0], c["b"][1]
                    va, vb = vec(a1, a2), vec(b1, b2)
                    cosv = (va[0] * vb[0] + va[1] * vb[1]) / (norm2(va) * norm2(vb))
                    ok = abs(cosv) >= 0.995
                    detail = f"{a1}{a2}∥{b1}{b2}: cos={cosv:.3f}"
                elif kind == "collinear":
                    a, b, c3 = c["points"]
                    u, v = vec(a, b), vec(a, c3)
                    cosv = (u[0] * v[0] + u[1] * v[1]) / (norm2(u) * norm2(v))
                    ok = abs(cosv) >= 0.995
                    detail = f"{a}{b}{c3} 共线: cos={cosv:.3f}"
                elif kind == "onCircle":
                    d1 = norm2(vec(c["point"], c["center"]))
                    d2 = norm2(vec(c["through"], c["center"]))
                    ok = abs(d1 - d2) <= rel_tol(d2, c.get("tol"))
                    detail = f"|{c['point']}{c['center']}|={d1:.3f} =|{c['through']}{c['center']}|={d2:.3f}"
                else:
                    continue
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                ok = False
                detail = "check 数据不完整"
            total += 1
            if ok:
                passed += 1
            else:
                fails.append(detail)
        return passed, total, fails

    async def _supplement_scene3d(self, problems: list[dict[str, Any]]) -> None:
        """立体几何题定向补生成 scene3d spec（读题未出图时的兜底）。

        并行执行（asyncio.gather）；单个失败静默跳过——补不出的题保持无图，
        绝不硬塞不合格的图。题干命中立体几何关键词才触发。
        """

        async def one(p: dict[str, Any]) -> None:
            if p.get("diagram"):
                return
            text = str(p.get("question_text") or "")
            # 三视图题没有可校验的投影对齐依据，不补手写 3D（见 _THREE_VIEWS_RE）。
            if _THREE_VIEWS_RE.search(text):
                return
            # 路由信号优先级：读题模型声明 > 题面关键词正则（兜底——模型漏声明时）
            if p.get("visualization") != "scene3d" and not _SOLID_GEOMETRY_RE.search(text):
                return
            base_prompt = _SCENE3D_PROMPT.format(question_text=text[:600])
            best: tuple[float, dict | None, list[str]] = (0.0, None, [])
            # 生成→校验→带反馈重生成一次→保留最优（几何校验驱动，收敛 LLM 波动）
            for attempt in range(2):
                prompt = base_prompt
                if attempt == 1 and best[2]:
                                        prompt += (
                        "\n\n## 修正\n你上一次输出的以下几何约束未满足，请调整点的坐标"
                        "使全部 checks 成立（保持题目给定的大小/比例/角度关系），"
                        "重新输出完整 JSON：\n- " + "\n- ".join(best[2][:6])
                    )
                chunks: list[str] = []
                async for chunk in self.stream_llm(
                    reasoning_effort=self.read_effort,
                    user_prompt=prompt,
                    system_prompt="",
                    temperature=0.2,
                    model=self.vision_model or self.get_model(),
                    max_tokens=min(6000, self.vision_max_tokens) if self.vision_max_tokens else 6000,
                ):
                    chunks.append(chunk)
                raw = "".join(chunks)
                try:
                    spec = extract_json(raw)
                except (json.JSONDecodeError, ValueError):
                    self.logger.warning("scene3d supplement - parse failed: %s", raw[:200])
                    continue
                if not isinstance(spec, dict) or spec.get("kind") != "scene3d":
                    return
                # WP9-13：模板参数 → 确定性坐标（展开后 checks 由构造器给出，
                # 必然全过；这里仍走同一校验，作为"构造器有 bug"的最后防线）。
                if spec.get("template") is not None:
                    spec = _expand_scene3d_template(spec) or spec
                if len(spec.get("points", [])) < 3 or len(spec.get("edges", [])) < 3:
                    continue
                passed, total, fails = self._verify_scene3d(spec)
                ratio = passed / total if total else 0.0
                self.logger.warning(
                    "scene3d supplement - verify %s: %d/%d (attempt %d)", p.get("id"), passed, total, attempt + 1)
                if ratio > best[0] or best[1] is None:
                    best = (ratio, spec, fails)
                if total > 0 and ratio >= 0.99:
                    break  # 全部约束成立，不再重试
            if best[1] is not None:
                p["diagram"] = best[1]
                total_checks = len(best[1].get("checks") or [])
                passed_checks = round(best[0] * total_checks)
                self.logger.warning(
                    "scene3d supplemented for %s (%d points, checks %d/%d)",
                    p.get("id"), len(best[1].get("points", [])), passed_checks, total_checks)

        targets = [
            p
            for p in problems
            if not p.get("diagram")
            and not _THREE_VIEWS_RE.search(str(p.get("question_text") or ""))
            and (
                p.get("visualization") == "scene3d"
                or _SOLID_GEOMETRY_RE.search(str(p.get("question_text") or ""))
            )
        ]
        if not targets:
            return
        await asyncio.gather(*(one(p) for p in targets), return_exceptions=True)

    async def _supplement_force(self, problems: list[dict[str, Any]]) -> None:
        """物理受力题定向补生成 force spec（读题未出图时的兜底）。

        与 scene3d 补生成同构：并行、单题失败静默跳过、不合格就不塞。
        "不合格"在这里指：kind 不对、没有力、**没有 checks**——
        没有 checks 的受力图无法验证，等于一张"看起来像"的示意图，
        比没有图更危险（孩子会照着它列平衡方程）。
        """

        async def one(p: dict[str, Any]) -> None:
            if p.get("diagram"):
                return
            text = str(p.get("question_text") or "")
            if p.get("visualization") != "force" and not _FORCE_RE.search(text):
                return
            prompt = _FORCE_PROMPT.format(question_text=text[:600])
            chunks: list[str] = []
            async for chunk in self.stream_llm(
                reasoning_effort=self.read_effort,
                user_prompt=prompt,
                system_prompt="",
                temperature=0.2,
                model=self.vision_model or self.get_model(),
                max_tokens=min(4000, self.vision_max_tokens) if self.vision_max_tokens else 4000,
            ):
                chunks.append(chunk)
            raw = "".join(chunks)
            try:
                spec = extract_json(raw)
            except (json.JSONDecodeError, ValueError):
                self.logger.warning("force supplement - parse failed: %s", raw[:200])
                return
            if not isinstance(spec, dict) or spec.get("kind") != "force":
                return
            forces = spec.get("forces")
            if not isinstance(forces, list) or not forces:
                return
            if not isinstance(spec.get("checks"), list) or not spec["checks"]:
                self.logger.info("force supplement - 无 checks，丢弃（无法验证的受力图不画）")
                return
            p["diagram"] = spec
            self.logger.info(
                "force supplemented for %s (%d forces)", p.get("id"), len(forces)
            )

        targets = [
            p
            for p in problems
            if not p.get("diagram")
            and (
                p.get("visualization") == "force"
                or _FORCE_RE.search(str(p.get("question_text") or ""))
            )
        ]
        if not targets:
            return
        await asyncio.gather(*(one(p) for p in targets), return_exceptions=True)

    async def _supplement_geometry(self, problems: list[dict[str, Any]]) -> None:
        """平面几何题定向补生成 geometry spec（读题未出图时的兜底）。

        与 scene3d/force 补生成同构：并行、单题失败静默跳过、不合格就不塞。
        平面几何走"校验驱动重生成一次"（与 scene3d 一致）——直角/中点/比例
        必须数值成立，错位的图比没有图更误导。
        """

        async def one(p: dict[str, Any]) -> None:
            if p.get("diagram"):
                return
            text = str(p.get("question_text") or "")
            if p.get("visualization") != "geometry" and not _GEOMETRY_RE.search(text):
                return
            base_prompt = _GEOMETRY_PROMPT.format(question_text=text[:600])
            best: tuple[float, dict | None, list[str]] = (0.0, None, [])
            for attempt in range(2):
                prompt = base_prompt
                if attempt == 1 and best[2]:
                    prompt += (
                        "\n\n## 修正\n你上一次输出的以下几何约束未满足，请调整点的坐标"
                        "使全部 checks 成立（保持题目给定的大小/比例/角度关系），"
                        "重新输出完整 JSON：\n- " + "\n- ".join(best[2][:6])
                    )
                chunks: list[str] = []
                async for chunk in self.stream_llm(
                    reasoning_effort=self.read_effort,
                    user_prompt=prompt,
                    system_prompt="",
                    temperature=0.2,
                    model=self.vision_model or self.get_model(),
                    max_tokens=min(4000, self.vision_max_tokens) if self.vision_max_tokens else 4000,
                ):
                    chunks.append(chunk)
                raw = "".join(chunks)
                try:
                    spec = extract_json(raw)
                except (json.JSONDecodeError, ValueError):
                    self.logger.warning("geometry supplement - parse failed: %s", raw[:200])
                    continue
                if not isinstance(spec, dict) or spec.get("kind") != "geometry":
                    return
                if len(spec.get("points", [])) < 2:
                    continue
                checks = spec.get("checks")
                if not isinstance(checks, list) or len(checks) < 2:
                    self.logger.info("geometry supplement - checks 不足，丢弃（无法验证的几何图不画）")
                    return
                passed, total, fails = self._verify_geometry(spec)
                ratio = passed / total if total else 0.0
                self.logger.warning(
                    "geometry supplement - verify %s: %d/%d (attempt %d)",
                    p.get("id"), passed, total, attempt + 1)
                if ratio > best[0] or best[1] is None:
                    best = (ratio, spec, fails)
                if total > 0 and ratio >= 0.99:
                    break
            if best[1] is not None:
                p["diagram"] = best[1]
                self.logger.info(
                    "geometry supplemented for %s (%d points, checks %d/%d)",
                    p.get("id"), len(best[1].get("points", [])),
                    round(best[0] * len(best[1].get("checks") or [])), len(best[1].get("checks") or []))

        targets = [
            p
            for p in problems
            if not p.get("diagram")
            and (
                p.get("visualization") == "geometry"
                or _GEOMETRY_RE.search(str(p.get("question_text") or ""))
            )
        ]
        if not targets:
            return
        await asyncio.gather(*(one(p) for p in targets), return_exceptions=True)

    async def _analyze(
        self,
        hint_text: str,
        image_base64: str,
        *,
        repair: bool = False,
        grade_band: str = "",
        subject: str = "",
        focus_box: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        # no-think 约束对**首轮**同样生效（真机 2026-11-02：推理模型 <think>
        # 写到一半被 max_tokens 截断，正文 JSON 根本没生成——只约束修复轮没用）。
        prompt = (
            self._prompt
            .replace("{{ hint_text }}", hint_text or "（无）")
            .replace("{{ grade_band }}", _BAND_LABEL.get(grade_band, "未提供（按图上难度自行判断）"))
            .replace("{{ subject_hint }}", _SUBJECT_LABEL.get(subject, "未提供（请你判断）"))
            + ("" if focus_box is None else _focus_box_prompt(focus_box))
            + "\n\n**输出要求：直接输出一个 JSON 对象，不要输出 <think> 思考过程，"
              "不要输出任何 JSON 以外的文字。**"
            "\n**最高优先级：除非这道题的图是 plot / bar / table / mermaid 之一，problems[].diagram 一律写 null。scene3d / geometry / force 这一轮由系统按 visualization 声明补生成——你写了也会被系统丢弃，只会让孩子多等十几秒。**"
        )
        if repair:
            prompt += (
                "\n\n## 修复\n上一次输出为空、截断或没有可用题目。请重新仔细查看图片"
                "（含手写内容），确保输出合法 JSON，且 `problems` 至少包含一题；"
                "分栏试卷按先左后右、每栏从上到下逐题读取，核对首尾题号，保留材料、条件、公式及选项。"
                "不要输出解题过程，steps 为空数组，diagram 为 null。优先保证题干完整及 JSON 闭合。"
                "若图片确实不含题目，返回 {\"problems\": []}。"
                "\n**直接输出 JSON，不要输出 <think> 思考过程，不要输出任何 JSON 以外的文字。**"
            )
        # 32000：推理模型 think + 整页卷 JSON 输出，16000 实测仍有截断
        # （2026-11-03 高二 8 题卷三轮全败，think 未闭合即断）
        response = await self._call_vision_llm(
            prompt, image_base64, max_tokens=self.vision_max_tokens or 32000
        )
        # process() owns the single repair pass. Never log student text.
        if not isinstance(response, str) or not response.strip():
            self.logger.warning("homework read - empty response")
            return {}
        try:
            data = extract_json(response)
        except ValueError:
            self.logger.warning("homework read - invalid JSON (%d chars)", len(response))
            return {}
        # Generic JSON recovery may salvage a single nested problem from
        # a truncated page. Do not treat that as a successful page read.
        if not isinstance(data, dict) or not isinstance(data.get("problems"), list):
            return {}
        return data

    async def _call_vision_llm(
        self,
        prompt: str,
        image_base64: str,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_base64}},
                ],
            }
        ]
        chunks: list[str] = []
        try:
            async for chunk in self.stream_llm(
                reasoning_effort=self.read_effort,
                user_prompt="",
                system_prompt="",
                messages=messages,
                temperature=temperature,
                model=self.vision_model or self.get_model(),
                max_tokens=max_tokens,
            ):
                chunks.append(chunk)
        except Exception as exc:  # noqa: BLE001
            # 并非所有视觉模型都接受 thinking.type=disabled（2026-11-27：
            # GLM-5.3-Flash 直接 400）。显式关思考失败时退回模型默认，重试一次。
            message = str(exc)
            if not (self.read_effort and "thinking.type" in message and "not supported" in message):
                raise
            self.logger.warning("vision model rejects thinking off; retrying with default: %s", message[:160])
            self.read_effort = None
            chunks = []
            async for chunk in self.stream_llm(
                reasoning_effort=None,
                user_prompt="",
                system_prompt="",
                messages=messages,
                temperature=temperature,
                model=self.vision_model or self.get_model(),
                max_tokens=max_tokens,
            ):
                chunks.append(chunk)
        return "".join(chunks)


def _safe_truncate_step(step: str, limit: int = 120) -> str:
    """步骤截断不得切碎 $...$ 数学段（真机 2026-11-07）。

    硬截 120 字符曾把「得 $\\vec{OP}-\\vec{OC}=\\frac{1}{6}…$」截在 \\frac{ 中间，
    $ 失偶后前端整段裸奔 LaTeX 源码。截点落在未闭合 $ 区间内时，
    回退到该 $ 的开头截断：丢掉残缺公式，保留前面完整内容——
    悬空的连接词比源码裸奔体面。
    """
    if len(step) <= limit:
        return step
    cut = step[:limit]
    if cut.count("$") % 2 == 1:  # 未闭合：最后一个 $ 开了区间没关上
        cut = cut[: cut.rfind("$")]
    return cut.rstrip().rstrip("，、；,;")


def _step_text(maybe_step: Any) -> str:
    """题目级 steps 的净化：只允许纯文本「方法名｜推导」。

    真机 2026-11-10 第 6 题：模型把镜头步骤（diagram.steps 的
    ``{claim, view, focus}``）错塞进题目级 steps，步骤卡整屏渲染成 JSON。
    这里做三件事：①dict 形态直接取 claim；②字符串化的 dict 尝试解析出
    claim；③提取不出的一律丢弃——步骤卡绝不允许出现花括号。
    镜头步骤的本来归宿是 diagram.steps（prompt 已改为显式区分两处）。
    """
    if isinstance(maybe_step, dict):
        return str(maybe_step.get("claim") or "").strip()
    s = str(maybe_step or "").strip()
    if not (s.startswith("{") and s.rstrip().endswith("}")):
        return s
    claim = ""
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            claim = str(obj.get("claim") or "").strip()
    except (json.JSONDecodeError, ValueError):
        match = re.search(r"['\"]?claim['\"]?\s*[:：]\s*['\"]([^'\"]{2,120})['\"]", s)
        if match:
            claim = match.group(1).strip()
    return claim


def _share_reading_passage(problems):
    """Only copy explicitly ranged text across consecutive questions on this page."""
    header = re.compile(
        r"Read the passage and answer questions?\s+([1-9]\d?)\s*(and|to|[-–])\s*([1-9]\d?)\.\s*\n",
        re.I,
    )
    for i, source in enumerate(problems):
        text = source["question_text"]
        match = header.match(text)
        if not match:
            continue
        first, last = int(match[1]), int(match[3])
        if not 1 <= last-first <= 9 or (match[2].lower() == "and" and last != first+1):
            continue
        body = text[match.end():]
        marker = re.search(r"(?m)^(\d{1,2})[.、)]\s+", body)
        if not marker or int(marker[1]) != first or marker.start() < 15:
            continue
        passage = body[:marker.start()].strip()
        if re.search(r"(?m)^[A-D][.、)]\s", passage):
            continue
        for offset in range(1, min(last-first+1, len(problems)-i)):
            target = problems[i+offset]
            question = target["question_text"]
            if (target.get("section") != source.get("section")
                    or not re.match(rf"^{first+offset}[.、)]\s+", question)
                    or passage in question or "【材料】" in question):
                break
            target["question_text"] = f"【材料】{passage}【/材料】\n{question}"


def _grid_answers(analysis: dict) -> list:
    """Bind explicit answer-sheet cells by printed number, never by list offset."""
    import re
    from collections import Counter

    rows = analysis.get("problems") or []
    grid = analysis.get("answer_grid")
    if not isinstance(grid, dict) or not grid or not isinstance(rows, list):
        return rows
    numbers = []
    for row in rows:
        match = re.match(r"^\s*([1-9]\d?)[．.、]", str(row.get("question_text") or "")) if isinstance(row, dict) else None
        numbers.append(match[1] if match else "")
    counts = Counter(numbers)
    result = []
    for row, n in zip(rows, numbers):
        if n and counts[n] == 1 and n in grid and row.get("answer_source") != "printed":
            value = str(grid[n] or "").strip().upper()
            options = _coerce_options(row.get("options"))
            old = str(row.get("answer_text") or "").strip().upper()
            if (value in options and re.fullmatch("[A-H]", value)
                    and re.fullmatch("[A-H]?", old) and not row.get("has_correction")):
                if old and old != value:
                    # Disagreement must not produce a wrong-answer record.
                    row = {**row, "answer_text": "", "answer_source": "unknown",
                           "answer_note": "答题栏与逐题识别不一致，请核对原卷",
                           "work_review": None, "teacher_verdict": "unknown", "teacher_comment": ""}
                else:
                    row = {**row, "answer_text": value, "answer_source": "handwritten"}
        result.append(row)
    return result


def _coerce_problems(raw: Any) -> list[dict[str, Any]]:
    """把模型输出的 problems 规范成受控结构（缺字段补默认、bbox 统一成 xywh）。"""
    if not isinstance(raw, list):
        return []
    problems: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for p in raw:
        if not isinstance(p, dict):
            continue
        # A printed answer key is neither learner work nor a teacher's mark.
        # Missing source preserves old model responses and genuine handwriting.
        if str(p.get("answer_source") or "").strip().lower() == "printed":
            p = {**p, "answer_text": "", "answer_bbox": None, "answer_region": None,
                 "teacher_verdict": "unknown", "teacher_comment": "", "work_review": None,
                 "has_correction": False, "answer_note": "", "crossed_out_text": ""}
        text = strip_printed_answer(str(p.get("question_text") or ""))
        if not text or looks_like_paper_title(text):
            continue
        # OCR 常把 A–D 选项并进题干；不管选项字段有没有值都再拆一次，
        # 用更完整的一侧覆盖（错位的 option_text 比题干里的原选项更常见）。
        inline_options: dict[str, str] = {}
        stripped_text, parsed_options = split_inline_options(text)
        if parsed_options:
            text = stripped_text or text
            inline_options = parsed_options
        if not text:
            continue
        problem_id = _coerce_id(p.get("id"), len(problems))
        if problem_id in seen_ids:  # 同页 id 必须唯一，否则前端 key 撞车
            problem_id = f"{problem_id}_{len(problems)}"
        seen_ids.add(problem_id)
        try:
            confidence = float(p.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        raw_steps = p.get("steps")
        steps = []
        for raw_step in (raw_steps if isinstance(raw_steps, list) else []):
            cleaned = _step_text(raw_step)
            if cleaned:
                steps.append(_safe_truncate_step(cleaned))  # 方法名｜推导 两段式（2026-11-06 P3）
        steps = steps[:6]
        # 可视化路由声明（模型声明优先于关键词正则，2026-11-03）
        visualization = str(p.get("visualization") or "").strip()
        if visualization not in ("scene3d", "force", "geometry", "none"):
            visualization = "none"
        # ML-01 kp_id 标注链路：模型出 kp_labels 短语 → 结构卡锚定成 kp_tags
        # （kp_id=结构卡 id；未锚定 → structure_id=None，label 诚实保留）
        raw_labels = p.get("kp_labels")
        kp_labels = [
            str(x).strip()[:24]
            for x in (raw_labels if isinstance(raw_labels, list) else [])
            if str(x).strip()
        ][:3]
        kp_tags: list[dict[str, Any]] = []
        seen_kp: set[str] = set()
        for label in kp_labels:
            hit = match_structure(label)
            sid = hit.structure_id if hit else None
            key = sid or f"label:{label}"
            if key in seen_kp:
                continue
            seen_kp.add(key)
            kp_tags.append({
                "kp_id": sid or key,
                "structure_id": sid,
                "label": label,
            })
        if not kp_tags:
            main_hit = match_structure(text)
            if main_hit:
                kp_tags.append({
                    "kp_id": main_hit.structure_id,
                    "structure_id": main_hit.structure_id,
                    # 兜底 label 用命中的结构卡标题（题干截 12 字会截出半句话，
                    # 2026-12-09 放宽 kp_labels 到 24 字后更不该拿题干当标签）
                    "label": str(main_hit.title) or text[:24],
                })
        entry = {
            "id": problem_id,
            "question_text": text,
            "work_review": _work_review(p.get("work_review"), str(p.get("answer_text") or "")),
            "teaching_cues": _teaching_cues(p.get("teaching_cues"), text),
            "visualization": visualization,
            # 无数学式的题 latex 为空是合法值（下游按"有无式子"分叉渲染）
            "question_latex": str(p.get("question_latex") or ""),
            "answer_text": str(p.get("answer_text") or ""),
            # 涂改/划掉处理（2026-12-21）：answer_text 仅保留最终有效内容；
            # 这些字段帮助批改/家长理解原有涂改，不把旧内容当答案。
            "has_correction": bool(p.get("has_correction")),
            "answer_note": str(p.get("answer_note") or "").strip()[:80],
            "crossed_out_text": str(p.get("crossed_out_text") or "").strip()[:120],
            # 选择题结构化选项（批改判分/练习客观判分/组卷都要用）
            "options": {
                **_coerce_options(p.get("options")),
                **{
                    k: v
                    for k, v in inline_options.items()
                    if len(v) >= len(str(_coerce_options(p.get("options")).get(k) or ""))
                },
            },
            # 老师批改痕迹的语义提取（勾=correct / 叉=incorrect / 没判=unknown）
            "teacher_verdict": str(p.get("teacher_verdict") or "unknown").strip().lower()
            if str(p.get("teacher_verdict") or "").strip().lower() in ("correct", "incorrect")
            else "unknown",
            "teacher_comment": str(p.get("teacher_comment") or "").strip()[:120],
            "bbox": _to_xywh(p.get("bbox")),
            "answer_bbox": _to_xywh(p.get("answer_bbox")),
            "confidence": max(0.0, min(1.0, confidence)),
            "steps": steps,
            "kp_labels": kp_labels,
            "kp_tags": kp_tags,
        }
        if p.get("needs_next_page") is True:
            entry.update(needs_next_page=True, teacher_verdict="unknown",
                         answer_note="题目不完整，请补拍下一页或缺失的选项、图示")
        # 选择题选项上限 A–D：OCR 偶尔把题干里的字母（AF、H 等）误收成
        # 第五/第六个选项。中国卷选择题绝大多数只有 A–D；多出来的丢弃。
        if str(p.get("qus_type") or "").lower() == "choice" and len(entry["options"]) > 4:
            entry["options"] = {
                k: entry["options"][k] for k in "ABCD" if k in entry["options"]
            }
        # 题目级图形 spec（立体几何的 scene3d 挂对应题）：同一白名单闸
        diagram = _coerce_diagram(p.get("diagram"))
        if (
            diagram is not None
            and diagram.get("kind") == "scene3d"
            and _THREE_VIEWS_RE.search(text)
        ):
            # 三视图题的 3D 重建没有可校验的投影对齐依据：图里多一格/少一格
            # 孩子会直接算错。保留原卷裁片，不塞手写 3D。
            logger.info("drop unverified scene3d for three-view problem: %s", text[:40])
            diagram = None
            entry["visualization"] = "none"
        if diagram is not None:
            entry["diagram"] = diagram
        # 大题与分值（2026-12-04）：打印端「按题型重排」要按大题分组、按分值
        # 留答题区。视觉模型能直接看到「一、选择题（每题 3 分）」这类标题，
        # 让它顺带抄两个字段，比只靠行级切题多一条来源；行级通道的结果更准，
        # 后面 merge 时优先用行级的（见 line_split.merge_skeleton_with_blocks）。
        section = str(p.get("section") or "").strip()[:40]
        if section:
            entry["section"] = section
            if p.get("section_no"):
                entry["section_no"] = str(p.get("section_no")).strip()[:8]
            kind = str(p.get("section_kind") or "").strip().lower()
            if kind in ("choice", "blank", "solve", "judge", "reading", "listening", "essay", "other"):
                entry["section_kind"] = kind
        points = _coerce_points(p.get("points"))
        if points is not None:
            entry["points"] = points
        problems.append(entry)
    problems = repair_problem_bboxes(problems)
    _share_reading_passage(problems)
    return problems


def _coerce_points(raw: Any) -> float | None:
    """分值归一：0–150 之间保留一位小数，其余（空/负/离谱）当没给。"""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(str(raw).strip().replace("分", ""))
    except (TypeError, ValueError):
        return None
    if not (0 < value <= 150):
        return None
    return round(value, 1)


def _keep_problems_in_box(
    problems: list[dict[str, Any]],
    box: dict[str, float],
    logger_: Any,
) -> list[dict[str, Any]]:
    """按焦点框过滤题目 —— **fail-open**，宁可多留一道，不可整页清空。

    判定用"相交面积占题框的比例 ≥ 1/3"，不用"中心点在框内"：框选常只圈住题干
    的中间几行，题框（含题号、含框外的已知条件）中心完全可能落在框外，
    按中心判会把用户明明框中的那道题丢掉。相交 1/3 是宽口径。

    两种情形直接原样返回：
      · 题框缺失（模型没给 bbox）—— 无从判，不猜；
      · 过滤后为空 —— 说明模型给的题与框根本对不上，此时清空是最坏结果，
        保留全部并记日志，让上层仍能讲解。
    """
    if len(problems) <= 1:
        return problems
    bx, by = box["x"], box["y"]
    bw, bh = box["w"], box["h"]

    def hit(p: dict[str, Any]) -> bool | None:
        bbox = p.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            return None
        px, py, pw, ph = (float(v) for v in bbox)
        ox = max(0.0, min(bx + bw, px + pw) - max(bx, px))
        oy = max(0.0, min(by + bh, py + ph) - max(by, py))
        area = pw * ph
        if area <= 0:
            return None
        return (ox * oy) / area >= (1.0 / 3.0)

    verdicts = [hit(p) for p in problems]
    if any(v is None for v in verdicts):
        return problems
    kept = [p for p, v in zip(problems, verdicts) if v]
    if not kept:
        logger_.info(
            "homework read - focus_box 与所有题框都不相交，保留全部 %d 题", len(problems)
        )
        return problems
    if len(kept) != len(problems):
        logger_.info(
            "homework read - focus_box 过滤 %d → %d 题", len(problems), len(kept)
        )
    return kept
