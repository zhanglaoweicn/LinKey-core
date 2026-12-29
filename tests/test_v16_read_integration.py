import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from deeptutor.api.routers import homework as h
from deeptutor.services.page_read_cache import PageCache


class ReadReuse(unittest.IsolatedAsyncioTestCase):
    async def test_new_paper_and_forced_refresh(self):
        photo = "data:image/png;base64,AAAA"
        corrected = "data:image/png;base64,BBBB"
        def response(*args, **kwargs):
            return {"ok": True, "problems":[{"id":"1","question_text":"计算 25 + 36 的结果是多少？",
                    "bbox":[30,20,600,210]}], "image":{"space":"corrected","url":corrected}}
        agent = SimpleNamespace(process=AsyncMock(side_effect=response),split_page=AsyncMock(return_value={"ok":False}))
        async def run(sid, refresh=False):
            return await h._do_read(photo,grade_band="junior",child_id="demo",session_id=sid,refresh=refresh)
        with patch.object(h,"_PAGE_CACHE",PageCache()), patch.object(h,"_build_reader_agent",return_value=agent), \
             patch.object(h,"_archive_session_read",return_value=None) as archive, \
             patch.object(h,"_annotate_figure_boxes"),patch.object(h,"_ocr_repair_problems"), \
             patch.object(h,"_fill_missing_qnos",new=AsyncMock(return_value=response()["problems"])):
            self.assertTrue((await run("one"))["ok"])
            second=await run("two")
            self.assertTrue(second.get("cached"))
            self.assertEqual(agent.process.await_count,1)
            self.assertEqual(archive.call_args.args[0],"two")
            self.assertEqual(archive.call_args.args[4],corrected)
            await run("two",True)
            self.assertEqual(agent.process.await_count,2)
            self.assertEqual((await h.manage_read_cache({"child_id":"demo"}))["pages"],1)
            self.assertEqual((await h.manage_read_cache({"child_id":"demo","clear":True}))["pages"],0)
            await run("three")
            self.assertEqual(agent.process.await_count,3)
