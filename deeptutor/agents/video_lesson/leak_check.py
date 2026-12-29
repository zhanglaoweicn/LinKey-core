"""Answer-leak audit — the machine check behind the「先算一遍」pause.

The lesson invites the learner to compute the answer themselves (a beat with
``think`` pauses the video), and *then* reveals the worked solution in the
scenes after the pause. OpenMAIC enforces the same discipline — its POE skill
spells out auditing page titles, other questions, options, narration and cover
thumbnails for leaks — but only as prose instructions to an agent. We can do
better: the solve pipeline already produced the final answer, so the boundary
is checkable in code. A model that puts「所以答案是 A」into scene 2 while only
*pronouncing* "you try it first" in scene 5 is a bug a human reviewer would
catch in ten seconds; this module catches it every time.

Semantics:

* the boundary is the **first scene carrying a ``think`` beat** — everything
  on screen or spoken up to and including that scene must be clean;
* with no ``think`` beat anywhere there is no established pause, so there is
  no boundary to defend and the audit passes (the prompt asks for a think
  beat on solution lessons; a lesson that never pauses is a prompt miss, not
  a leak);
* an entity that also occurs in the **question text** is given data, not a
  leaked answer — "答案 34" means nothing when the题面 itself says 34. This
  filter is what keeps the audit conservative: a false leak costs a repair
  round of generation budget, so ambiguity resolves toward "not a leak".

Failure-open like everything else in this pipeline: an unusable answer string
skips the audit instead of blocking the lesson.
"""

from __future__ import annotations

from .diagnostics import diag as _diag
from .spec_strings import find_think_scene as _think_scene_index, iter_strings

import re
from typing import Any


_LETTER_RE = re.compile(r"(?<![A-Za-z])([A-Ha-h])(?![A-Za-z])")
_VAR_EQ_RE = re.compile(r"([a-zA-Z])\s*[=:]\s*(-?\d+(?:\.\d+)?)")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]{2,}")


def _halfwidth(text: str) -> str:
    """NFKC-ish normalization for matching only: full-width digits/letters/punct."""
    table = str.maketrans({
        "（": "(", "）": ")", "：": ":", "＝": "=", "，": ",", "。": ".", "＋": "+",
        "－": "-", "−": "-", "×": "*", "÷": "/", "　": " ", "１": "1", "２": "2",
        "３": "3",
        "４": "4", "５": "5", "６": "6", "７": "7", "８": "8", "９": "9", "０": "0",
        "Ａ": "A", "Ｂ": "B", "Ｃ": "C", "Ｄ": "D",
    })
    return (text or "").translate(table).replace(" ", "").lower()


def extract_answer(board_text: str) -> str:
    """The final answer out of the board-solve markdown.

    The lean solve prompt's contract is「第一行先给结论，格式 ``**答案：…**``」;
    everything after that marker on the same line is the answer. Returns ""
    when the marker is missing (board failed, or the answer was left blank on
    purpose) — the caller skips the audit.
    """
    for line in str(board_text or "").splitlines():
        stripped = line.strip()
        if "答案" in stripped:
            match = re.search(r"答案[：:]\s*(.+?)\s*\*\*\s*$", stripped)
            if not match:
                match = re.search(r"答案[：:]\s*(.+)$", stripped)
            if match:
                answer = match.group(1).strip().strip("*").strip()
                if answer and answer not in {"____", "__", "_"}:
                    return answer
                return ""
    return ""


def answer_entities(answer: str) -> list[str]:
    """The distinctive fragments a leaked answer would show up as.

    Deliberately plural and deliberately conservative: a choice answer is its
    letter *and* its content ("A" + "拉瓦锡"), an algebra answer is the
    normalized "x=7" form *and* bare multi-digit numbers. Single digits are
    dropped unless they came from an "x=7" form — a bare "7" in pre-think
    text is far more likely a given number the question filter already
    should have covered, and when it does slip through, one false positive
    costs a whole generation round.
    """
    normalized = _halfwidth(answer)
    if not normalized:
        return []
    entities: list[str] = []
    for match in _VAR_EQ_RE.finditer(normalized):
        # 只收 "x=7" 整形，不单收 "7"：裸单数字在暂停前的文本里几乎必然撞上
        # 别的含义，而 "x=7" 已足够 distinctive。
        entities.append(f"{match.group(1)}={match.group(2)}")
    for match in _LETTER_RE.finditer(normalized):
        entities.append(match.group(1).upper())
    for match in _NUM_RE.finditer(normalized):
        if len(match.group(0)) >= 2:
            entities.append(match.group(0))
    for match in _CJK_RE.finditer(normalized):
        entities.append(match.group(0))
    # 短答案整串也算一个实体（"34人"、"9.8 m/s"），长答案整串匹配意义不大。
    if 1 < len(normalized) <= 12:
        entities.append(normalized)
    ordered: list[str] = []
    for entity in entities:
        if entity and entity not in ordered:
            ordered.append(entity)
    return ordered


def card_example_answer(card: dict[str, Any] | None) -> str:
    """First worked-example answer on a knowledge card.

    Knowledge micro-lessons skip the board-solve task, so this structured card
    field is their answer source for the leak audit.
    """
    if not isinstance(card, dict):
        return ""
    for example in card.get("example_problems") or []:
        if not isinstance(example, dict):
            continue
        answer = str(example.get("answer") or "").strip()
        if answer:
            return answer
    return ""


def card_example_question(card: dict[str, Any] | None) -> str:
    """The matching example question, kept apart from the long pregen prompt.

    Passing the whole prompt as ``question`` would make its reference answer
    look like given data and disable the audit.
    """
    if not isinstance(card, dict):
        return ""
    for example in card.get("example_problems") or []:
        if not isinstance(example, dict):
            continue
        if str(example.get("answer") or "").strip():
            return str(example.get("question") or "").strip()
    return ""


def _scene_texts(scene: dict[str, Any]) -> list[tuple[str, str]]:
    """(kind, text) pairs of everything scene ``scene`` displays or speaks."""
    out: list[tuple[str, str]] = []
    blocks = scene.get("blocks")
    for index, block in enumerate(blocks if isinstance(blocks, list) else []):
        if not isinstance(block, dict):
            continue
        for _path, text in iter_strings(block, max_len=200):
            out.append((f"blocks[{index}]", text))
    beats = scene.get("beats")
    for index, beat in enumerate(beats if isinstance(beats, list) else []):
        if isinstance(beat, dict) and isinstance(beat.get("say"), str):
            out.append((f"beats[{index}].say", beat["say"]))
    narration = scene.get("narration_text")
    if isinstance(narration, str) and narration:
        out.append(("narration", narration))
    return out




def check_answer_leak(
    spec: dict[str, Any], answer: str, question: str = ""
) -> list[dict[str, str]]:
    """Every appearance of the final answer before the think pause.

    Returns diagnostics in the same shape ``lesson_spec`` emits, so the caller
    can feed them straight into ``draft.spec_diagnostics`` and the repair
    round. Empty list = clean or unauditable (no think beat / no answer).
    """
    boundary = _think_scene_index(spec)
    if boundary is None:
        return []
    entities = answer_entities(answer)
    if not entities:
        return []
    question_norm = _halfwidth(question)
    live = []
    for entity in entities:
        if len(entity) == 1:
            # 单字符实体只有选项字母（A–H）。题面里"点A/A点"式的写法说明这个
            # 字母是几何图的顶点标签，不是选项——放过，否则每道带图选择题都会
            # 白烧一轮修复。其余情况保留：误报的代价是一轮修复，漏报的代价是
            # 答案提前曝光，后者更贵。
            if f"点{entity}" in question_norm or f"{entity}点" in question_norm:
                continue
            label = _halfwidth(entity)
            if f"点{label}" in question_norm or f"{label}点" in question_norm:
                continue
            live.append(entity)
        elif _halfwidth(entity) not in question_norm:
            live.append(entity)
    if not live:
        return []

    diagnostics: list[dict[str, str]] = []
    scenes = spec.get("scenes") or []
    for index, scene in enumerate(scenes):
        if index > boundary or not isinstance(scene, dict):
            continue
        for kind, text in _scene_texts(scene):
            normalized = _halfwidth(text)
            for entity in live:
                if _halfwidth(entity) in normalized:
                    diagnostics.append(
                        _diag(
                            "warn",
                            "answer-leak",
                            f"scenes[{index}].{kind}",
                            f"最终答案「{entity}」出现在『先算一遍』暂停之前的{kind}里"
                            f"(第 {index + 1} 幕)。把答案从这一幕移除或留空，"
                            "完整解答放在暂停之后的幕。",
                        )
                    )
                    break  # 同一处文本多个实体命中只报一次
    return diagnostics


def check_equation_leak(
    spec: dict[str, Any], answer: str
) -> list[dict[str, str]]:
    """Leak check for an equation-form answer derived from the pause scene.

    Unlike :func:`check_answer_leak`, this does not split ``x=2`` into a bare
    ``x`` entity (which would collide with every variable label). It matches
    the whole normalized assignment with token boundaries so ``x=2`` does not
    fire inside ``2x-x=2+3``.
    """
    boundary = _think_scene_index(spec)
    if boundary is None:
        return []
    normalized_answer = _halfwidth(answer)
    if "=" not in normalized_answer:
        return []
    pattern = re.compile(
        r"(?<![0-9a-z_])"
        + re.escape(normalized_answer)
        + r"(?![0-9a-z_+\-*/^=])"
    )
    diagnostics: list[dict[str, str]] = []
    for index, scene in enumerate(spec.get("scenes") or []):
        if index > boundary or not isinstance(scene, dict):
            continue
        for kind, text in _scene_texts(scene):
            if not pattern.search(_halfwidth(text)):
                continue
            diagnostics.append(
                _diag(
                    "warn",
                    "answer-leak",
                    f"scenes[{index}].{kind}",
                    f"最终答案「{answer}」出现在『先算一遍』暂停之前的{kind}里"
                    f"(第 {index + 1} 幕)。把答案从这一幕移除或留空，"
                    "完整解答放在暂停之后的幕。",
                )
            )
    return diagnostics
