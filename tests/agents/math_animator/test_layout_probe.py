"""The Manim dry-run geometry probe on tiny scenes (skipped without Manim)."""

from __future__ import annotations

import asyncio
import importlib.util
import shutil

import pytest

from deeptutor.agents.math_animator.layout_probe import geometry_review, scene_name_of

needs_manim = pytest.mark.skipif(
    importlib.util.find_spec("manim") is None or shutil.which("latex") is None,
    reason="manim or latex not installed",
)

HEAD = "from manim import *\n\nclass S(Scene):\n    def construct(self):\n"


def _review(body: str):
    return asyncio.run(geometry_review(HEAD + body))


def test_scene_name_of() -> None:
    assert scene_name_of(HEAD) == "S"
    assert scene_name_of("class Foo(MovingCameraScene):\n    pass") == "Foo"
    assert scene_name_of("x = 1") is None


@needs_manim
def test_clean_scene_passes() -> None:
    review = _review(
        "        a = Text('Title').to_edge(UP)\n"
        "        b = Text('Body').move_to(DOWN)\n"
        "        self.play(FadeIn(a), FadeIn(b))\n"
    )
    assert review is not None and review.passed, review and review.summary


@needs_manim
def test_overlap_and_off_frame_are_reported() -> None:
    review = _review(
        "        a = Text('Secant slope')\n"
        "        b = Text('Tangent').shift(RIGHT * 0.3)\n"
        "        c = Text('Far away').shift(RIGHT * 9)\n"
        "        line = Line(LEFT * 4, RIGHT * 4)\n"
        "        self.play(FadeIn(a), FadeIn(b), FadeIn(c), Create(line))\n"
    )
    assert review is not None and not review.passed
    joined = " ".join(review.issues)
    assert "overlaps text" in joined
    assert "cut off by the frame edge" in joined
    assert "cross the text" in joined


@needs_manim
def test_value_tracker_scene_does_not_break_the_probe() -> None:
    review = _review(
        "        t = ValueTracker(1)\n"
        "        n = always_redraw(lambda: DecimalNumber(t.get_value()).to_edge(UP))\n"
        "        self.add(n)\n"
        "        self.play(t.animate.set_value(3))\n"
    )
    assert review is not None and review.passed, review and review.summary


@needs_manim
def test_text_shared_with_a_group_is_not_compared_with_itself() -> None:
    """A mobject that is both in ``scene.mobjects`` and inside a VGroup is one object.

    2026-12-10: the probe walked ``scene.mobjects`` recursively without tracking
    identity, so every equation that the lesson template added to the scene and
    then parked in ``stack`` (``stack.add(eq)``) was collected twice and reported
    as "text X overlaps text X". That phantom collision sent the shipped template
    through three repair rounds — 134 s of probe + LLM repair per animation —
    before the renderer drew the scene anyway (the repaired code still carried
    the same four "problems").
    """
    review = _review(
        "        eq = Text('a + b = c')\n"
        "        self.play(FadeIn(eq))\n"
        "        stack = VGroup(eq)\n"
        "        self.play(stack.animate.shift(UP * 0.7))\n"
    )
    assert review is not None, "probe did not run"
    assert review.passed, review.summary


@needs_manim
def test_lesson_template_passes_the_probe() -> None:
    """The deterministic template must clear the pre-render layout check.

    It is the default code path for 动画解题 (``design.steps`` filled → template).
    When it fails the probe, the pipeline spends minutes repairing a scene that
    is already correct, and the repair model rewrites the layout (drift).
    """
    from deeptutor.agents.math_animator.models import AnimationStep, SceneDesign
    from deeptutor.agents.math_animator.scene_template import build_scene_code_from_design

    design = SceneDesign(
        title="磁感应强度方向辨析",
        steps=[
            AnimationStep(headline="B方向的规定", formula="B || F_N", note="小磁针N极指向B"),
            AnimationStep(headline="S极受力反向", formula="F_S = -F_N", note="与B相反，排除A"),
            AnimationStep(headline="安培力", formula="F_A ⊥ B", note="垂直B，排除C"),
            AnimationStep(headline="洛伦兹力", formula="F_L ⊥ B", note="垂直B，确认B"),
            AnimationStep(headline="速度", formula="v 不一定垂直 B", note="排除D"),
        ],
    )
    review = asyncio.run(geometry_review(build_scene_code_from_design(design)))
    assert review is not None, "probe did not run"
    assert review.passed, review.summary
