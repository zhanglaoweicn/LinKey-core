"""Small deterministic error analysis for localized Manim code repair.

Borrowed in spirit from Code2Video's error analyzer, without executing any
generated code: classify the error, locate the line / enclosing function or
class block, and append a concise repair context + strategy to the message
given to the repair model. The original error string is preserved.

The analyzer is best-effort and never raises on malformed tracebacks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ERROR_TYPE_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception))\b")
_LINE_RE = re.compile(r'(?:File "[^"]+",\s*line|line)\s+(\d+)', re.IGNORECASE)
_STATIC_LINE_RE = re.compile(r"\bL(\d+):")
_NAME_RE = re.compile(r"name '([^']+)' is not defined")
_ATTR_RE = re.compile(r"'([^']+)' object has no attribute '([^']+)'")


@dataclass
class ErrorAnalysis:
    error_type: str = ""
    line_number: int | None = None
    problematic_line: str = ""
    block_label: str = ""
    block_start: int | None = None
    block_end: int | None = None
    block_excerpt: str = ""
    hints: list[str] = field(default_factory=list)
    strategy: str = ""
    attempt: int = 1

    def to_text(self) -> str:
        lines = ["Localized error analysis:"]
        if self.error_type:
            lines.append(f"- error_type: {self.error_type}")
        if self.line_number:
            lines.append(f"- line: {self.line_number}")
        if self.problematic_line:
            lines.append(f"- failing_code: {self.problematic_line.strip()[:240]}")
        if self.block_label:
            lines.append(
                f"- relevant_block: {self.block_label}"
                + (
                    f" (lines {self.block_start}-{self.block_end})"
                    if self.block_start and self.block_end
                    else ""
                )
            )
        if self.block_excerpt:
            lines.append("- block_excerpt:\n" + self.block_excerpt)
        if self.strategy:
            lines.append(f"- repair_strategy: {self.strategy}")
        if self.hints:
            lines.append("- repair_hints:")
            lines.extend(f"  * {hint}" for hint in self.hints)
        return "\n".join(lines)


def strategy_for_attempt(attempt: int) -> str:
    if attempt <= 1:
        return (
            "focused_fix: change only the failing line/block; preserve the rest of "
            "the scene, its layout, pacing, and teaching flow."
        )
    if attempt == 2:
        return (
            "comprehensive_review: fix the error and check nearby Manim API calls, "
            "imports, variable names, and animation sequence for related issues."
        )
    return (
        "conservative_rewrite: simplify only the failing animation using reliable "
        "basic Manim patterns while preserving the original teaching goal and duration."
    )


def _extract_block(lines: list[str], line_number: int | None) -> tuple[str, int | None, int | None, str]:
    if not lines:
        return "", None, None, ""
    if line_number is None:
        end = min(len(lines), 60)
        return "\n".join(lines[:end]), 1, end, "scene"
    idx = max(0, min(line_number - 1, len(lines) - 1))
    # Find nearest enclosing class/def with lower indentation.
    target_indent = len(lines[idx]) - len(lines[idx].lstrip())
    start = idx
    label = ""
    for i in range(idx, -1, -1):
        stripped = lines[i].lstrip()
        indent = len(lines[i]) - len(stripped)
        if (stripped.startswith("def ") or stripped.startswith("class ")) and indent <= target_indent:
            start = i
            label = stripped.split("(", 1)[0].rstrip(":")
            if label.startswith("def "):
                label = label[4:].strip()
            elif label.startswith("class "):
                label = label[6:].strip()
            target_indent = indent
            break
    end = min(len(lines), idx + 12)
    for j in range(idx + 1, len(lines)):
        stripped = lines[j].strip()
        if stripped and (len(lines[j]) - len(lines[j].lstrip())) <= target_indent:
            end = j
            break
    # Add a little context around a single-line failure if the block is tiny.
    if not label:
        start = max(0, idx - 5)
        end = min(len(lines), idx + 6)
        label = "scene"
    excerpt = "\n".join(f"{n:>4}: {lines[n - 1]}" for n in range(start + 1, end + 1))
    if len(excerpt) > 2400:
        excerpt = excerpt[:2390] + "\n…(truncated)"
    return excerpt, start + 1, end, label


def analyze_manim_error(
    code: str, error_message: str, *, attempt: int = 1
) -> ErrorAnalysis:
    """Extract error type, line/block context, hints and a repair strategy."""
    text = str(error_message or "")
    code_lines = str(code or "").splitlines()
    analysis = ErrorAnalysis(attempt=attempt, strategy=strategy_for_attempt(attempt))

    matches = _ERROR_TYPE_RE.findall(text)
    if matches:
        analysis.error_type = matches[-1]
    elif "static scene check failed" in text.lower():
        analysis.error_type = "StaticSceneCheck"
    elif "layout check" in text.lower():
        analysis.error_type = "LayoutCheck"
    elif "visual review failed" in text.lower():
        analysis.error_type = "VisualReview"

    line_match = _STATIC_LINE_RE.search(text) or _LINE_RE.search(text)
    if line_match:
        try:
            line_number = int(line_match.group(1))
            if 1 <= line_number <= max(len(code_lines), 1):
                analysis.line_number = line_number
        except (TypeError, ValueError):
            pass
    # Prefer the last "line N" occurrence in a traceback (the failing frame).
    all_lines = _LINE_RE.findall(text)
    if all_lines:
        try:
            candidate = int(all_lines[-1])
            if 1 <= candidate <= max(len(code_lines), 1):
                analysis.line_number = candidate
        except (TypeError, ValueError):
            pass

    if analysis.line_number and code_lines:
        analysis.problematic_line = code_lines[analysis.line_number - 1]

    excerpt, start, end, label = _extract_block(code_lines, analysis.line_number)
    analysis.block_excerpt = excerpt
    analysis.block_start = start
    analysis.block_end = end
    analysis.block_label = label

    lowered = text.lower()
    if "nameerror" in lowered:
        name_match = _NAME_RE.search(text)
        if name_match:
            analysis.hints.append(
                f"Undefined name `{name_match.group(1)}`: import it from manim or fix its spelling/definition before use."
            )
        else:
            analysis.hints.append("Check variable spelling, definition scope, or Manim import.")
    elif "attributeerror" in lowered:
        attr_match = _ATTR_RE.search(text)
        if attr_match:
            analysis.hints.append(
                f"`{attr_match.group(1)}` has no attribute `{attr_match.group(2)}`; check the Manim API/version and spelling."
            )
        else:
            analysis.hints.append("Check the object's type and available Manim methods.")
    elif any(key in lowered for key in ("syntaxerror", "indentationerror")):
        analysis.hints.append("Fix the reported Python syntax/indentation first, then keep the surrounding animation unchanged.")
    elif "shape (1,2)" in lowered and "shape (1,3)" in lowered:
        analysis.hints.append(
            "Manim points must be 3D: replace [x, y] with [x, y, 0], or use axes.c2p(...)/plane.c2p(...)."
        )
    elif "latex" in lowered or "static scene check" in lowered:
        analysis.hints.append(
            "Fix the exact static/LaTeX issue reported (raw string, braces, command argument); "
            "if a formula is doubtful, fall back to Text for that beat."
        )
    elif "layout check" in lowered:
        analysis.hints.append(
            "Adjust only the named layout elements (position/scale/fade); do not rewrite the scene or change teaching flow."
        )
    elif "visual review failed" in lowered:
        analysis.hints.append(
            "Apply the listed visual-review improvements minimally; keep everything not listed unchanged."
        )
    if "self.camera.animate" in lowered:
        analysis.hints.append("Use self.move_camera(...) or self.set_camera_orientation(...) instead of animating self.camera.")
    if "prohibited call" in lowered or "import not allowed" in lowered:
        analysis.hints.append("Remove the disallowed import/call and implement the animation with allowed Manim/numpy/math APIs.")
    if len(analysis.hints) > 4:
        analysis.hints = analysis.hints[:4]
    return analysis


def build_localized_repair_context(
    code: str, error_message: str, *, attempt: int = 1
) -> str:
    """Return the original error plus localized context for the repair model."""
    original = str(error_message or "").strip()
    analysis = analyze_manim_error(code, original, attempt=attempt)
    context = analysis.to_text()
    if not context.strip():
        return original
    return (original + "\n\n" + context).strip() if original else context


__all__ = [
    "ErrorAnalysis",
    "analyze_manim_error",
    "build_localized_repair_context",
    "strategy_for_attempt",
]
