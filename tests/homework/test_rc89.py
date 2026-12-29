import asyncio
import json
from unittest.mock import patch

from deeptutor.api.routers import homework as h


async def test_waiters_share_completion_and_cancel_independently(tmp_path):
    ws = tmp_path / "task"
    ws.mkdir()
    h._read_job_write_status(ws, "running", "read")
    signal = h._ReadSignal()
    h._read_signals[ws] = signal
    with patch.object(h, "_read_job_dir", return_value=tmp_path):
        assert (await h.read_job_status("task"))["status"] == "running"
        assert (await h.read_job_status("task", 1))["status"] == "running"
        cancelled = asyncio.create_task(h.read_job_status("task", 3500))
        other = asyncio.create_task(h.read_job_status("task", 3500))
        await asyncio.sleep(.01)
        assert not other.done()
        cancelled.cancel()
        await asyncio.gather(cancelled, return_exceptions=True)
        assert not signal.cancelled()

        def publish(*args):
            (ws / "result.json").write_text(json.dumps({"ok":True,"problems":[{"id":"6"}]}))
            h._read_job_write_status(ws, "done")

        with patch.object(h, "_run_read_job", side_effect=publish):
            await asyncio.to_thread(h._read_with_signal, ws, "", {})
        item = await asyncio.wait_for(other, 1)
        assert item["status"] == "done" and item["problems"][0]["id"] == "6"
        assert ws not in h._read_signals
        assert (await h.read_job_status("task", 3500)) == item


async def test_terminal_failure_wakes_reader(tmp_path):
    ws = tmp_path / "error"
    ws.mkdir()
    h._read_signals[ws] = h._ReadSignal()
    with patch.object(h, "_read_job_dir", return_value=tmp_path):
        waiter = asyncio.create_task(h.read_job_status("error", 3500))
        await asyncio.sleep(.01)
        with patch.object(h,"_run_read_job",side_effect=lambda *_: h._read_job_write_status(ws,"error",error="failed")):
            await asyncio.to_thread(h._read_with_signal, ws, "", {})
        assert (await asyncio.wait_for(waiter,1))["error"] == "failed"
        assert ws not in h._read_signals
