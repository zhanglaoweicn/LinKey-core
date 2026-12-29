"""批改服务层（WP3 T3.4 / WP4 T4.3）—— 双重验证 + 错题入库 + 调度器挂接。

生成-验证分离（改造方案 5.2 ④）：
    ① GradingAgent（LLM）判定对错与错因；
    ② 算术验证器独立复核：题干含可计算算式（如 "12 - 5 = ?"）时，
       用受限 AST 求值核对孩子的答案——纯算术题沙箱结论优先于 LLM；
    ③ 分歧 → needs_review 标记（误判率门禁的核心机制）。

入库：仅错题入库（source=grading），RepetitionState 经内核调度器生成
（schedule_review + LearningEvidence，不重写间隔序列）。
"""

from __future__ import annotations

import ast
import re
import time
from typing import Any, NamedTuple

from deeptutor.agents.grading import GradingAgent
from deeptutor.learning.models import (
    KnowledgeType,
    LearningEvidence,
    RepetitionState,
)
from deeptutor.learning.scheduler import SpacedRepetitionScheduler
from deeptutor.services.mistakes import Mistake, MistakeSource, MistakeStatus, MistakeStore
from deeptutor.services.subject_engines import prescreen as subject_prescreen

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_ARITH_RE = re.compile(
    r"(-?\d+(?:\.\d+)?(?:\s*(?:[+\-*×÷/])\s*-?\d+(?:\.\d+)?)+)\s*=\s*[?？]?"
)
#: 答案值后面允许跟一段**不含数字**的尾巴（单位 / 修饰词）："5/12 千克"、"7 颗"。
#: 不含数字是硬条件 —— "3 余 1" 的尾巴里含数字，必须留在"多值 → 不判"那一档，
#: 否则 "3 余 1" 会被读成 3 并被拿去复核。
_UNIT_TAIL = r"(?P<tail>[^\d]*)"

#: 整个作答就是一个分数（可带无数字的单位尾巴）。
#: 识别它不是为了换算成小数，而是为了**换一种比法**（见 arithmetic_cross_check）。
_FRACTION_ONLY_RE = re.compile(
    rf"^\s*(?P<num>-?\d+(?:\.\d+)?)\s*/\s*(?P<den>\d+(?:\.\d+)?)\s*{_UNIT_TAIL}$"
)
#: 整个作答就是一个数（"7"、"3.33"、"7 颗"）。分数不会落进这条（尾巴不许含数字）。
_SINGLE_NUM_RE = re.compile(rf"^\s*(?P<num>-?\d+(?:\.\d+)?)\s*{_UNIT_TAIL}$")


class _Answer(NamedTuple):
    """孩子作答的解析结果。

    ``is_fraction`` 不是"值是多少"的信息，而是"该怎么比"的信息：分数答案只能判错、
    不能判对（见 ``arithmetic_cross_check`` 的说明）。
    """

    value: float
    decimals: int
    is_fraction: bool


def _decimal_places(literal: str) -> int:
    """字面量的小数位数（"3.33" → 2，"7" → 0）。用于四舍五入作答的比对。"""
    return len(literal.split(".", 1)[1]) if "." in literal else 0


def _answer_value(child_answer: str) -> _Answer | None:
    """孩子作答 → ``(数值, 字面量小数位, 是否分数形态)``；拿不准就 None（= 复核不适用）。

    为什么需要它：原实现是 ``float(_NUM_RE.findall(child_answer)[-1])``，即
    "取答案里最后一个数"。三类**正确**作答因此全被判错，再叠加
    ``grade_answer`` 的"分歧时以沙箱为准"与路由的"判错即入库"，最终
    正确答案被静默写进错题本：

    | 作答        | 旧实现取到 | 应为   |
    |------------|-----------|--------|
    | ``5/12``   | 12        | 0.4167 |
    | ``3 余 1`` | 1         | 3 余 1 |
    | ``3.33``   | 3.33      | 3.3333（保留两位） |

    取值规则（宁可退出复核，也不猜）：

    · 整串是 ``a/b``（可带不含数字的单位尾巴）→ 按分数解析，``is_fraction=True``
    · 整串是单个数（可带不含数字的单位尾巴）→ 该数
    · 只出现一个数值 → 取它（"还剩 9 颗" → 9，前缀修饰词不影响作答值）
    · 出现多个数值 → None（带余数、带分数、抄回题干算式等，猜错比不判更糟）
    · 一个数值都没有 → None（中文数字等：交回 LLM 单判，不当成答错）
    """
    text = (child_answer or "").strip()
    if not text:
        return None
    m = _FRACTION_ONLY_RE.match(text)
    if m:
        numerator, denominator = float(m.group("num")), float(m.group("den"))
        if denominator == 0:
            return None
        return _Answer(numerator / denominator, 0, is_fraction=True)
    m = _SINGLE_NUM_RE.match(text)
    if m:
        literal = m.group("num")
        return _Answer(float(literal), _decimal_places(literal), is_fraction=False)
    nums = _NUM_RE.findall(text)
    if len(nums) == 1:
        return _Answer(float(nums[0]), _decimal_places(nums[0]), is_fraction=False)
    return None


# ---- 算术验证器（第二意见）-----------------------------------------------------

_ALLOWED_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
                  ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)


def _safe_eval_arith(expr: str) -> float | None:
    """受限 AST 求值：仅数字与 + - * /。非法结构返回 None。"""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except (SyntaxError, ValueError):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            return None
    try:
        value = eval(  # noqa: S307 — AST 白名单后仅剩数字与四则
            compile(tree, "<arith>", "eval"), {"__builtins__": {}}, {}
        )
    except Exception:  # noqa: BLE001
        return None
    return float(value)


def arithmetic_cross_check(
    question_text: str,
    question_latex: str,
    child_answer: str,
) -> dict[str, Any] | None:
    """纯算术题的独立复核。返回 None = **不适用**（非可计算算式 / 答案里取不到唯一数值）。

    返回 ``{"verified": bool, "expected": str}``——verified=孩子的数值与
    算式求值一致。

    "不适用"与"判错"必须分开：复核是**第二意见**，孩子答了中文数字、写了
    带余数的一串数、或答案形态无法解析时，应当退出复核交回 LLM 单判，
    而不是用 ``verified: False`` 把这道题钉成错题。
    """
    src = f"{question_latex} {question_text}"
    m = _ARITH_RE.search(src.replace("×", "*").replace("÷", "/"))
    if not m:
        return None
    expected = _safe_eval_arith(m.group(1))
    if expected is None:
        return None

    answer = _answer_value(child_answer)
    if answer is None:
        return None

    if answer.is_fraction:
        # 分数作答**只允许判错，不允许判对**。
        # "10/24" 与 "5/12" 数值相等，但它到底对不对取决于题目要不要约分、要不要求最简
        # 形式 —— "把 10/24 化成最简分数" 答 "10/24" 是错的。这个要求本函数判断不了
        # （题干里可能根本不写，也可能换十种说法），所以数值相等时退出复核，把
        # "形式对不对"交回看得见题面的 LLM；数值确实不等时仍判错 —— 真错必须抓。
        if abs(answer.value - expected) < 1e-6:
            return None
        return {"verified": False, "expected": _fmt(expected)}

    if abs(answer.value - expected) < 1e-6:
        verified = True
    elif answer.decimals > 0 and round(expected, answer.decimals) == round(
        answer.value, answer.decimals
    ):
        # 四舍五入作答：题干是 "10 ÷ 3 = ?"，孩子按题意保留两位写 3.33。
        # 不能用"放宽容差"代替这条 —— 放宽会把 100 ÷ 7 的错答 14.73
        # （正确 14.29）也放过去；按孩子实际写的位数取整才既认对又认错。
        # decimals==0 不取整：否则 "10 ÷ 3" 答 3 会被凑成 3.3333 判对。
        verified = True
    else:
        verified = False
    return {"verified": verified, "expected": _fmt(expected)}


def _fmt(v: float) -> str:
    return str(int(v)) if abs(v - round(v)) < 1e-9 else str(round(v, 4))


# ---- 代数验证器（方程/一元二次）--------------------------------------------------
#
# 2026-12-05：纯口算已经能走确定性快速通道，但“解方程”仍要两个独立模型。
# 这里用 SymPy 做一次真正的代数复核：只处理一元一次/二次整式方程，
# 解析失败、分式/根式/多变量一律返回 None（不适用），交回原验证链路。
_ALGEBRA_HINT_RE = re.compile(
    r"解(?:这个)?方程|方程.{0,12}的解|求方程|求未知数|求\s*[xX]\s*的值|求\s*[xX]\s*[，,。]"
)
_ALGEBRA_EQ_RE = re.compile(r"[0-9A-Za-z()（）+\-*/.^×÷\s]{3,80}?=[0-9A-Za-z()（）+\-*/.^×÷\s]{1,80}")
_ALGEBRA_SAFE_RE = re.compile(r"^[0-9A-Za-z+\-*/.^()= ]+$")
_ALGEBRA_ASSIGN_RE = re.compile(r"([A-Za-z])\s*=\s*(-?\d+(?:\.\d+)?(?:/\d+)?)")


def algebra_cross_check(question_text: str, child_answer: str) -> dict[str, Any] | None:
    """一元一次/二次整式方程的独立复核；不适用返回 None。

    只认“解方程/方程的解/求 x 的值”这类题面，且方程必须只有一个变量、
    次数 ≤2。返回 ``{"verified": bool, "expected": str}``。
    """
    text = str(question_text or "")
    if not _ALGEBRA_HINT_RE.search(text):
        return None
    normalized = (
        text.replace("×", "*").replace("÷", "/").replace("−", "-")
        .replace("（", "(").replace("）", ")")
    )
    equations = [
        m.group(0).strip()
        for m in _ALGEBRA_EQ_RE.finditer(normalized)
        if any(ch.isalpha() for ch in m.group(0))
    ]
    if not equations:
        return None
    equation = max(equations, key=len)
    if equation.count("=") != 1:
        return None
    if not _ALGEBRA_SAFE_RE.match(equation):
        return None
    lhs, rhs = (part.strip() for part in equation.split("=", 1))
    if not lhs or not rhs:
        return None
    try:
        from sympy import Poly, Symbol, solve
        from sympy.parsing.sympy_parser import (
            convert_xor,
            implicit_multiplication_application,
            parse_expr,
            standard_transformations,
        )

        variables = sorted({ch for ch in equation if ch.isalpha()})
        if len(variables) != 1:
            return None
        var_name = variables[0]
        symbol = Symbol(var_name)
        transforms = standard_transformations + (
            implicit_multiplication_application, convert_xor,
        )
        left = parse_expr(lhs, transformations=transforms, local_dict={var_name: symbol})
        right = parse_expr(rhs, transformations=transforms, local_dict={var_name: symbol})
        expr = left - right
        if getattr(expr, "free_symbols", None) != {symbol}:
            return None
        poly = Poly(expr, symbol)
        if poly.degree() not in (1, 2):
            return None
        solutions = [sol for sol in solve(poly, symbol) if getattr(sol, "is_real", True)]
        if not solutions:
            return None
        expected = ", ".join(f"{var_name}={sol}" for sol in solutions)
    except Exception:  # noqa: BLE001 — 解析/求解失败视为不适用
        return None

    assignments = _ALGEBRA_ASSIGN_RE.findall(str(child_answer or ""))
    if assignments:
        try:
            from sympy import Rational

            values = [Rational(value) for var, value in assignments if var == var_name]
        except Exception:  # noqa: BLE001
            return None
    else:
        answer = _answer_value(str(child_answer or ""))
        values = [answer.value] if answer is not None else []
    if not values:
        return None
    try:
        remaining = list(solutions)
        for value in values:
            match = next(
                (sol for sol in remaining if abs(float(sol) - float(value)) < 1e-6),
                None,
            )
            if match is None:
                return {"verified": False, "expected": expected}
            remaining.remove(match)
        verified = not remaining
    except Exception:  # noqa: BLE001
        return None
    return {"verified": verified, "expected": expected}


# ---- 数值确定性判分（本地秒判）--------------------------------------------------
#
# 上游 v1.7.6 的 numeric_equivalent 覆盖逗号/小数点、分数、百分数、货币与单位。
# 这里只把它当**保守预判层**：仅单空、无歧义、且题面不要求特定书写形式时短路；
# 多空/歧义/格式要求/文字答案继续交给 LLM + 沙箱。尤其「把 10/24 化成最简分数」
# 这类题，数值相等不代表形式正确，必须 abstain。

_NUMERIC_FORM_CUE_RE = re.compile(
    r"最简|化简|约分|通分|化成|写成|表示|保留|精确到|近似|百分|小数|分数|科学记数|单位"
)
_FRACTION_FORM_RE = re.compile(r"\d\s*/\s*\d")


def _numeric_literal_norm(text: str) -> str:
    return (
        str(text or "")
        .strip()
        .lower()
        .replace("$", "")
        .replace("−", "-")
        .replace(" ", "")
    )


def numeric_local_verdict(
    child_answer: str,
    expected_answer: str,
    *,
    question_text: str = "",
) -> dict[str, Any] | None:
    """Stored/known answer key settles a single short numeric answer.

    Returns a grading verdict dict when the pair is comparable, unambiguous and
    single-part; ``None`` keeps the existing LLM + sandbox path. A clear numeric
    mismatch is safe to judge wrong, but a numeric match is accepted locally only
    when the question does not demand a particular written form and the two
    sides are not different fraction renderings (e.g. ``10/24`` vs ``5/12``).
    """
    from deeptutor.learning.grading import numeric_equivalent

    answer = str(child_answer or "").strip()
    expected = str(expected_answer or "").strip()
    if not answer or not expected:
        return None

    result = numeric_equivalent(answer, expected)
    if not result.comparable or result.ambiguous or len(result.parts) != 1:
        return None

    correct = bool(result.correct)
    if correct:
        if _NUMERIC_FORM_CUE_RE.search(str(question_text or "")):
            return None
        if (
            _FRACTION_FORM_RE.search(answer) or _FRACTION_FORM_RE.search(expected)
        ) and _numeric_literal_norm(answer) != _numeric_literal_norm(expected):
            return None

    if correct:
        explanation = "答对了：和正确答案一致。"
    else:
        shown = expected if len(expected) <= 80 else expected[:77] + "…"
        explanation = f"你写的答案和正确答案不一致。正确答案是 {shown}。"
    return {
        "correct": correct,
        "correct_answer": expected,
        "error_tags": [],
        "option_diagnoses": [],
        "explanation": explanation,
        "confidence": 0.98,
        "graded_locally": True,
    }


# ---- 服务层 ---------------------------------------------------------------------

def choice_conflict(question: str, answer: str, reason: str) -> bool:
    """Flag a contradictory final choice, without silently changing a grade."""
    labels = set(re.findall(r"(?:^|\s)([A-H])[.．、)]", question))
    key = re.fullmatch(r"\s*([A-H])\s*", answer)
    if not key or key[1] not in labels or len(labels) < 2:
        return False
    from deeptutor.services.order_check import checked_order

    checked = checked_order(question)
    if checked and checked != key[1]:
        return True
    conclusion = re.search(
        r"(?:故选|应选|正确答案(?:为|是)|所以选)\s*[:：]?\s*([A-H])[。.!！）)\s]*$", reason
    )
    if conclusion and conclusion[1] in labels:
        return conclusion[1] != key[1]
    # Match only a complete, unique ordering of symbolic variables.
    order = re.search(r"(?:故|所以|得到|得)\s*([a-z](?:\s*[<>]\s*[a-z]){2,})[。.!！\s]*$", reason)
    if order:
        options = re.findall(r"(?m)^\s*([A-H])[.．、)]\s*\$?([a-z](?:\s*[<>]\s*[a-z]){2,})\$?[ \t]*$", question)
        hits = [label for label, value in options if value.replace(" ", "") == order[1].replace(" ", "")]
        return len(hits) == 1 and hits[0] != key[1]
    return False


async def grade_answer(
    question_text: str,
    child_answer: str,
    *,
    question_latex: str = "",
    grade_band: str = "",
    subject: str = "",
    image_base64: str = "",
    points: int | float | None = None,
    solution_steps: list[Any] | None = None,
    step_rubric: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """① LLM 判定 + ② 算术复核。返回统一结构：

    ``{correct, correct_answer, error_tags, explanation, confidence,
    needs_review, cross_check}``

    ``correct`` 为 ``None`` 表示**没判准**（不是判错）：模型没给出判定、或题意本身
    有歧义。这条语义必须一路传到底 —— 上层据此既不画标注、也不入库错题。

    ``image_base64``：本题原卷裁切图（裸 base64）。文字题面来自读题转写、
    可能失真（负号丢失等）；带图时批改以图为准（见 GradingAgent.process）。
    """
    if "涂改不清" in str(child_answer or ""):
        return {
            "correct": None,
            "needs_review": True,
            "error": "",
            "error_tags": [],
            "explanation": "作答涂改后无法辨认最终内容，请让孩子重拍清晰作答或由家长确认。",
            "confidence": 0.0,
            "cross_check": None,
            "subject_check": None,
            "graded_locally": True,
        }
    rubric: dict[str, Any] | None = None
    if isinstance(step_rubric, dict) and isinstance(step_rubric.get("items"), list) and step_rubric["items"]:
        rubric = step_rubric
    elif points is not None or solution_steps:
        from deeptutor.services.step_grading import build_step_rubric

        rubric = build_step_rubric(
            question_text,
            steps=solution_steps,
            points=points,
            subject=subject,
        )
    agent = GradingAgent()
    verdict = await agent.process(
        question_text,
        child_answer,
        question_latex=question_latex,
        grade_band=grade_band,
        subject=subject,
        image_base64=image_base64,
        step_rubric=rubric,
    )
    if not verdict:
        return {"correct": None, "needs_review": True, "error": "grading agent 无输出",
                "error_tags": [], "cross_check": None, "step_rubric": rubric}
    if rubric is not None:
        from deeptutor.services.step_grading import normalize_step_scores

        verdict = normalize_step_scores(verdict, rubric)

    cross = arithmetic_cross_check(question_text, question_latex, child_answer)
    needs_review = bool(verdict.get("needs_review")) or verdict.get("correct") is None
    if cross is not None:
        if cross["verified"] and verdict["correct"]:
            pass  # 一致：判对
        elif not cross["verified"] and verdict["correct"] is False:
            pass  # 一致：判错
        else:
            # 分歧（含"模型没判定但沙箱算得出"）：纯算术题以沙箱为准，但标记复核
            needs_review = True
            verdict["correct"] = cross["verified"]
            verdict["confidence"] = min(verdict.get("confidence", 0.5), 0.5)

    # 学科硬检查器（WP9-2）：物理量纲 / 化学配平。数学由上面的算术沙箱承担。
    # 语义与沙箱一致但更保守：**只有 fail 能改判**（量纲/守恒是不容争辩的硬错），
    # pass 不足以判对（单位对了不代表数值对），只在与模型"判错"冲突时提请复核。
    subject_check = subject_prescreen(subject, question_text, question_latex, child_answer)
    if subject_check is not None:
        if subject_check["verdict"] == "fail" and verdict.get("correct") is True:
            verdict["correct"] = False
            verdict["confidence"] = min(verdict.get("confidence", 0.5), 0.5)
            needs_review = True
        elif subject_check["verdict"] == "pass" and verdict.get("correct") is False:
            if subject_check.get("can_affirm"):
                verdict["correct"] = True
                verdict["confidence"] = min(verdict.get("confidence", 0.5), 0.5)
            needs_review = True

    if choice_conflict(question_text, str(verdict.get("correct_answer") or ""),
                       str(verdict.get("explanation") or "")):
        needs_review = True
        verdict["correct"] = None
        verdict["confidence"] = 0.0
        verdict["correct_answer"] = ""

    correct_value = verdict.get("correct")
    verdict_value = (
        "correct" if correct_value is True
        else "incorrect" if correct_value is False
        else "uncertain"
    )
    source = "llm"
    if verdict.get("graded_locally"):
        source = "local"
    elif cross is not None and needs_review:
        source = "cross_check"
    elif subject_check is not None and needs_review:
        source = "subject_check"
    return {
        **verdict,
        "verdict": {
            "value": verdict_value,
            "reason": str(verdict.get("explanation") or ""),
            "source": source,
            "error_types": list(verdict.get("error_tags") or []),
            "knowledge": list(verdict.get("knowledge") or []),
            "parts": [],
        },
        "needs_review": needs_review,
        "cross_check": cross,
        "subject_check": subject_check,
        "step_rubric": rubric,
    }


def _coerce_source_bbox(raw: list[float] | tuple[float, ...] | None) -> list[int] | None:
    """溯源 bbox 收口：xywh 四数、0-1000 栅格取整 clamp；形状不对 → None（不造近似值）。

    读题模型偶尔输出 **0-1 分数形式**（实测 2026-11-07：[0.08, 0.088, 0.83, 0.052]）。
    判别规则与前端 toSafeBox 的 GRID_THRESHOLD=1.5 同源：全值 ≤1.5 视为 0-1 分数
    → ×1000 归入栅格；否则按 0-1000 原值收口。不做第三种猜测。
    """
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        vals = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if any(v != v for v in vals):  # NaN
        return None
    if vals and max(abs(v) for v in vals) <= 1.5:
        vals = [v * 1000 for v in vals]  # 0-1 分数 → 0-1000 栅格
    try:
        x, y, w, h = (int(round(v)) for v in vals)
    except (TypeError, ValueError, OverflowError):
        return None
    clamp = lambda v: max(0, min(1000, v))  # noqa: E731 — 单行 clamp 语义直白
    x, y, w, h = clamp(x), clamp(y), clamp(w), clamp(h)
    if w == 0 or h == 0:
        return None
    return [x, y, w, h]


#: 跨路径去重阈值——题干 bigram Jaccard ≥ 0.62 视为同一道题（与整卷会话
#: 去重、structure.py 同算法同阈值）。同一题两次 OCR 的文本必有微差
#: （标点全半角、`x/y` vs `x/3` 转写），精确匹配挡不住重复入库。
_MISTAKE_DUPE_THRESHOLD = 0.62


def _question_bigrams(text: str) -> set[str]:
    t = "".join(str(text or "").split())
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


#: 数字指纹：顺序保留的数字串（含负号/小数）。同模板不同数字的平行题
#: （「抛物线焦点弦 1/2/3」「计算 1/2+1/4 与 1/3+1/4」）bigram 相似度接近 1，
#: 但它们是不同的题——只靠相似度会合并成一条，错题本直接丢题。
_NUMBER_TOKEN_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _number_tokens(text: str) -> tuple[str, ...]:
    return tuple(_NUMBER_TOKEN_RE.findall(str(text or "")))


def _find_duplicate_mistake(store: "MistakeStore", question_text: str, child_id: str) -> "Mistake | None":
    """按题干 bigram 相似度找已入库的同题（同 child）。

    读题/判分/老师批改三条入库路径都走 ingest_graded_mistake，去重收口在此
    一处——重拍同卷、整页批改与单题判分先后到达不会再堆重复条目。

    数字指纹否决（2026-12-04）：两边都带数字且数字序列不一致 → 判为不同的题，
    不参与相似度比较。取舍写在明处——宁可多留一条（最多多练一遍），也不能
    把一道没做过的题并进别的题（错题本丢题、复习漏练，且不可恢复）。
    数字一致或一方没有数字时行为不变：重拍同卷仍只留一条。
    """
    A = _question_bigrams(question_text)
    if not A:
        return None
    digits_a = _number_tokens(question_text)
    try:
        existing = store.list(child_id=child_id)
    except Exception:  # noqa: BLE001 — 查重失败宁可多录，不可漏录
        return None
    for old in existing:
        B = _question_bigrams(old.question_text)
        if not A or not B:
            continue
        digits_b = _number_tokens(old.question_text)
        if digits_a and digits_b and digits_a != digits_b:
            continue
        if len(A & B) / len(A | B) >= _MISTAKE_DUPE_THRESHOLD:
            return old
    return None


def ingest_graded_mistake(
    store: MistakeStore,
    *,
    question_text: str,
    question_latex: str = "",
    child_answer: str,
    verdict: dict[str, Any],
    snapshot_path: str | None = None,
    child_id: str = "default",
    grade_band: str = "primary_high",
    subject: str = "",
    knowledge_points: list[str] | None = None,
    source_bbox: list[float] | tuple[float, ...] | None = None,
    source_page_id: str = "",
    read_structure_id: str = "",
    read_structure_title: str = "",
    options: dict[str, str] | None = None,
    teacher_verdict: str = "unknown",
    teacher_comment: str = "",
) -> Mistake:
    """把一道判错的题写入库 + 生成首次复习计划（内核调度器）。

    正确的题不入库（错题本定义）；needs_review 的题照常入库但单独可查。

    ``subject`` 空串时**不写 "math"**：``Mistake.subject`` 的默认值曾是 ``"math"``，
    而没有任何一处给它赋过真值，于是所有错题在家长侧都被算成数学。
    宁可留空（家长端显示"未分类"），也不要一个看起来像结论的默认值。

    ``source_bbox``/``source_page_id`` 是溯源契约（ML-03 / §7.6）：题干框
    xywh 0-1000 + 会话页引用。bbox 做栅格 clamp（0-1000 取整）；形状不对
    或越界值过多时存 None——拿不到就不硬造，关联题卡按缺省处理。

    同题去重（2026-11-14）：入库前按题干 bigram 找已录条目，命中即合并
    （回填空缺字段、更新老师判定）并返回旧条目——不新增。三条入库路径
    （读题收尾 / 单题判分 / 整页批改）自动同享。
    """
    # 入库前公式规范化（2026-11-21 存储层防线）：折叠双反斜杠转义残留、
    # 剥尾部悬空反斜杠——识别端的转义污染在入库前修正，下游批改/变式/
    # 渲染全部受益。与前端 latex.ts 守卫同一套规则。
    from deeptutor.services.mistakes.latex_guard import normalize_question_pair

    question_text, question_latex = normalize_question_pair(question_text, question_latex)
    duplicate = _find_duplicate_mistake(store, question_text, child_id)
    if duplicate is not None:
        if (not duplicate.wrong_answer) and child_answer:
            duplicate.wrong_answer = str(child_answer)[:200]
        if (not duplicate.options) and options:
            duplicate.options = {str(k): str(v) for k, v in options.items() if str(v).strip()}
        if str(teacher_verdict or "unknown") != "unknown":
            duplicate.teacher_verdict = str(teacher_verdict)[:12]
        if str(teacher_comment or "").strip():
            duplicate.teacher_comment = str(teacher_comment)[:120]
        if (not duplicate.mistake_analysis) and verdict.get("explanation"):
            duplicate.mistake_analysis = str(verdict["explanation"])
        if (not duplicate.correct_answer) and verdict.get("correct_answer"):
            duplicate.correct_answer = str(verdict["correct_answer"])
        store.update(duplicate)
        return duplicate
    tags = [t for t in verdict.get("error_tags", []) if t]
    # Prefer question-specific grading tags over a weak lexical card match.
    tags_from_grade = verdict.get("knowledge")
    if not knowledge_points and isinstance(tags_from_grade, list):
        knowledge_points = list(dict.fromkeys(
            t.strip() for t in tags_from_grade
            if isinstance(t, str) and 0 < len(t.strip()) <= 64 and "\n" not in t
        ))[:3]
    # 图谱锚定（P1）：调用方未给知识点时按题干匹配本地知识卡/图谱
    if not knowledge_points:
        try:
            from deeptutor.services.k12_graph import anchor_knowledge_points

            knowledge_points = anchor_knowledge_points(question_text)
        except Exception:  # noqa: BLE001 — 锚定失败不阻塞入库
            knowledge_points = []
    # 知识点稳定归组（2026-11-20）：把 kg id / 各种题干说法收口到最小中文表，
    # 避免同一知识点在错题本里被拆成多组。
    # 2026-11-25：subject 为空/other 时按题干反推学科，否则数学题会一直显示
    # “其他”，错题本/家长报告也被归到错误学科。
    try:
        from deeptutor.services.mistakes.knowledge_points import classify

        subject, knowledge_points = classify(subject, question_text, knowledge_points)
    except Exception:  # noqa: BLE001 — 归组失败不阻塞入库
        pass

    scheduler = SpacedRepetitionScheduler()
    state = RepetitionState(next_review_at=time.time())
    state = scheduler.schedule_review(
        state,
        KnowledgeType.PROCEDURE,
        LearningEvidence(
            knowledge_point_id=(knowledge_points or ["general"])[0],
            source="homework_grading",
            assessment_type="quiz",
            result="incorrect",
            quality=0.0,
        ),
    )
    # 结构卡锚定（P0-6）：同一「方法」的题才能合并成"这个套路错了 N 次"。
    # 匹配不上就不写（空串），不是写"其他"——见 structure.py 的阈值说明。
    # B9（2026-11-07）：读题时 kp 标签已锚定的结构**优先复用**（读题有 LLM 视觉
    # 上下文，锚得比纯文本 match 准）；未提供时才回退 match_structure。
    structure_id, structure_title, structure_conf = "", "", 0.0
    if str(read_structure_id or "").strip():
        structure_id = str(read_structure_id).strip()
        structure_title = str(read_structure_title or "").strip()
        structure_conf = 1.0  # 读题锚定视为确证（LLM 视觉 + 题面双重依据）
    else:
        try:
            from deeptutor.services.mistakes.structure import match_structure

            hit = match_structure(question_text, subject=subject)
            if hit is not None:
                structure_id, structure_title, structure_conf = (
                    hit.structure_id,
                    hit.title,
                    hit.score,
                )
        except Exception:  # noqa: BLE001 — 归并失败不阻塞入库
            pass

    mistake = Mistake(
        child_id=child_id,
        grade_band=grade_band,
        subject=subject or "other",
        question_text=question_text,
        question_latex=question_latex,
        wrong_answer=child_answer,
        correct_answer=str(verdict.get("correct_answer") or ""),
        error_tags=tags,
        knowledge_points=knowledge_points or [],
        source=MistakeSource.GRADING,
        status=MistakeStatus.ACTIVE,
        needs_review=bool(verdict.get("needs_review")),
        repetition=state,
        snapshot_path=snapshot_path,
        structure_id=structure_id,
        structure_title=structure_title,
        structure_confidence=structure_conf,
        source_bbox=_coerce_source_bbox(source_bbox),
        source_page_id=str(source_page_id or "")[:120],
        # 错因叙述接住（2026-11-08）：grading explanation 之前入库即丢，
        # 复习对照卡与家长详情都要用它——"你错在哪"独立于"这题怎么解"。
        mistake_analysis=str(verdict.get("explanation") or ""),
        # 选择题结构化选项 + 逐选项错法诊断（2026-11-13 接住：此前诊断只在
        # 判分响应里下发、入库即丢；练习客观判分也依赖 options 落库）
        options={str(k): str(v) for k, v in (options or {}).items() if str(v).strip()},
        option_diagnoses=[
            d for d in (verdict.get("option_diagnoses") or [])
            if isinstance(d, dict)
        ],
        teacher_verdict=str(teacher_verdict or "unknown")[:12],
        teacher_comment=str(teacher_comment or "")[:120],
        step_scores=[d for d in (verdict.get("step_scores") or []) if isinstance(d, dict)],
        partial_score=verdict.get("partial_score") if isinstance(verdict.get("partial_score"), dict) else None,
    )
    # 掌握度初始估算（rule 源）：刚入库 → 低概率 + 错因扣减理由
    from deeptutor.services.mistakes.review import refresh_mastery

    refresh_mastery(mistake)
    store.add(mistake)
    # P2 消费 1（诊断回溯）：图谱锚定的前置链 → k12.prereq_gap 事件
    # （家长端/孩子端可展示"先补什么"）。锚定失败/无前置链 → 无事件。
    try:
        from deeptutor.services.k12_graph import maybe_emit_prereq_gap_event

        maybe_emit_prereq_gap_event(child_id, question_text, knowledge_points)
    except Exception:  # noqa: BLE001 — 前置链诊断不阻塞入库
        pass
    return mistake
