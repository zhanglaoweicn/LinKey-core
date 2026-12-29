import asyncio
import pytest

from deeptutor.services.incline_lab import from_question, for_board
from deeptutor.agents.visualize.capability import VisualizeCapability, VISUALIZATION_RESULT_KEY
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.stream_bus import StreamBus

QUESTION = "画出质量为2kg的物块在倾角为30°的固定光滑斜面上的受力图，取g=10m/s²"


ROUGH = "画出2kg物块在倾角为20°的固定粗糙斜面上从静止释放的受力图，静摩擦系数为0.5，动摩擦系数为0.3，取g=10m/s²"


@pytest.mark.parametrize("question", [QUESTION, ROUGH])
def test_local_lab(monkeypatch, question):
    async def fail(*args, **kwargs):
        pytest.fail("unexpected model call")
    monkeypatch.setattr("deeptutor.agents.chat.agentic_pipeline.AgenticChatPipeline.run", fail)
    ctx = UnifiedContext(user_message=question, language="zh", active_capability="visualize",
                         config_overrides={"render_mode":"auto"})
    asyncio.run(VisualizeCapability().run(ctx, StreamBus()))
    result = ctx.metadata[VISUALIZATION_RESULT_KEY]
    assert result["render_type"] == "html"
    expected = "[30.0, 2.0, 10.0, false]" if question == QUESTION else "[20.0, 2.0, 10.0, false, 0.5, 0.3]"
    assert expected in result["payload"]["data"]
    assert "斜面" in result["presentation"]["title"]


@pytest.mark.parametrize("question", [
    "画斜面上的物体受力图", "粗糙斜面上的物块受力分析",
    "光滑斜面上有水平拉力，画受力图", "画光滑斜面上物体受力图，倾角为130°",
    "光滑斜面上物块受力分析，摩擦系数为0.2", "光滑斜面上物体受力分析，求速度",
    "光滑斜面上的物体受力分析，质量为1g", "光滑斜面上物块受力分析，倾角为三十度",
])
def test_composite_or_unsupported(question):
    assert not from_question(question)


def test_board():
    block = {"surface":{"type":"incline","angle":45},
             "forces":[{"dir":"normal"},{"dir":"down"}]}
    assert "[45, 2.0, 10.0, true]" in for_board(block, "光滑斜面 2 kg g=10")
    assert not for_board(block,"斜面")
    block["forces"].append({"dir":"alongUp"})
    assert not for_board(block,"光滑斜面")


def test_rough_board_and_fallback():
    block = {"surface":{"type":"incline","angle":20},
             "forces":[{"dir":"normal"},{"dir":"down"},{"dir":"alongUp"}]}
    assert "[20, 2.0, 10.0, true, 0.5, 0.3]" in for_board(block, ROUGH + ' 静摩擦力恰好平衡这个分量。')
    for question in (ROUGH.replace("0.3","0.6"), ROUGH.replace("从静止",""),
                     ROUGH.replace("静摩擦系数为0.5，",""), ROUGH + "有拉力"):
        assert not from_question(question)
        assert not for_board(block, question)
    block["forces"].pop()
    assert not for_board(block, ROUGH)
