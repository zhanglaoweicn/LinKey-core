from unittest.mock import AsyncMock, Mock, patch
import pytest
from deeptutor.agents.homework_reader.homework_reader_agent import HomeworkReaderAgent


@pytest.mark.parametrize("bad", ["", None, '{"problems":[{"question_text":"private"},', "<think>private"])
@pytest.mark.parametrize("recover", [True, False])
async def test_read_repair_budget_and_privacy(bad, recover):
    agent = object.__new__(HomeworkReaderAgent)
    agent._vision_gate = Mock(return_value=None)
    agent._prompt = "read"
    agent.vision_max_tokens = 32000
    agent.logger = Mock()
    good = '{"problems":[{"question_text":"1. 12+13=?"}]}'
    agent._call_vision_llm = AsyncMock(side_effect=[bad, good if recover else bad])
    with patch("deeptutor.agents.homework_reader.vision_pipeline.resolve_entry_channel", return_value="legacy"), \
         patch("deeptutor.agents.homework_reader.grid_anchoring.draw_anchor_grid", return_value="photo"):
        result = await agent.process("photo")
    assert bool(result.get("problems")) is recover
    assert agent._call_vision_llm.await_count == 2
    assert "分栏" in agent._call_vision_llm.await_args.args[0]
    assert "private" not in str(agent.logger.mock_calls)
