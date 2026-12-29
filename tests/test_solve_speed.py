import asyncio, unittest, time
from deeptutor.services.quick_rect import solve
from deeptutor.agents.video_lesson.parallel_media import prepare_media


class TestDrawing(unittest.TestCase):
    def test_answers(self):
        for a in range(1, 50):
            for b in range(1, a+1):
                if a > 5*b:
                    continue
                for kind, answer in [('面积',f'{a*b}平方厘米'),('周长',f'{2*(a+b)}厘米')]:
                    html, msg = solve(f'一个长方形长{a}cm，宽{b}cm，求{kind}。')
                    self.assertIn(answer, msg)
                    self.assertIn(answer, html)

    def test_fallback(self):
        for text in ['长方形长8米，宽4厘米，求面积','长方形长8米，宽4米，挖掉一个角求面积',
                     '长方形长8米，宽4米，求面积和周长','长方形长1 0米，宽4米，求面积',
                     '长方形长8米，宽0米，求面积','长方形长8米，宽4米，求面积<script>',
                     '长方形长8米，宽4米，求面积。不要给答案','长方形长8米，宽4米，求面积？\n还有另一题']:
            self.assertIsNone(solve(text))


class TestParallel(unittest.IsolatedAsyncioTestCase):
    async def test_overlap(self):
        a,b=asyncio.Event(),asyncio.Event()
        async def job(own,peer,name):
            own.set()
            await peer.wait()
            return name
        result=await asyncio.wait_for(prepare_media(job(a,b,1),asyncio.sleep(0),job(b,a,2)),1)
        self.assertEqual(result,(1,2))

    async def test_failure(self):
        stop=asyncio.Event()
        async def fail():
            await asyncio.sleep(0)
            raise ValueError("fake")
        async def slow():
            try: await asyncio.sleep(10)
            finally: stop.set()
        with self.assertRaises(ValueError):
            await prepare_media(slow(),asyncio.sleep(0),fail())
        self.assertTrue(stop.is_set())

    async def test_cancel(self):
        async def work():await asyncio.sleep(10)
        tasks=[asyncio.create_task(work()) for _ in range(3)]
        t=asyncio.create_task(prepare_media(*tasks))
        await asyncio.sleep(0)
        t.cancel()
        with self.assertRaises(asyncio.CancelledError):await t
        self.assertTrue(all(job.done() for job in tasks))


if __name__ == '__main__':
    unittest.main()
