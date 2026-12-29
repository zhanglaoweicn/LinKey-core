import unittest
from tempfile import TemporaryDirectory
from deeptutor.services.tutor_study.store import review_snapshot


class ReviewCacheTest(unittest.TestCase):
    def test_version_and_isolation(self):
        with TemporaryDirectory() as home:
            data = {"notes": [{"body": "数学"}], "prefs": {"style": "先做题"}}
            self.assertEqual(review_snapshot("a", 0, data, home)["version"], 1)
            self.assertIsNone(review_snapshot("b", home=home)["data"])
            self.assertTrue(review_snapshot("a", 0, {}, home)["conflict"])
            self.assertEqual(review_snapshot("a", home=home)["data"], data)
            self.assertEqual(review_snapshot("a", 1, data, home)["version"], 2)
            self.assertTrue(review_snapshot("a", 1, {}, home)["conflict"])
