"""Join independent media work for one approved draft, draining siblings on failure."""
import asyncio


async def prepare_media(speech, runtime, pictures):
    tasks = [asyncio.ensure_future(c) for c in (speech, runtime, pictures)]
    try:
        clips, _, diagnostics = await asyncio.gather(*tasks)
        return clips, diagnostics
    finally:
        # Runtime belongs to the outer retry loop. Do not cancel it on a media error.
        for task in (tasks[0], tasks[2]):
            if not task.done():
                task.cancel()
        await asyncio.gather(tasks[0], tasks[2], return_exceptions=True)
