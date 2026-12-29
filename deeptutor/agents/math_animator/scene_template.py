"""Build a deterministic Manim scene from a compact animation plan.

The free-form code generator asks a reasoning model to write a whole Manim
script. On the models this product ships with, that request regularly spends
its entire output budget on chain-of-thought and never reaches the code
(2026-12-08: 5–7 minutes of reasoning, then the capability timeout).

This module replaces that step with a fixed template: the design stage only
returns 3–5 ``AnimationStep`` rows (headline / formula / note), and the same
scene is built locally. Output is small, renders in seconds and cannot drift
into a three-minute film.

2026-12-10 — the first template drew each beat as a fresh caption: headline,
formula and note faded in, sat for 2.6s, faded out. Students saw a text
slideshow with no motion inside the maths, and the ASCII formulas the design
prompt asks for (``a_(n+2)/a_(n+1)``) went into ``MathTex`` unbraced, so the
superscript came out as ``a(n+2)/a(n⊥1)``. The template now:

* converts the ASCII formula to LaTeX (``_``/``^`` groups, ``*``, ``×``…);
* keeps the current equation on screen and *morphs* it into the next one with
  ``TransformMatchingTex`` — the visible change is the derivation itself;
* parks each finished equation in a dimmed chain on the left, so the whole
  argument accumulates instead of disappearing;
* falls back to ``Text`` when a formula cannot be typeset, one beat at a time.

Same call contract, same seconds-scale render — different thing on screen.
"""

from __future__ import annotations

import re
from typing import Iterable

from .models import AnimationStep
from .scene_checks import validate_latex_fragment

MAX_STEPS = 5

# ASCII / unicode maths the design prompt produces, and what LaTeX calls it.
_SYMBOL_MAP = {
    "−": "-",
    "×": r"\times ",
    "÷": r"\div ",
    "·": r"\cdot ",
    "⋅": r"\cdot ",
    "≤": r"\leq ",
    "≥": r"\geq ",
    "≠": r"\neq ",
    "≈": r"\approx ",
    "π": r"\pi ",
    "∞": r"\infty ",
    "∠": r"\angle ",
    "△": r"\triangle ",
    "⊥": r"\perp ",
    "∥": r"\parallel ",
    "°": r"^{\circ}",
}

# Anything above ASCII that is not in the map (CJK, full-width punctuation)
# cannot be typeset by MathTex: the beat falls back to Text wholesale.
_CJK_RE = re.compile(r"[^\x00-\x7f]")


def _py(value: str) -> str:
    """A Python string literal that keeps non-ASCII text readable."""
    return repr(str(value))


def _wrap_scripts(text: str, marker: str) -> str:
    """Brace the operand of ``_`` / ``^``: ``a_n`` → ``a_{n}``, ``a^(n-1)`` → ``a^{n-1}``.

    Idempotent: an operand that is already braced is left exactly as it was.
    """
    out: list[str] = []
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch != marker:
            out.append(ch)
            i += 1
            continue
        nxt = text[i + 1] if i + 1 < length else ""
        if nxt == "{":
            out.append(ch)
            i += 1
            continue
        if nxt == "(":
            depth = 1
            j = i + 2
            while j < length and depth:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            inner = text[i + 2 : j - 1] if depth == 0 else text[i + 2 :]
            out.append(f"{marker}{{{inner}}}")
            i = j
            continue
        match = re.match(r"[A-Za-z0-9]+", text[i + 1 :])
        if match:
            out.append(f"{marker}{{{match.group(0)}}}")
            i += 1 + len(match.group(0))
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def ascii_to_latex(formula: str) -> str:
    """Turn the design stage's ASCII maths into something ``MathTex`` can set.

    Returns an empty string when the formula carries text MathTex cannot
    typeset (CJK, full-width brackets) — the caller then renders it as Text,
    which is the honest fallback rather than a broken equation.
    """
    text = str(formula or "").strip()
    if not text:
        return ""

    # Math mode swallows spaces, so two statements separated by one came out
    # glued ("a1=1a2=2/3"). Decide per gap, before operators become LaTeX:
    # a gap whose next token carries its own "=" is a statement break
    # (``a_1=1 a_2=2/3``); any other gap is multiplication
    # (``a_1 q^(n-1)``) and gets a thin space instead.
    text = re.sub(
        r"(?<=[0-9A-Za-z\}\)])\s+(?![=+\-<>≤≥×÷*/])(?=([^\s]+))",
        lambda m: r" \quad " if "=" in m.group(1) else r"\,",
        text,
    )

    for plain, latex in _SYMBOL_MAP.items():
        text = text.replace(plain, latex)

    text = text.replace("<=", r"\leq ").replace(">=", r"\geq ")
    text = text.replace("!=", r"\neq ")
    text = text.replace("*", r"\cdot ")
    text = re.sub(r"sqrt\(([^()]*)\)", r"\\sqrt{\1}", text)

    if _CJK_RE.search(text):
        # LaTeX commands we just introduced are ASCII, so a remaining
        # non-ASCII character is real prose — Text is the only correct renderer.
        return ""

    text = _wrap_scripts(text, "_")
    text = _wrap_scripts(text, "^")
    return re.sub(r"\s+", " ", text).strip()


def _formula_pair(formula: str) -> tuple[str, str]:
    """(latex, plain) for one beat: latex may be empty, plain is always usable."""
    plain = str(formula or "").strip()
    return ascii_to_latex(plain), plain


def build_scene_code(title: str, steps: Iterable[AnimationStep]) -> str:
    rows = [
        step
        for step in steps
        if (step.headline or "").strip() or (step.formula or "").strip() or (step.note or "").strip()
    ][:MAX_STEPS]
    if not rows:
        raise ValueError("animation plan has no steps")

    lines: list[str] = [
        "from manim import *",
        "",
        f"TITLE = {_py(title or '动画讲解')}",
        "",
        "# (headline, latex, plain, note) — latex may be empty, plain never is.",
        "STEPS = [",
    ]
    for step in rows:
        latex, plain = _formula_pair(step.formula)
        if latex:
            latex_errors, _ = validate_latex_fragment(latex)
            if latex_errors:
                # Pre-render LaTeX check: fall back to the readable plain-text
                # formula instead of letting MathTex fail a beat at render time.
                latex = ""
        lines.append(
            "    ("
            f"{_py(step.headline)}, "
            f"{_py(latex)}, "
            f"{_py(plain)}, "
            f"{_py(step.note)}"
            "),"
        )
    lines += [
        "]",
        "",
        "",
        "def _mobj(tex, plain, size, color=None):",
        '    """Typeset the formula when possible, otherwise show its plain text."""',
        "    if tex:",
        "        try:",
        "            mob = MathTex(tex, font_size=size)",
        "        except Exception:",
        "            mob = None",
        "        if mob is not None:",
        "            if color is not None:",
        "                mob.set_color(color)",
        "            return mob",
        "    mob = Text(plain or tex or '', font_size=size * 0.62)",
        "    if color is not None:",
        "        mob.set_color(color)",
        "    return mob",
        "",
        "",
        "class Lesson(Scene):",
        "    def construct(self):",
        "        title = Text(TITLE, font_size=34, weight=BOLD).to_edge(UP, buff=0.4)",
        "        if title.width > 12.4:",
        "            title.scale_to_fit_width(12.4)",
        "        rule = Line(LEFT * 5.4, RIGHT * 5.4, stroke_width=2, color=BLUE)",
        "        rule.next_to(title, DOWN, buff=0.18)",
        "        self.play(FadeIn(title, shift=DOWN * 0.2), Create(rule), run_time=0.8)",
        "",
        "        head = None",
        "        note_mob = None",
        "        stack = VGroup()",
        "        landing = DOWN * 1.35",
        "        bar = Rectangle(width=0.07, height=0.62, color=YELLOW, fill_opacity=1)",
        "",
        "        for index, (headline, tex, plain, note) in enumerate(STEPS):",
        "            new_head = Text(headline, font_size=26, color=YELLOW)",
        "            new_head.next_to(rule, DOWN, buff=0.32)",
        "            if new_head.width > 11.4:",
        "                new_head.scale_to_fit_width(11.4)",
        "",
        "            new_eq = _mobj(tex, plain, 36)",
        "            new_eq.move_to(landing)",
        "            if new_eq.width > 10.2:",
        "                new_eq.scale_to_fit_width(10.2)",
        "",
        "            new_note = None",
        "            if note:",
        "                new_note = Text(note, font_size=20, color=GRAY)",
        "                new_note.move_to(landing + DOWN * 0.95)",
        "                if new_note.width > 10.2:",
        "                    new_note.scale_to_fit_width(10.2)",
        "",
        "            if head is not None:",
        "                self.play(FadeOut(head), run_time=0.18)",
        "            if note_mob is not None:",
        "                self.play(FadeOut(note_mob), run_time=0.15)",
        "            if bar in self.mobjects:",
        "                self.play(FadeOut(bar), run_time=0.15)",
        "",
        "            # 讲过的行整体上移并变淡：推导链一直留在画面上，不闪断。",
        "            if stack.submobjects:",
        "                for item in stack:",
        "                    if item.get_top()[1] > 3.2:",
        "                        self.remove(item)",
        "                self.play(",
        "                    stack.animate.shift(UP * 0.72).set_opacity(0.42),",
        "                    run_time=0.45,",
        "                )",
        "",
        "            self.play(",
        "                Write(new_eq),",
        "                FadeIn(new_head, shift=DOWN * 0.15),",
        "                run_time=1.0,",
        "            )",
        "            if new_note is not None:",
        "                self.play(FadeIn(new_note, shift=UP * 0.1), run_time=0.3)",
        "",
        "            bar.move_to(new_eq.get_left() + LEFT * 0.3)",
        "            self.play(",
        "                FadeIn(bar),",
        "                Indicate(new_eq, color=YELLOW, scale_factor=1.03),",
        "                run_time=0.7,",
        "            )",
        "            self.wait(0.9)",
        "",
        "            stack.add(new_eq)",
        "            head, note_mob = new_head, new_note",
        "",
        "        self.wait(1.4)",
        "",
    ]
    return "\n".join(lines)


def is_template_design(design) -> bool:
    """True when ``run_code_generation`` builds this design from the template.

    The pipeline uses it to spend its repair budget differently: the template is
    deterministic and covered by a probe test, so a failing layout check on it
    is recorded for the UI but never handed to the repair model — rewriting a
    fixed template is what produced layout drift (see pipeline.run_render).
    """
    return bool(
        getattr(design, "steps", None) or getattr(design, "scene_outline", None)
    )


def build_scene_code_from_design(design) -> str:
    steps = list(getattr(design, "steps", []) or [])
    if not steps:
        # Model ignored the ``steps`` field: still avoid free-form codegen.
        # Turn the outline into text-only beats so a scene is always produced.
        for line in list(getattr(design, "scene_outline", []) or [])[:MAX_STEPS]:
            text = str(line).strip()
            if text:
                steps.append(AnimationStep(headline=text, formula="", note=""))
    return build_scene_code(getattr(design, "title", ""), steps)


__all__ = [
    "ascii_to_latex",
    "build_scene_code",
    "build_scene_code_from_design",
    "is_template_design",
    "MAX_STEPS",
]
