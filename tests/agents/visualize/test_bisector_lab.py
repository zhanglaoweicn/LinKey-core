import asyncio
import pytest

from deeptutor.services.bisector_lab import from_question, for_board
from deeptutor.agents.visualize.capability import VisualizeCapability, VISUALIZATION_RESULT_KEY
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.stream_bus import StreamBus


@pytest.mark.parametrize("text,answer", [
    ("A(2,-3)、B(0,5)", "x − 4y + 3 = 0"),
    ("B(5,3)，A(1,3)", "x − 3 = 0"),
    ("A（0，−1）B（0，1）", "y = 0"),
    ("A(0,0) B(1,0)", "2x − 1 = 0"),
])
def test_equation(text, answer):
    assert answer in from_question("已知"+text+"，求线段AB的垂直平分线方程")


def test_no_partial_question_or_degenerate_segment():
    for s in ("A(1,2) B(1,2)", "A(0,0) B(1,1)与直线的交点", "A(1,2) B(3,4)求面积",
              "A(0,1) B(2,3) <script>", "A(3,4) B(1,3) C(2,4)"):
        assert not from_question("求中垂线"+s)
    assert not for_board("中垂线", "变式练习", {"type":"geometry"})


def test_canvas_uses_local_template(monkeypatch):
    async def fail(*args, **kwargs):
        pytest.fail("unexpected model call")
    monkeypatch.setattr("deeptutor.agents.chat.agentic_pipeline.AgenticChatPipeline.run", fail)
    ctx = UnifiedContext(user_message="已知 A(2,-3)、B(0,5)，求线段 AB 的垂直平分线方程",
                         config_overrides={"render_mode":"auto"}, active_capability="visualize", language="zh")
    asyncio.run(VisualizeCapability().run(ctx, StreamBus()))
    result = ctx.metadata[VISUALIZATION_RESULT_KEY]
    assert result["render_type"] == "html"
    assert "x − 4y + 3 = 0" in result["payload"]["data"]
