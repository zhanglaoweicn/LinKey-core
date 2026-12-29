import pytest

from deeptutor.agents.visualize.utils import validate_visualization

VALID_MINDMAP = """mindmap
  root((Cell biology))
    Organelles
      Mitochondria
    Transport
"""


def test_mindmap_validation_accepts_hierarchical_root() -> None:
    ok, error = validate_visualization(VALID_MINDMAP, "mindmap")

    assert ok is True, error
    assert error == ""


def test_mindmap_validation_rejects_wrong_keyword() -> None:
    ok, error = validate_visualization("graph TD\n  A-->B", "mindmap")

    assert ok is False
    assert "start with the `mindmap` keyword" in error


def test_mindmap_validation_requires_exact_keyword_case() -> None:
    ok, error = validate_visualization(
        "Mindmap\n  Root\n    Child",
        "mindmap",
    )

    assert ok is False
    assert "start with the `mindmap` keyword" in error


def test_mindmap_validation_rejects_multiple_roots() -> None:
    ok, error = validate_visualization(
        "mindmap\n  Root A\n    Child\n  Root B\n    Child",
        "mindmap",
    )

    assert ok is False
    assert "exactly one non-empty root" in error


def test_mindmap_validation_rejects_root_without_children() -> None:
    ok, error = validate_visualization("mindmap\n  Root only", "mindmap")

    assert ok is False
    assert "at least one child branch" in error


def test_mindmap_validation_rejects_markdown_fence() -> None:
    ok, error = validate_visualization(f"```mermaid\n{VALID_MINDMAP}```", "mindmap")

    assert ok is False
    assert "without a Markdown fence" in error


@pytest.mark.parametrize("code", ["mindmap", "mindmap\n  %% no nodes", "mindmap\n\n"])
def test_mindmap_validation_rejects_missing_root(code: str) -> None:
    ok, error = validate_visualization(code, "mindmap")
    assert ok is False
    assert "exactly one non-empty root" in error


def test_mindmap_validation_rejects_child_before_root() -> None:
    ok, error = validate_visualization("mindmap\n    Early child\n  Root\n    Child", "mindmap")
    assert ok is False
    assert "exactly one non-empty root" in error


# --- Math content: prose smuggled into math mode -------------------------
#
# KaTeX drops every space inside $...$, so a sentence placed there reaches the
# screen as one unreadable run ("issymmetricabout0"). That shipped in a real
# figure, so it is now a validation failure rather than a style note.


def _html(body: str) -> str:
    return (
        "<!DOCTYPE html><html><head><title>t</title></head>"
        f"<body><p>{body}</p></body></html>"
    )


def test_math_prose_inside_math_mode_is_rejected() -> None:
    ok, error = validate_visualization(
        _html(r"$D = (-\infty, 0) \cup (0, +\infty) is symmetric about 0$"),
        "html",
    )

    assert ok is False
    assert "Math mode contains prose" in error
    assert "issymmetricabout0" in error.replace(" ", "")


def test_math_prose_inside_text_wrapper_is_allowed() -> None:
    ok, error = validate_visualization(
        _html(r"$D = (-\infty, 0) \cup (0, +\infty)\ \text{is symmetric about } 0$"),
        "html",
    )

    assert ok is True, error


def test_clean_formula_passes() -> None:
    ok, error = validate_visualization(
        _html(r"Given $y=(2^x+2^{-x})\cdot\ln|x|$, the domain is $x \neq 0$."),
        "html",
    )

    assert ok is True, error


def test_prose_outside_math_mode_passes() -> None:
    ok, error = validate_visualization(
        _html(r"$x \neq 0$. The domain is symmetric about 0."),
        "html",
    )

    assert ok is True, error


def test_two_word_variable_run_is_not_treated_as_prose() -> None:
    ok, error = validate_visualization(_html(r"$\sin x$ and $\cos x$"), "html")
    assert ok is True, error


# --- Function graphs must be sampled, not hand-drawn ---------------------


def test_function_graph_requires_canvas() -> None:
    ok, error = validate_visualization(
        _html('<svg viewBox="0 0 10 10"><path d="M0 5 Q5 0 10 5"/></svg>'),
        "html",
        "function-graph",
    )

    assert ok is False
    assert "must draw on a <canvas>" in error


def test_function_graph_requires_context_and_evaluation() -> None:
    ok, error = validate_visualization(
        _html('<canvas id="c"></canvas><script>const c=1;</script>'),
        "html",
        "function-graph",
    )
    assert ok is False
    assert "getContext('2d')" in error

    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>const x=document.getElementById("c")'
            '.getContext("2d");x.moveTo(0,0);x.lineTo(1,1);</script>'
        ),
        "html",
        "function-graph",
    )
    assert ok is False
    assert "never evaluates f(x)" in error


def test_function_graph_with_sampled_curve_passes() -> None:
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>'
            'const g=document.getElementById("c").getContext("2d");'
            "function f(x){return (Math.pow(2,x)+Math.pow(2,-x))*Math.log(Math.abs(x));}"
            "for(let i=0;i<600;i++){const x=-3+i/100;const y=f(x);"
            "if(!Number.isFinite(y))continue;g.lineTo(x,y);}</script>"
        ),
        "html",
        "function-graph",
    )
    assert ok is True, error


# --- Math content: prose smuggled into math mode -------------------------
#
# KaTeX drops every space inside $...$, so a sentence placed there reaches the
# screen as one unreadable run ("issymmetricabout0"). That shipped in a real
# figure, so it is now a validation failure rather than a style note.


def _html(body: str) -> str:
    return (
        "<!DOCTYPE html><html><head><title>t</title></head>"
        f"<body><p>{body}</p></body></html>"
    )


def test_math_prose_inside_math_mode_is_rejected() -> None:
    ok, error = validate_visualization(
        _html(r"$D = (-\infty, 0) \cup (0, +\infty) is symmetric about 0$"),
        "html",
    )

    assert ok is False
    assert "Math mode contains prose" in error
    assert "issymmetricabout0" in error.replace(" ", "")


def test_math_prose_inside_text_wrapper_is_allowed() -> None:
    ok, error = validate_visualization(
        _html(r"$D = (-\infty, 0) \cup (0, +\infty)\ \text{is symmetric about } 0$"),
        "html",
    )

    assert ok is True, error


def test_clean_formula_passes() -> None:
    ok, error = validate_visualization(
        _html(r"Given $y=(2^x+2^{-x})\cdot\ln|x|$, the domain is $x \neq 0$."),
        "html",
    )

    assert ok is True, error


def test_prose_outside_math_mode_passes() -> None:
    ok, error = validate_visualization(
        _html(r"$x \neq 0$. The domain is symmetric about 0."),
        "html",
    )

    assert ok is True, error


def test_two_word_variable_run_is_not_treated_as_prose() -> None:
    ok, error = validate_visualization(_html(r"$\sin x$ and $\cos x$"), "html")
    assert ok is True, error


# --- Function graphs must be sampled, not hand-drawn ---------------------


def test_function_graph_requires_canvas() -> None:
    ok, error = validate_visualization(
        _html('<svg viewBox="0 0 10 10"><path d="M0 5 Q5 0 10 5"/></svg>'),
        "html",
        "function-graph",
    )

    assert ok is False
    assert "must draw on a <canvas>" in error


def test_function_graph_requires_context_and_evaluation() -> None:
    ok, error = validate_visualization(
        _html('<canvas id="c"></canvas><script>const c=1;</script>'),
        "html",
        "function-graph",
    )
    assert ok is False
    assert "getContext('2d')" in error

    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>const x=document.getElementById("c")'
            '.getContext("2d");x.moveTo(0,0);x.lineTo(1,1);</script>'
        ),
        "html",
        "function-graph",
    )
    assert ok is False
    assert "never evaluates f(x)" in error


def test_function_graph_with_sampled_curve_passes() -> None:
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>'
            'const g=document.getElementById("c").getContext("2d");'
            "function f(x){return (Math.pow(2,x)+Math.pow(2,-x))*Math.log(Math.abs(x));}"
            "for(let i=0;i<600;i++){const x=-3+i/100;const y=f(x);"
            "if(!Number.isFinite(y))continue;g.lineTo(x,y);}</script>"
        ),
        "html",
        "function-graph",
    )
    assert ok is True, error


def test_chat_html_bridges_asymptote_without_genre() -> None:
    """The chat pipeline submits html with no genre; the guard still fires."""
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>'
            'const g=document.getElementById("c").getContext("2d");'
            "for(let i=0;i<200;i++){const x=-2+i/50;"
            "g.lineTo(x,Math.tan(x));}</script>"
        ),
        "html",
    )
    assert ok is False
    assert "Number.isFinite" in error


def test_chat_html_hand_drawn_svg_curve_rejected() -> None:
    ok, error = validate_visualization(
        _html(
            '<svg viewBox="0 0 100 100"><path d="M0 50 C20 10 40 90 60 50"/></svg>'
            "<script>const f=(x)=>Math.log(x);</script>"
        ),
        "html",
    )
    assert ok is False
    assert "hand-placed SVG paths" in error


def test_chat_html_continuous_function_not_blocked() -> None:
    """No asymptote-prone call → the guard stays quiet."""
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>'
            'const g=document.getElementById("c").getContext("2d");'
            "for(let i=0;i<200;i++){const x=-2+i/50;g.lineTo(x,Math.sin(x));}</script>"
        ),
        "html",
    )
    assert ok is True, error


def test_chat_html_hand_drawn_continuous_graph_is_rejected() -> None:
    """Genre-less chat payload drawing y=2^x by hand used to pass unnoticed.

    The asymptote gate only reacts to tan/log, so a continuous hand-placed
    SVG curve had no deterministic check at all before genre sniffing.
    """
    ok, error = validate_visualization(
        _html(
            '<svg viewBox="0 0 100 100"><path d="M0 50 C20 10 40 90 60 50"/></svg>'
            "<script>const f=(x)=>Math.pow(2,x);</script>"
        ),
        "html",
    )
    assert ok is False
    assert "must draw on a <canvas>" in error


def test_chat_html_decorative_canvas_does_not_bypass_the_gate() -> None:
    """An empty <canvas> is not a sampled graph."""
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas>'
            '<svg viewBox="0 0 100 100"><path d="M0 50 C20 10 40 90 60 50"/></svg>'
            "<script>const f=(x)=>Math.pow(2,x);</script>"
        ),
        "html",
    )
    assert ok is False
    assert "must draw on a <canvas>" in error or "getContext" in error


def test_chat_html_plain_illustration_is_not_mistaken_for_a_graph() -> None:
    """A decorative <path> with no function clue stays renderable."""
    ok, error = validate_visualization(
        _html('<svg viewBox="0 0 100 100"><path d="M0 0 L10 10 L20 0"/></svg>'),
        "html",
    )
    assert ok is True, error


def test_chat_html_sampled_canvas_graph_still_passes() -> None:
    ok, error = validate_visualization(
        _html(
            '<canvas id="c"></canvas><script>'
            'const g=document.getElementById("c").getContext("2d");'
            "function f(x){return Math.pow(2,x);}"
            "for(let i=0;i<400;i++){const x=-3+i/100;const y=f(x);"
            "if(!Number.isFinite(y))continue;g.lineTo(x,y);}</script>"
        ),
        "html",
    )
    assert ok is True, error


# --- Static SVG layout audit -------------------------------------------------


def _svg(body: str, view_box: str = "0 0 100 100") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}">'
        f"{body}</svg>"
    )


def test_svg_layout_accepts_well_spaced_labels() -> None:
    ok, error = validate_visualization(
        _svg(
            '<text class="t" x="10" y="20">A</text>'
            '<text class="t" x="40" y="20">B</text>'
            '<rect x="5" y="30" width="60" height="20" class="box" />'
        ),
        "svg",
    )
    assert ok is True, error


def test_svg_layout_rejects_clipped_label() -> None:
    ok, error = validate_visualization(
        _svg('<text class="t" x="93" y="20">overflowing label</text><rect x="0" y="0" width="10" height="10" />'),
        "svg",
    )
    assert ok is False
    assert "falls outside viewBox" in error


def test_svg_layout_rejects_overlapping_labels() -> None:
    ok, error = validate_visualization(
        _svg(
            '<text class="t" x="10" y="20">First label</text>'
            '<text class="t" x="16" y="22">Second label</text>'
            '<rect x="0" y="40" width="10" height="10" />'
        ),
        "svg",
    )
    assert ok is False
    assert "overlap" in error


def test_svg_layout_rejects_translated_text_outside_viewbox() -> None:
    ok, error = validate_visualization(
        _svg('<g transform="translate(90 0)"><text x="20" y="20">moved</text></g>'),
        "svg",
    )
    assert not ok and "outside viewBox" in error


def test_svg_layout_skips_rotation_but_sees_its_shapes() -> None:
    ok, error = validate_visualization(
        _svg(
            '<g transform="rotate(30)">'
            '<text class="t" x="20" y="20">moved</text>'
            '<rect x="0" y="0" width="5" height="5" />'
            "</g>"
        ),
        "svg",
    )
    assert ok is True, error


def test_svg_layout_rejects_svg_with_no_visible_content() -> None:
    ok, error = validate_visualization(_svg("<defs><path d=\"M0 0h10\" /></defs>"), "svg")
    assert ok is False
    assert "no visible shapes" in error
