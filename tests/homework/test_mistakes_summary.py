"""错题本聚合端点（阶段 A）：按结构卡/知识点归并。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _client(tmp_path, monkeypatch) -> TestClient:
    from fastapi import FastAPI

    # 隔离：store 走 DEEPTUTOR_HOME 下的 mistakes/mistakes.json
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    app = FastAPI()
    app.include_router(homework_router.router, prefix="/api")
    return TestClient(app)


from deeptutor.api.routers import homework as homework_router  # noqa: E402


def test_summary_groups_by_structure(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    for text in ("抛物线焦点弦 1", "抛物线焦点弦 2", "抛物线焦点弦 3"):
        r = client.post("/api/homework/dock-save", json={"question_text": text, "subject": "math"})
        assert r.json()["ok"] is True
    r = client.get("/api/homework/mistakes/summary?child_id=default")
    data = r.json()
    assert data["ok"] is True
    assert data["total"] == 3
    top = data["groups"][0]
    assert top["count"] == 3
    assert top["subjects"] == ["math"]


def test_summary_marks_needs_review(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    client.post("/api/homework/dock-save", json={"question_text": "自报错题", "subject": "chinese"})
    r = client.get("/api/homework/mistakes/summary")
    g = r.json()["groups"][0]
    assert g["needs_review"] >= 1
