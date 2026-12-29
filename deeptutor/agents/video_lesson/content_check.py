"""Deterministic content checks for scene-spec video lessons.

These run before TTS/build, alongside the answer-leak audit, so a mechanically
provable content mistake gets one cheap repair round instead of becoming a
finished lesson. Checks are deliberately conservative:

* formula blocks use the renderer's plain-math notation (``^``, ``_``, ``/``),
  not LaTeX; raw backslashes / ``$...$`` would display literally on screen;
* when a scene shows an equation and one solved value for the same variable,
  the value must actually satisfy the equation;
* anything that cannot be parsed unambiguously is skipped (failure-open), so a
  false positive never burns a generation round.
"""

from __future__ import annotations

from .diagnostics import diag as _diag
from .spec_strings import find_think_scene as _think_scene_index, iter_strings as _collect_strings

import math
import re
from typing import Any, Iterator

_LATEX_COMMAND_RE = re.compile(r"\\[A-Za-z]+|\\[,;!\\]")
_MATH_DELIM_RE = re.compile(r"\$[^$\n]+\$")
_FORMULA_CHARS_RE = re.compile(r"[0-9A-Za-z()\s+\-*/.=:]+")
_NUM_TOKEN = r"-?\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?"
_ASSIGNMENT_RE = re.compile(
    rf"(?<![0-9A-Za-z_])([A-Za-z])\s*=\s*({_NUM_TOKEN})"
)
_FUNCTION_TEXT_RE = re.compile(
    r"(?<![A-Za-z])(?:log|ln|sin|cos|tan|sqrt|lim)(?![A-Za-z])|√|∠|°",
    re.I,
)
_FULLWIDTH = str.maketrans({
    "＝": "=",
    "＋": "+",
    "－": "-",
    "−": "-",
    "×": "*",
    "÷": "/",
    "　": " ",
    "，": ",",
    "；": ";",
})


def _scene_texts(
    spec: dict[str, Any],
) -> Iterator[tuple[int, str, str, bool]]:
    """Yield ``(scene_index, path, text, is_formula_block)``."""
    narration = {
        str(line.get("id")): str(line.get("text") or "")
        for line in (spec.get("narration") or [])
        if isinstance(line, dict) and line.get("id")
    }
    scenes = spec.get("scenes")
    if not isinstance(scenes, list):
        return
    for scene_index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        voice = str(scene.get("voice") or "")
        narration_text = narration.get(voice, "")
        if narration_text:
            yield scene_index, f"scenes[{scene_index}].narration", narration_text, False
        blocks = scene.get("blocks")
        for block_index, block in enumerate(blocks if isinstance(blocks, list) else []):
            kind = str(block.get("type") or "").lower() if isinstance(block, dict) else ""
            block_path = f"scenes[{scene_index}].blocks[{block_index}]"
            for path, text in _collect_strings(block, block_path):
                yield scene_index, path, text, kind == "formula"
        beats = scene.get("beats")
        for beat_index, beat in enumerate(beats if isinstance(beats, list) else []):
            if isinstance(beat, dict) and isinstance(beat.get("say"), str):
                yield (
                    scene_index,
                    f"scenes[{scene_index}].beats[{beat_index}].say",
                    beat["say"],
                    False,
                )


def _formula_syntax_issues(text: str) -> list[str]:
    issues: list[str] = []
    if _LATEX_COMMAND_RE.search(text):
        issues.append(
            "公式块不支持 LaTeX 命令（渲染器会原样显示反斜杠）；"
            "请用普通符号、^ 上标、_ 下标、/ 分数。"
        )
    if "$" in text:
        issues.append("公式块不要写 $ 数学定界符，直接写算式本身。")
    # Half-open intervals `[75,85)` are valid school notation; only check
    # parentheses when the text is not an interval list.
    if not re.search(r"\[[^\]]*\)", text):
        if text.count("(") != text.count(")"):
            issues.append("公式块括号不配对：() 数量不一致。")
        elif text.count("[") != text.count("]"):
            issues.append("公式块括号不配对：[] 数量不一致。")
    if re.search(r"[\^_]\s*(?:$|[)\]}.,;，。；])", text):
        issues.append("公式块的上标 ^ 或下标 _ 后面缺少内容。")
    return issues


def _normalize_math(text: str) -> str:
    return str(text or "").translate(_FULLWIDTH)


def _number_value(text: str) -> float | None:
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            return float(numerator) / float(denominator)
        return float(text)
    except (ValueError, ZeroDivisionError):
        return None


def _assignment_values(text: str) -> list[tuple[str, float]]:
    """Read standalone ``x = 5`` assignments, skipping chained equalities.

    ``x = 12 / 2 = 6`` is an equation with two equals signs, not an assignment
    of 12; ``2x - x = 3 + 2`` contains the substring ``x = 3`` which is a term
    rearrangement, not a final answer. Both are rejected here.
    """
    normalized = _normalize_math(text)
    if normalized.count("=") > 1:
        return []
    out: list[tuple[str, float]] = []
    for match in _ASSIGNMENT_RE.finditer(normalized):
        prefix = normalized[: match.start()].rstrip()
        if prefix.endswith(tuple("+-*/=^")):
            continue
        tail = normalized[match.end():]
        if tail and (tail[0].isalnum() or tail[0] in "/_"):
            continue
        if tail.lstrip().startswith(tuple("+-*/^=")):
            continue
        value = _number_value(match.group(2))
        if value is not None:
            out.append((match.group(1).lower(), value))
    return out


def _equation_chunks(text: str) -> list[str]:
    """Pull ASCII equation-shaped runs out of mixed Chinese narration."""
    normalized = _normalize_math(text)
    # Function/geometry notation is not a plain linear equation; e.g. log_2
    # would be truncated at the underscore into a bogus `2(x-1)=3`.
    if _FUNCTION_TEXT_RE.search(normalized):
        return []
    if normalized.count("=") > 1:
        # Chained equalities (`x = 12 / 2 = 6`, ratio chains, verification
        # sides) are not one plain equation; splitting would create fragments.
        return []
    if "_" in normalized or "^" in normalized:
        # Sequence/scientific notation (`a_{n+1}`, `10^23`) is not a plain
        # one-variable linear equation; splitting around _/^ creates fragments.
        return []
    chunks: list[str] = []
    for match in _FORMULA_CHARS_RE.findall(normalized):
        chunk = match.strip()
        if ":" in chunk:  # ratios like `12 : 32 : 44 = ...` are not equations
            continue
        if chunk.count("=") != 1:
            continue
        lhs, rhs = (part.strip() for part in chunk.split("=", 1))
        if not lhs or not rhs:
            continue
        if re.search(r"\d\s+[A-Za-z]", chunk):
            # `4.8 g` is a quantity with a unit, not a variable `g`.
            continue
        # A bare `x = 5` is an assignment, not an equation to solve.
        if re.fullmatch(r"[A-Za-z]", lhs) and re.fullmatch(_NUM_TOKEN, rhs):
            continue
        if not re.search(r"[A-Za-z]", lhs + rhs):
            continue
        if not re.search(r"\d", lhs + rhs):
            continue
        chunks.append(chunk)
    return chunks


def _parse_linear_solution(equation: str) -> tuple[str, float] | None:
    """Solve a one-variable linear equation; return ``(symbol, value)`` or None.

    Imported lazily: sympy is present in the desktop runtime, but the module
    must remain importable (and fail-open) in stripped test environments.
    """
    try:
        import sympy as sp
        from sympy.parsing.sympy_parser import (
            implicit_multiplication_application,
            parse_expr,
            standard_transformations,
        )
    except Exception:  # noqa: BLE001 — optional dependency, skip safely
        return None
    if equation.count("=") != 1:
        return None
    lhs_s, rhs_s = equation.split("=", 1)
    # Only single Latin letters are variables; numbers and operators are safe.
    variables = set(re.findall(r"[A-Za-z]", lhs_s + rhs_s))
    if not variables:
        return None
    local = {name: sp.Symbol(name) for name in variables}
    try:
        transformations = standard_transformations + (
            implicit_multiplication_application,
        )
        lhs = parse_expr(
            lhs_s, local_dict=local, transformations=transformations, evaluate=True
        )
        rhs = parse_expr(
            rhs_s, local_dict=local, transformations=transformations, evaluate=True
        )
        difference = sp.expand(lhs - rhs)
        symbols = difference.free_symbols
        if len(symbols) != 1:
            return None
        symbol = next(iter(symbols))
        if len(symbol.name) != 1:
            return None
        if sp.Poly(difference, symbol).degree() > 1:
            return None
        solutions = sp.solve(sp.Eq(lhs, rhs), symbol)
        if len(solutions) != 1 or not solutions[0].is_number:
            return None
        value = float(solutions[0])
        if not math.isfinite(value):
            return None
        return symbol.name.lower(), value
    except Exception:  # noqa: BLE001 — unparseable equation is skipped
        return None


def _near(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-6


def _linear_consistency_issues(spec: dict[str, Any]) -> list[dict[str, str]]:
    by_scene: dict[int, list[tuple[str, str, bool]]] = {}
    for scene_index, path, text, is_formula in _scene_texts(spec):
        by_scene.setdefault(scene_index, []).append((path, text, is_formula))

    diagnostics: list[dict[str, str]] = []
    for scene_index, texts in sorted(by_scene.items()):
        solved: dict[str, list[tuple[str, str, float]]] = {}
        assigned: dict[str, list[tuple[str, float]]] = {}
        for path, text, _is_formula in texts:
            # Assignments are read from the original sentence; equations from
            # ASCII runs so Chinese labels around them do not hide them.
            for symbol, value in _assignment_values(text):
                assigned.setdefault(symbol, []).append((path, value))
            for chunk in _equation_chunks(text):
                parsed = _parse_linear_solution(chunk)
                if parsed is None:
                    continue
                symbol, value = parsed
                solved.setdefault(symbol, []).append((path, chunk, value))

        for symbol, equations in solved.items():
            distinct_solutions = {round(value, 6) for _, _, value in equations}
            if len(distinct_solutions) != 1:
                # Multiple different problems/equations in one scene: we cannot
                # tell which one an answer belongs to, so stay silent.
                continue
            assigns = assigned.get(symbol, [])
            distinct_assigns = {round(value, 6) for _, value in assigns}
            if len(distinct_assigns) != 1:
                continue
            solved_value = next(iter(distinct_solutions))
            assign_value = next(iter(distinct_assigns))
            if _near(solved_value, assign_value):
                continue
            assign_path, _ = assigns[0]
            equation_path, chunk, _ = equations[0]
            diagnostics.append(
                _diag(
                    "error",
                    "math-inconsistent",
                    equation_path,
                    f"方程「{chunk}」的解是 {symbol} = {solved_value:g}，"
                    f"但本幕给出的答案是 {symbol} = {assign_value:g}"
                    f"（见 {assign_path}）；请核对推导步骤或答案。",
                )
            )
    return diagnostics


#: Blocks that actually draw something the eye can follow. Flow counts because
#: it is a spatial process diagram; text/formula/card/bullets/table do not.
_VISUAL_BLOCKS = {
    "geometry", "circuit", "optics", "numberline", "chemeq", "pedigree",
    "particle", "timeline", "chinamap", "labeled", "tree", "venn", "chart",
    "illustration", "flow", "solid", "plot", "force",
}

#: Questions that should be explained with visible reasoning. Kept deliberately
#: broad so physics/chemistry/biology prompts without the word "学科" still count.
_VISUAL_QUESTION_RE = re.compile(
    r"数学|物理|化学|生物|地理|科学|电路|电流|电压|电阻|电功率|欧姆|变阻器|透镜|光路|"
    r"受力|浮力|压强|密度|速度|加速度|运动|函数|方程|不等式|几何|三角形|四边形|圆|角|"
    r"数列|概率|统计|导数|向量|方程|化学反应|分子|原子|离子|元素|周期|溶液|酸|碱|盐|"
    r"细胞|基因|遗传|光合|呼吸|生态|地图|气候|地形|经纬|实验|公式|计算|证明|"
    r"math|physics|chemistry|biology|geography|science|graph|equation|geometry|"
    r"circuit|force|function|experiment",
    re.I,
)


def _normalized_block_type(block: Any) -> str:
    if not isinstance(block, dict):
        return ""
    return str(block.get("type") or "").strip().lower()


def _movie_kind(scene):
    if isinstance(scene.get("animation"), dict):
        from .animation_library import normalize_animation
        plan = normalize_animation(scene["animation"], scene.get("beats") or [])
        if plan:
            return plan["component"]
    if isinstance(scene.get("process"), dict):
        return scene["process"].get("topic")
    topic = scene.get("physicsDemo")
    return topic if topic in ("lever", "pulley", "circuit") else None


def check_visual_storyboard(spec: dict[str, Any], question: str = "") -> list[dict[str, str]]:
    """Reject slide-decks that are all prose for a science/visual question.

    Inspired by the visual storyboard requirement: the default scene-spec path
    used to drift into text / formula / card stacks because the prompt allowed
    ``text`` as a safe fallback. This gate asks for one repair round when a
    lesson has too few visual anchors to actually look like a visual lesson.
    It never invents content and stays silent for non-visual topics.
    """
    if not isinstance(spec, dict):
        return []
    scenes = [scene for scene in (spec.get("scenes") or []) if isinstance(scene, dict)]
    if len(scenes) < 4:
        return []
    visual_scenes = 0
    for scene in scenes:
        blocks = scene.get("blocks") if isinstance(scene.get("blocks"), list) else []
        if _movie_kind(scene) or any(_normalized_block_type(block) in _VISUAL_BLOCKS for block in blocks):
            visual_scenes += 1
    # Only enforce when the lesson already contains a visual block, or the
    # question is clearly a science / figure-based one; poetry or reading
    # comprehension lessons may legitimately stay text-only.
    if visual_scenes == 0 and not _VISUAL_QUESTION_RE.search(str(question or "")):
        return []
    minimum = max(2, math.ceil(len(scenes) * 0.4))
    if visual_scenes >= minimum:
        return []
    return [
        _diag(
            "error",
            "visual-too-sparse",
            "scenes",
            f"全课 {len(scenes)} 幕只有 {visual_scenes} 幕包含图形块，画面会像念 PPT；"
            f"请至少让 {minimum} 幕出现看得见的图形锚点（geometry/solid/plot/force/"
            "circuit/optics/numberline/chemEq/particle/pedigree/labeled/tree/venn/"
            "chart/flow/illustration 等），围绕一条视觉主线逐步增加标注或对照，"
            "而不是整幕堆文字和卡片。",
        )
    ]


def _incline_progression(scenes: list[dict]) -> bool:
    """A controlled comparison can teach more than a switch of templates."""
    stages = []
    for scene in scenes:
        blocks = scene.get("blocks")
        if not isinstance(blocks, list) or len(blocks) != 1 or not isinstance(blocks[0], dict):
            return False
        block = blocks[0]
        surface = block.get("surface")
        if block.get("type") != "force" or not isinstance(surface, dict) or surface.get("type") != "incline":
            return False
        angle = surface.get("angle")
        if type(angle) not in (int, float) or not 0 < angle < 90 or not block.get("forces"):
            return False
        stages.append((round(angle, 2), bool(block.get("decompose"))))
    return (len(set(stages)) >= 3 and len({a for a, _ in stages}) >= 2
            and len({d for _, d in stages}) == 2
            and all(a != b for a, b in zip(stages, stages[1:])))


def check_visual_variety(spec: dict[str, Any]) -> list[dict[str, str]]:
    """Ask for a repair when a multi-scene visual lesson reuses one block type.

    ``check_visual_storyboard`` already ensures enough scenes carry a figure;
    this companion gate keeps the lesson from turning every scene into the same
    flow/table/card template. It only runs when the lesson already has at least
    one visual block, so purely textual topics stay untouched.
    """
    if not isinstance(spec, dict):
        return []
    scenes = [scene for scene in (spec.get("scenes") or []) if isinstance(scene, dict)]
    if len(scenes) < 4:
        return []
    all_types: list[str] = []
    visual_scenes = 0
    for scene in scenes:
        blocks = scene.get("blocks") if isinstance(scene.get("blocks"), list) else []
        scene_types = [
            _normalized_block_type(block)
            for block in blocks
            if isinstance(block, dict) and _normalized_block_type(block)
        ]
        movie = _movie_kind(scene)
        if movie:
            scene_types = [movie]
        if movie or any(kind in _VISUAL_BLOCKS for kind in scene_types):
            visual_scenes += 1
        for kind in scene_types:
            if kind not in all_types:
                all_types.append(kind)
    if visual_scenes == 0 or len(all_types) >= 3 or _incline_progression(scenes):
        return []
    return [
        _diag(
            "error",
            "visual-too-uniform",
            "scenes",
            "全课只用了 "
            + "、".join(all_types)
            + " 这几种 block，表现方式过于单一；请至少组合 3 种不同 block 类型"
            "（如主图元 + flow/table + card/illustration），相邻两幕变化主图块或构图，"
            "让画面随讲解推进而不是重复同一模板。",
        )
    ]


def _exact_chain(text: str):
    """Check only standalone, exact numerical equalities in worked steps."""
    import ast
    from fractions import Fraction

    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return Fraction(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            a = value(node.operand)
            return -a if isinstance(node.op, ast.USub) else a
        if isinstance(node, ast.BinOp):
            a, b = value(node.left), value(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                return a / b
        raise ValueError

    if len(text) > 120 or re.search(r"错误|易错|反例|误区|错解|近似|估算|约等|保留", text):
        return None
    expr = text.split("：", 1)[-1].strip().translate(str.maketrans("−×÷（）＝", "-*/()="))
    if "=" not in expr or not re.fullmatch(r"[0-9 +*/()=\-]+", expr):
        return None
    try:
        values = [value(ast.parse(part.strip(), mode="eval").body) for part in expr.split("=")]
        return values
    except (SyntaxError, ValueError, ArithmeticError, RecursionError):
        return None


def _incorrect_arithmetic(text: str) -> bool:
    values = _exact_chain(text)
    return bool(values and len(set(values)) > 1)


def ambiguous_slope(question, options, answer):
    """Do not grade a unique slope if multiple exact calculations yield the key."""
    if "斜率" not in question or re.search("错误|不正确|不成立|不等|不能|反例|顺序", question):
        return False
    def result(option):
        values = _exact_chain(option if "=" in option else option + "=" + option)
        return values[0] if values and len(set(values)) == 1 else None
    key = result(options[answer])
    return key is not None and sum(result(option) == key for option in options) > 1


def _chart_voice_issues(spec: dict, lines: dict) -> list[dict[str, str]]:
    """Only compare direct readings of a single series, not predictions or conversions."""
    issues = []
    for i, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene, dict) or re.search("预测|猜想|错误|反例|误区", str(scene.get("heading"))):
            continue
        blocks = scene.get("blocks")
        if not isinstance(blocks, list) or len(blocks) != 1 or not isinstance(blocks[0], dict):
            continue
        block = blocks[0]
        series = block.get("series")
        if block.get("type") != "chart" or not isinstance(series, list) or len(series) != 1:
            continue
        if not isinstance(series[0], dict):
            continue
        values, labels = series[0].get("values"), block.get("labels")
        if not isinstance(labels, list) or not isinstance(values, list) or len(labels) != len(values):
            continue
        if not all(isinstance(label, str) and label for label in labels) or len(set(labels)) != len(labels):
            continue
        text = str(lines.get(scene.get("voice")) or "")
        for label, value in zip(labels, values):
            if type(value) not in (int, float):
                continue
            pattern = (r"(?:^|[。！；，、\n])\s*(?:图中|读图可知|再看)?"
                       + re.escape(label) + r"(?:的数值|的读数)?(?:为|是|等于)\s*"
                       + r"([+-]?[0-9]+(?:\.[0-9]+)?)\s*(?=[。！；，、\n]|$)")
            for match in re.finditer(pattern, text):
                if not math.isclose(float(match[1]), value, rel_tol=1e-9, abs_tol=1e-9):
                    issues.append(_diag("error", "chart-voice-mismatch", f"scenes[{i}]",
                        f"第{i+1}幕“{label}”图示为{value}，旁白为{match[1]}。对照原题核实两处读数，同步修正旁白、图表和分步字幕。"))
                    break
    return issues


def check_content(spec: dict[str, Any], question: str = "") -> list[dict[str, str]]:
    """Return repair feedback for mechanically checkable content mistakes."""
    if not isinstance(spec, dict):
        return []
    diagnostics: list[dict[str, str]] = []
    from .process_movie import check_process
    lines = {v.get("id"): v.get("text") for v in (spec.get("narration") or []) if isinstance(v, dict)}
    for i, scene in enumerate(spec.get("scenes") or []):
        if isinstance(scene, dict) and "process" in scene and not check_process(scene, lines.get(scene.get("voice"))):
            diagnostics.append(_diag("error", "process-mismatch", f"scenes[{i}]",
                                     "过程动画的标题、状态或讲稿不一致，请重新生成该幕。"))
    from .director import visual_conflicts
    diagnostics.extend(visual_conflicts(spec))
    from .teaching_quality import answer_conflicts
    diagnostics.extend(answer_conflicts(spec))
    diagnostics.extend(_chart_voice_issues(spec, lines))
    storyboard = check_visual_storyboard(spec, question)
    diagnostics.extend(storyboard)
    if not any(item.get("code") == "visual-too-sparse" for item in storyboard):
        diagnostics.extend(check_visual_variety(spec))

    from deeptutor.services.unit_conversion import wrong_conversion
    for scene_index, path, text, is_formula in _scene_texts(spec):
        if wrong_conversion(text) and not re.search(
            r"易错|误区|反例|错误|错解", str(spec["scenes"][scene_index].get("heading", ""))
        ):
            diagnostics.append(_diag("error", "unit-conversion", path, "两侧换算后数值不等，请核对进率和单位。"))
        if (is_formula or ".steps[" in path) and _incorrect_arithmetic(text):
            scene = spec["scenes"][scene_index]
            if not re.search(r"易错|误区|反例|错误|错解", str(scene.get("heading", ""))):
                diagnostics.append(_diag("error", "arithmetic-mismatch", path,
                                         f"等号两侧数值不一致，请逐步复算并修正：{text}"))
        if is_formula:
            for message in _formula_syntax_issues(text):
                diagnostics.append(_diag("error", "formula-syntax", path, message))
            continue
        if _LATEX_COMMAND_RE.search(text) or _MATH_DELIM_RE.search(text):
            diagnostics.append(
                _diag(
                    "error",
                    "raw-latex",
                    path,
                    "这段文字包含 LaTeX 记号；渲染器按纯文本显示，"
                    "请改成普通符号或口述（公式块可用 ^ / _ / /）。",
                )
            )

    diagnostics.extend(_linear_consistency_issues(spec))
    try:
        from deeptutor.agents.video_lesson.science_check import check_science_blocks

        diagnostics.extend(check_science_blocks(spec))
    except Exception:  # noqa: BLE001 — science checks must never break generation
        pass

    # Keep one diagnostic per (code, message): narration and beat say often
    # carry the same sentence, and repeating it burns repair prompt space.
    deduped: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in diagnostics:
        key = (item["code"], item["message"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped




def derive_think_scene_answers(spec: dict[str, Any]) -> list[str]:
    """Answers to equations shown in the scene that carries the ``think`` pause.

    Knowledge micro-lessons have no board-solve task, so this derives a
    distinctive answer form (``x=2``) from the lesson's own pause scene and
    lets the normal answer-leak audit check for early disclosure. Only the
    pause scene is used: earlier worked examples may legitimately show their
    own answers without leaking the pause question.
    """
    boundary = _think_scene_index(spec)
    if boundary is None:
        return []
    answers: list[str] = []
    for scene_index, _path, text, _is_formula in _scene_texts(spec):
        if scene_index != boundary:
            continue
        for chunk in _equation_chunks(text):
            parsed = _parse_linear_solution(chunk)
            if parsed is None:
                continue
            symbol, value = parsed
            if _near(value, round(value)):
                value_s = str(int(round(value)))
            else:
                value_s = f"{value:g}"
            answer = f"{symbol}={value_s}"
            if answer not in answers:
                answers.append(answer)
    return answers


def check_card_examples(card: dict[str, Any] | None) -> list[dict[str, str]]:
    """Check that card example answers satisfy the equations they come from.

    Returns diagnostics for authors/auditors; generation may log or surface
    them but should not treat an unreviewed card as the lesson writer's fault.
    """
    if not isinstance(card, dict):
        return []
    diagnostics: list[dict[str, str]] = []
    examples = card.get("example_problems")
    if not isinstance(examples, list):
        return diagnostics
    for index, example in enumerate(examples):
        if not isinstance(example, dict):
            continue
        question = str(example.get("question") or "")
        answer = str(example.get("answer") or "")
        assigns = dict(_assignment_values(answer))
        if not assigns:
            continue
        for chunk in _equation_chunks(question):
            parsed = _parse_linear_solution(chunk)
            if parsed is None:
                continue
            symbol, value = parsed
            if symbol not in assigns:
                continue
            if _near(value, assigns[symbol]):
                continue
            diagnostics.append(
                _diag(
                    "warn",
                    "card-example-mismatch",
                    f"example_problems[{index}]",
                    f"知识卡例题「{chunk}」的解是 {symbol} = {value:g}，"
                    f"但答案写的是 {answer}；请复核知识卡。",
                )
            )
    return diagnostics


def verify_equation_answer(question_text: str, answer: str) -> bool | None:
    """Deterministically check a simple one-variable linear example.

    Returns True when every parsed equation agrees with the stated assignment,
    False on a clear mismatch, and None when the example is not parseable.
    """
    assigns = dict(_assignment_values(answer))
    if not assigns:
        return None
    solutions: list[tuple[str, float]] = []
    for chunk in _equation_chunks(question_text):
        parsed = _parse_linear_solution(chunk)
        if parsed is None:
            continue
        symbol, value = parsed
        if symbol not in assigns:
            return None
        solutions.append((symbol, value))
    if not solutions:
        return None
    return all(_near(assigns[symbol], value) for symbol, value in solutions)


__all__ = [
    "check_card_examples",
    "check_content",
    "check_visual_storyboard",
    "derive_think_scene_answers",
    "verify_equation_answer",
]
