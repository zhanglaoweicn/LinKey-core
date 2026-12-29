"""Regression tests for crop boundaries and conservative automatic option recovery."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from deeptutor.api.routers import homework


class ChoiceRereadTest(unittest.TestCase):
    def replace(self, target, key, value):
        patcher = patch.object(target, key, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_d_uses_space_below_c_without_crossing_into_next_question(self):
        from deeptutor.agents.homework_reader import baidu_ocr
        self.replace(baidu_ocr, "resolve_reader_channel", lambda: "vision_llm")
        boxes = []
        def crop(image, box, *, margin):
            boxes.append((box, margin))
            return image, None
        self.replace(homework, "_crop_for_focus", crop)
        first = {"bbox": [0.14, 0.64, 0.7, 0.19], "options": dict(A="alpha", B="beta", C="gamma")}
        second = {"bbox": [0.14, 0.85, 0.7, 0.06]}
        agent = SimpleNamespace(read_single=AsyncMock(return_value={
            "ok": True, "problems": [{"options": dict(first["options"], D="delta")}],
        }))
        asyncio.run(homework._recheck_options(agent, "image", [first, second], "", ""))
        box, margin = boxes[0]
        assert 0.83 < box["y"] + box["h"] + margin <= 0.85001
        assert first["options"]["D"] == "delta"
        assert second == {"bbox": [0.14, 0.85, 0.7, 0.06]}


    def test_mismatched_or_missing_reread_does_not_invent_an_answer(self):
        from deeptutor.agents.homework_reader import baidu_ocr
        self.replace(baidu_ocr, "resolve_reader_channel", lambda: "vision_llm")
        self.replace(homework, "_crop_for_focus", lambda *a, **kw: ("image", None))
        q = {"bbox": [100, 100, 600, 100], "options": dict(A="alpha", B="beta", C="gamma")}
        agent = SimpleNamespace(read_single=AsyncMock(side_effect=[
            {"ok": True, "problems": [{"options": dict(A="other", B="beta", C="gamma", D="extra")}]},
            TimeoutError(),
        ]))
        for _ in range(2):
            asyncio.run(homework._recheck_options(agent, "image", [q], "", ""))
            assert "D" not in q["options"]


if __name__ == "__main__":
    unittest.main()
