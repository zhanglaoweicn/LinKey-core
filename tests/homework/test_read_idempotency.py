"""request_id idempotency on /homework/read and /homework/read-job."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import homework as homework_router
from deeptutor.services import idempotency


@pytest.fixture(autouse=True)
def _clean_cache():
    idempotency.clear()
    yield
    idempotency.clear()


def _client(monkeypatch, tmp_path) -> TestClient:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    jobs = tmp_path / "read_jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(homework_router, "_read_job_dir", lambda: jobs)
    monkeypatch.setattr(
        homework_router,
        "_image_url_from_base64",
        lambda raw: ("data:image/jpeg;base64,AAAA", None),
    )
    monkeypatch.setattr(homework_router, "_run_read_job", lambda ws, image_url, kwargs: None)
    app = FastAPI()
    app.include_router(homework_router.router, prefix="/api")
    return TestClient(app)


def test_read_job_request_id_returns_same_job(monkeypatch, tmp_path) -> None:
    client = _client(monkeypatch, tmp_path)
    form = {"image_base64": "AAAA", "child_id": "kid-1", "request_id": "req-read-1"}
    first = client.post("/api/homework/read-job", data=form).json()
    second = client.post("/api/homework/read-job", data=form).json()
    assert first["ok"] is True and first["job_id"]
    assert second["ok"] is True and second["job_id"] == first["job_id"]

    # Different request id creates a fresh job.
    third = client.post(
        "/api/homework/read-job",
        data={**form, "request_id": "req-read-2"},
    ).json()
    assert third["ok"] is True and third["job_id"] != first["job_id"]

    # Same request id from another child is isolated.
    other = client.post(
        "/api/homework/read-job",
        data={**form, "child_id": "kid-2"},
    ).json()
    assert other["ok"] is True and other["job_id"] != first["job_id"]


def test_read_job_retry_after_result_returns_same_job(monkeypatch, tmp_path) -> None:
    client = _client(monkeypatch, tmp_path)
    form = {"image_base64": "AAAA", "child_id": "kid-1", "request_id": "req-ready"}
    first = client.post("/api/homework/read-job", data=form).json()
    assert first["ok"] is True
    # Simulate the job finishing before the client retries.
    ws = tmp_path / "read_jobs" / first["job_id"]
    (ws / "status.json").write_text('{"status":"done","stage":"","error":""}', encoding="utf-8")
    (ws / "result.json").write_text('{"ok":true,"problems":[]}', encoding="utf-8")
    retried = client.post("/api/homework/read-job", data=form).json()
    assert retried["job_id"] == first["job_id"]
    polled = client.get(f"/api/homework/read-job/{retried['job_id']}").json()
    assert polled["status"] == "done" and polled["ok"] is True


def test_sync_read_request_id_dedupes_llm_call(monkeypatch, tmp_path) -> None:
    client = _client(monkeypatch, tmp_path)
    calls: list[dict] = []

    async def fake_read(image_url, **kwargs):
        calls.append(kwargs)
        return {"ok": True, "problems": [], "call": len(calls)}

    monkeypatch.setattr(homework_router, "_do_read", fake_read)
    form = {"image_base64": "AAAA", "child_id": "kid-1", "request_id": "req-sync-1"}
    first = client.post("/api/homework/read", data=form).json()
    second = client.post("/api/homework/read", data=form).json()
    assert first == second and len(calls) == 1

    third = client.post("/api/homework/read", data={**form, "request_id": "req-sync-2"}).json()
    assert third["call"] == 2 and len(calls) == 2
