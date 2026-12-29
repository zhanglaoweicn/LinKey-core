"""Per-request STT preview. Only the final result is a committed transcript."""
import asyncio
import json
from contextvars import ContextVar
from contextlib import suppress

_sink = ContextVar("voice_preview", default=None)


def preview(text):
    sink = _sink.get()
    if sink is not None and text:
        sink(text)


async def transcript_events(recognize):
    queue = asyncio.Queue(maxsize=1)

    def publish(text):
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(text)

    async def run():
        token = _sink.set(publish)
        try:
            return await recognize()
        finally:
            _sink.reset(token)
            await queue.put(None)

    task = asyncio.create_task(run())
    previous = None
    try:
        while True:
            value = await queue.get()
            if value is None:
                break
            if value != previous:
                yield json.dumps({"partial": value}, ensure_ascii=False) + "\n"
                previous = value
        try:
            final = await task
        except Exception:
            yield '{"error":"transcription failed"}\n'
        else:
            yield json.dumps({"done": True, "text": final}, ensure_ascii=False) + "\n"
    finally:
        if not task.done():
            task.cancel()
            if queue.full():
                queue.get_nowait()
        with suppress(asyncio.CancelledError, Exception):
            await task
