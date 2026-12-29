import unittest
from types import SimpleNamespace as Line
from deeptutor.agents.video_lesson.first_scene import preview_line


class TestFirstScene(unittest.TestCase):
    def test_uses_scene_order_not_narration_order(self):
        lines=[Line(id="b",text="答案是 8"),Line(id="a",text="先看两种情况。")]
        spec={"scenes":[{"voice":"a"},{"voice":"b"}]}
        self.assertEqual(preview_line(spec,lines),"先看两种情况。")
        self.assertFalse(preview_line(spec,lines+[lines[1]]))
        self.assertFalse(preview_line({"scenes":[{},{"voice":"a"}]},lines))

    def test_excludes_invalid_or_revealing_lines(self):
        for text in ["答案是 8","<iframe>", "所以选A","https://example.com",""]:
            self.assertFalse(preview_line({"scenes":[{"voice":"a"}]},[Line(id="a",text=text)]))
        self.assertFalse(preview_line({"scenes":[{"voice":"a","think":True}]},[Line(id="a",text="想一想")]))
        self.assertEqual(len(preview_line({"scenes":[{"voice":"a"}]},[Line(id="a",text="甲"*200)])),140)
