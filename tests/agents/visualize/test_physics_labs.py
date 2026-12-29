import asyncio

import pytest

from deeptutor.agents.visualize.capability import VisualizeCapability, VISUALIZATION_RESULT_KEY
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.physics_labs import identify, TOPICS


@pytest.mark.parametrize("topic", TOPICS)
def test_auto_lab(topic, monkeypatch):
    async def fail(*args, **kwargs):
        pytest.fail("unexpected model call")
    monkeypatch.setattr("deeptutor.agents.chat.agentic_pipeline.AgenticChatPipeline.run", fail)
    title = TOPICS[topic][0]
    ctx = UnifiedContext(user_message="画图讲" + title + "实验", language="zh",
                         active_capability="visualize", config_overrides={"render_mode":"auto"})
    asyncio.run(VisualizeCapability().run(ctx, StreamBus()))
    result = ctx.metadata[VISUALIZATION_RESULT_KEY]
    assert result["render_type"] == "html"
    assert title in result["payload"]["data"]


@pytest.mark.parametrize("question", ["杠杆平衡，左臂3cm", "滑轮组", "电路短路", "并联电路电压为12V", "非理想动滑轮"])
def test_custom_problem_keeps_normal_pipeline(question):
    assert identify(question) is None


@pytest.mark.parametrize("question", ["动滑轮实验", "演示并联电路"])
def test_alternate_mode(question):
    assert identify(question)[1]
