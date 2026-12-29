import unittest
from unittest.mock import patch
from deeptutor.services.page_read_cache import PageCache


class PageCacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = PageCache(limit=2, ttl=30)
        self.owner = ("home", "workspace", "child")
        self.result = {"ok":True, "problems":[{"question_text":"原题"}]}
        self.settings = ["小学", "科学", "", None, "vision", "", "model"]
        self.ticket, _ = self.cache.lookup(self.owner, "photo", self.settings)
        self.cache.store(self.ticket, self.result)

    def test_isolation(self):
        for i in range(3):
            owner = list(self.owner)
            owner[i] += "2"
            self.assertIsNone(self.cache.lookup(tuple(owner),"photo",self.settings)[1])
        for i in range(len(self.settings)):
            settings = self.settings.copy()
            settings[i] = "other"
            self.assertIsNone(self.cache.lookup(self.owner,"photo",settings)[1])
        self.assertIsNone(self.cache.lookup(self.owner,"different",self.settings)[1])

    def test_refresh_copy_and_failure(self):
        self.result["problems"][0]["question_text"]="edited"
        _, hit = self.cache.lookup(self.owner, "photo", self.settings)
        self.assertEqual(hit["problems"][0]["question_text"], "原题")
        hit["problems"].clear()
        ticket, hit = self.cache.lookup(self.owner, "photo", self.settings, refresh=True)
        self.assertIsNone(hit)
        self.cache.store(ticket, {"ok":False})
        self.cache.store(ticket, {"ok":True,"problems":[]})
        self.assertTrue(self.cache.lookup(self.owner, "photo", self.settings)[1]["problems"])
        self.cache.store(ticket, self.result)
        self.assertEqual(self.cache.lookup(self.owner,"photo",self.settings)[1],self.result)

    def test_clear_and_expiry(self):
        other=("home","workspace","b")
        self.cache.store(self.cache.lookup(other,"photo",[])[0],self.result)
        self.assertEqual(self.cache.manage(self.owner,True)["pages"],0)
        self.cache.store(self.ticket,self.result)
        self.assertEqual(self.cache.manage(self.owner)["pages"],0)
        self.assertEqual(self.cache.manage(other)["pages"],1)
        with patch("deeptutor.services.page_read_cache.monotonic",return_value=float("inf")):
            self.assertEqual(self.cache.manage(other)["pages"],0)

    def test_limit(self):
        for i in range(5):
            self.cache.store(self.cache.lookup(self.owner,str(i),[])[0],self.result)
        self.assertEqual(self.cache.manage(self.owner)["pages"],2)
        self.assertIsNone(self.cache.lookup(self.owner,"photo",self.settings)[1])
        small=PageCache(budget=4)
        small.store(small.lookup(self.owner,"photo",[])[0],self.result)
        self.assertEqual(small.manage(self.owner)["bytes"],0)
