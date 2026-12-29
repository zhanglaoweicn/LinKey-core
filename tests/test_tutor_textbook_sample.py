import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from deeptutor.services.tutor_study.textbook import parse, sample


class TestTextbook(unittest.TestCase):
    def test_invalid_or_duplicate_output(self):
        self.assertEqual(parse('{"text":"invalid"}'), [])
        self.assertEqual(parse("no JSON"), [])
        self.assertEqual(parse('["三角形","三角形",null,12,"  面积 "]'), ["三角形","面积"])

    def test_sample(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "topic.md"
            path.write_text("几何" * 12000, encoding="utf8")
            self.assertEqual(len(sample(path)), 12000)
            path.write_text("短", encoding="utf8")
            with self.assertRaises(ValueError):
                sample(path)
