"""Safe, dependency-free single-variable expression evaluation for figures.

The model used to write a sampled curve into the lesson spec by hand, so a
parabola's turning point or a reciprocal curve's asymptote depended on the
model's arithmetic. This module lets a spec carry the *expression* instead and
lets the backend compute the samples deterministically:

    sample_curve("x^2-2x-3", -2, 5) -> [[[-2, 5], [-1, 0], ...]]

Only arithmetic, ``^`` / ``**``, parentheses and a small whitelist of maths
functions/constants are accepted. Anything else raises ``ExpressionError`` —
the caller turns that into a validation error so the model repairs the spec
rather than getting a silently wrong graph. Standard library only, shared by
the visualizer validators and the video-lesson spec normalizer.
"""

from __future__ import annotations

import ast
import math
import re
from typing import Iterable

__all__ = [
    "ExpressionError",
    "compile_expression",
    "expression_to_python_source",
    "evaluate_expression",
    "sample_curve",
    "sample_value",
]

_CONSTANTS = {"pi": math.pi, "e": math.e}
_FUNCTIONS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "sqrt": math.sqrt,
    "abs": abs,
    "ln": math.log,
    "log": math.log10,
    "log10": math.log10,
    "exp": math.exp,
}

_TRANSLATE = str.maketrans({
    "×": "*",
    "·": "*",
    "÷": "/",
    "−": "-",
    "－": "-",
    "＋": "+",
    "（": "(",
    "）": ")",
    "　": " ",
    "²": "^2",
    "³": "^3",
})

_MAX_LENGTH = 240
_MAX_EXPONENT = 64
_MAX_SAMPLES = 401


class ExpressionError(ValueError):
    """The expression is not a safe single-variable maths expression."""


def _preprocess(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        raise ExpressionError("expression is empty")
    if len(raw) > _MAX_LENGTH:
        raise ExpressionError("expression is too long")
    raw = raw.translate(_TRANSLATE).replace("^", "**")
    # Implicit multiplication the way a model/student writes it: 2x, 3(x+1),
    # 2sin(x), (x+1)(x-1), x(x+1). Function names stay untouched.
    raw = re.sub(r"(\d)\s*(?=(?:sin|cos|tan|sqrt|ln|log10|log|exp|abs|pi)\b)", r"\1*", raw)
    raw = re.sub(r"(\d)\s*(?=e(?![+-]?\d))", r"\1*", raw)
    raw = re.sub(r"(\d)\s*([x(])", r"\1*\2", raw)
    raw = re.sub(r"([x)])\s*(\d)", r"\1*\2", raw)
    raw = re.sub(r"([x)])\s*([x(])", r"\1*\2", raw)
    return raw


def _check_ast(node: ast.AST, variables: set[str]) -> None:
    if isinstance(node, ast.Expression):
        _check_ast(node.body, variables)
        return
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            raise ExpressionError("unsupported operator")
        _check_ast(node.left, variables)
        _check_ast(node.right, variables)
        return
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.UAdd, ast.USub)):
            raise ExpressionError("unsupported unary operator")
        _check_ast(node.operand, variables)
        return
    if isinstance(node, ast.Constant):
        if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
            raise ExpressionError("only numeric constants are allowed")
        return
    if isinstance(node, ast.Name):
        name = node.id
        if name in variables or name in _CONSTANTS:
            return
        raise ExpressionError(f"unknown symbol: {name}")
    if isinstance(node, ast.Call):
        if (
            not isinstance(node.func, ast.Name)
            or node.func.id not in _FUNCTIONS
            or node.keywords
            or len(node.args) != 1
        ):
            raise ExpressionError("only whitelisted single-argument functions are allowed")
        _check_ast(node.args[0], variables)
        return
    raise ExpressionError(f"unsupported syntax: {type(node).__name__}")


def compile_expression(expression: str, *, var: str = "x", aliases: Iterable[str] = ()):
    """Parse and whitelist-check an expression, returning its AST body."""
    variables = {str(var or "x")} | {str(alias) for alias in aliases if alias}
    source = _preprocess(expression)
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"cannot parse expression: {expression!r}") from exc
    _check_ast(tree, variables)
    return tree


class _PythonMathNames(ast.NodeTransformer):
    """Rewrite whitelisted names/functions to a ``math``-module expression."""

    _FUNC_MAP = {"ln": "log", "log": "log10"}

    def visit_Name(self, node: ast.Name):
        if node.id in _CONSTANTS:
            return ast.Attribute(
                value=ast.Name(id="math", ctx=ast.Load()),
                attr=node.id,
                ctx=ast.Load(),
            )
        return node

    def visit_Call(self, node: ast.Call):
        node = self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS:
            name = node.func.id
            if name != "abs":
                mapped = self._FUNC_MAP.get(name, name)
                node.func = ast.Attribute(
                    value=ast.Name(id="math", ctx=ast.Load()),
                    attr=mapped,
                    ctx=ast.Load(),
                )
        return node


def expression_to_python_source(expression: str, *, var: str = "x") -> str:
    """Return a plain-Python expression (using the ``math`` module) for a
    whitelisted formula, e.g. ``x^2-1`` -> ``x ** 2 - 1``.

    Used by deterministic Manim templates that need ``f(x)`` at arbitrary
    points (moving secant, tangent). Input goes through the same whitelist as
    ``compile_expression``, so the result is as safe as the AST we checked.
    """
    tree = compile_expression(expression, var=var)
    body = _PythonMathNames().visit(tree.body)
    ast.fix_missing_locations(body)
    return ast.unparse(body)


def _eval_node(node: ast.AST, value: float, variables: set[str]) -> float:
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in variables:
            return float(value)
        return float(_CONSTANTS[node.id])
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, value, variables)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, value, variables)
        right = _eval_node(node.right, value, variables)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ZeroDivisionError
            return left / right
        if isinstance(node.op, ast.Pow):
            if abs(right) > _MAX_EXPONENT:
                raise OverflowError
            return math.pow(left, right)
    if isinstance(node, ast.Call):
        func = _FUNCTIONS[node.func.id]  # type: ignore[union-attr]
        return float(func(_eval_node(node.args[0], value, variables)))
    raise ExpressionError("unsupported expression node")


def _evaluate(tree: ast.AST, value: float, variables: set[str]) -> float:
    result = _eval_node(tree.body, value, variables)  # type: ignore[attr-defined]
    if not math.isfinite(result):
        raise ValueError("non-finite result")
    return result


def evaluate_expression(expression: str, x: float, *, var: str = "x", aliases: Iterable[str] = ()) -> float:
    """Evaluate one expression at ``x``; raises ``ExpressionError`` on bad input."""
    variables = {str(var or "x")} | {str(alias) for alias in aliases if alias}
    tree = compile_expression(expression, var=var, aliases=aliases)
    try:
        return _evaluate(tree, float(x), variables)
    except (ValueError, ZeroDivisionError, OverflowError, TypeError) as exc:
        raise ExpressionError(f"expression has no real value at x={x}: {exc}") from exc


def sample_value(expression: str, x: float, *, var: str = "x", aliases: Iterable[str] = ()) -> float | None:
    """Like ``evaluate_expression`` but returns ``None`` for undefined points."""
    try:
        return evaluate_expression(expression, x, var=var, aliases=aliases)
    except ExpressionError:
        return None


def sample_curve(
    expression: str,
    x_min: float,
    x_max: float,
    *,
    samples: int = 81,
    var: str = "x",
    aliases: Iterable[str] = (),
) -> list[list[list[float]]]:
    """Sample ``y = f(x)`` over ``[x_min, x_max]`` as continuous polyline segments.

    Undefined points (``1/x`` at 0, ``sqrt`` of a negative) and clear jumps
    (asymptotes) split the result into separate segments so the renderer never
    joins across a gap with a false vertical line.
    """
    if not (math.isfinite(x_min) and math.isfinite(x_max)) or x_min >= x_max:
        raise ExpressionError("xRange must be a finite increasing interval")
    count = max(2, min(_MAX_SAMPLES, int(samples)))
    variables = {str(var or "x")} | {str(alias) for alias in aliases if alias}
    tree = compile_expression(expression, var=var, aliases=aliases)

    # First pass: evaluate the grid (None = undefined / non-finite).
    values: list[tuple[float, float | None]] = []
    for index in range(count):
        x = x_min + (x_max - x_min) * index / (count - 1)
        try:
            y = _evaluate(tree, x, variables)
        except (ValueError, ZeroDivisionError, OverflowError, TypeError, ExpressionError):
            y = None
        if y is not None and abs(y) > 1e7:
            y = None
        values.append((round(x, 4), y))

    # Robust vertical scale for spotting asymptotes that fall between samples
    # (e.g. an even sample count straddling x=0 for 1/x).
    magnitudes = sorted(abs(y) for _x, y in values if y is not None)
    scale = magnitudes[len(magnitudes) // 2] if magnitudes else 1.0
    scale = max(1e-6, scale)

    segments: list[list[list[float]]] = []
    current: list[list[float]] = []
    previous: tuple[float, float] | None = None
    for x, y in values:
        if y is None:
            if len(current) >= 2:
                segments.append(current)
            current = []
            previous = None
            continue
        if previous is not None:
            jump = abs(y - previous[1])
            sign_flip = previous[1] * y < 0
            if sign_flip and abs(previous[1]) > 6 * scale and abs(y) > 6 * scale and jump > 10 * scale:
                if len(current) >= 2:
                    segments.append(current)
                current = []
        current.append([x, round(y, 4)])
        previous = (x, y)
    if len(current) >= 2:
        segments.append(current)
    return segments
