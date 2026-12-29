"""API smoke tests for /api/tutor/* student-shell endpoints."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.services.mistakes import Mistake, MistakeStore


def _client(tmp_path, monkeypatch) -> TestClient:
    from deeptutor.api.routers import tutor_study

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    app = FastAPI()
    app.include_router(tutor_study.router, prefix="/api")
    return TestClient(app)


def test_practice_and_plan_endpoints(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post(
        "/api/tutor/practice/bank",
        json={
            "child_id": "kid1",
            "question": "1+1=?",
            "correct_answer": "2",
            "subject": "math",
            "kp_ids": ["math-add-001"],
        },
    )
    assert r.status_code == 200
    entry_id = r.json()["entry"]["id"]

    r = client.get("/api/tutor/practice/queue", params={"child_id": "kid1"})
    assert r.status_code == 200 and len(r.json()["queue"]) == 1

    r = client.post(
        f"/api/tutor/practice/bank/{entry_id}/answer",
        json={"child_id": "kid1", "answer": "2"},
    )
    assert r.status_code == 200 and r.json()["correct"] is True

    r = client.get("/api/tutor/practice/overview", params={"child_id": "kid1"})
    assert r.status_code == 200 and r.json()["stats"]["total"] == 1

    r = client.post("/api/tutor/plans/generate", json={"child_id": "kid1", "goal": "补基础", "subject": "math"})
    assert r.status_code == 200
    plan_id = r.json()["plan"]["id"]
    assert r.json()["plan"]["objectives"]

    r = client.get("/api/tutor/plans/next", params={"child_id": "kid1", "plan_id": plan_id})
    assert r.status_code == 200 and r.json()["next"] is not None

    r = client.get("/api/tutor/today", params={"child_id": "kid1"})
    assert r.status_code == 200 and r.json()["ok"] is True

    r = client.get("/api/tutor/profile", params={"child_id": "kid1"})
    assert r.status_code == 200 and r.json()["bank"]["total"] == 1


def test_books_reading_writing_endpoints(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    MistakeStore(tmp_path).add(
        Mistake(
            child_id="kid1",
            subject="math",
            question_text="计算 56+78",
            correct_answer="134",
            mistake_analysis="进位漏加",
            error_tags=["calculation"],
            knowledge_points=["数学·加法"],
            card_id="math-add-001",
        )
    )
    r = client.post(
        "/api/tutor/books/from-mistakes",
        json={"child_id": "kid1", "title": "复习书", "include_variants": True},
    )
    assert r.status_code == 200
    book = r.json()
    book_id = book["book"]["id"]
    assert book["pages"]

    r = client.get(f"/api/tutor/books/{book_id}", params={"child_id": "kid1"})
    assert r.status_code == 200 and r.json()["pages"]
    r = client.get(f"/api/tutor/books/{book_id}/export", params={"child_id": "kid1"})
    assert r.status_code == 200 and "复习书" in r.text
    r = client.get(f"/api/tutor/books/{book_id}", params={"child_id": "kid2"})
    assert r.status_code == 404

    r = client.post(
        "/api/tutor/reading/materials",
        data={"child_id": "kid1"},
        files={"file": ("note.txt", "第一页内容\n".encode("utf-8"), "text/plain")},
    )
    assert r.status_code == 200
    material_id = r.json()["material"]["material_id"]
    r = client.get(f"/api/tutor/reading/materials/{material_id}/units/1", params={"child_id": "kid1"})
    assert r.status_code == 200 and "第一页内容" in r.json()["text"]
    r = client.put(
        f"/api/tutor/reading/materials/{material_id}/position",
        json={"child_id": "kid1", "locator": 1, "percentage": 1.0},
    )
    assert r.status_code == 200 and r.json()["position"]["percentage"] == 1.0
    r = client.post(
        f"/api/tutor/reading/materials/{material_id}/bookmarks",
        json={"child_id": "kid1", "locator": 1, "label": "重点"},
    )
    assert r.status_code == 200 and r.json()["bookmark"]["label"] == "重点"

    r = client.post(
        "/api/tutor/writing/documents",
        json={"child_id": "kid1", "title": "作文", "content": "你好"},
    )
    assert r.status_code == 200
    doc = r.json()["document"]
    r = client.put(
        f"/api/tutor/writing/documents/{doc['id']}",
        json={"child_id": "kid1", "content": "你好，世界", "expected_revision": doc["revision"]},
    )
    assert r.status_code == 200 and "世界" in r.json()["document"]["content"]

    r = client.get("/api/tutor/settings/status")
    assert r.status_code == 200 and "cloud_video_bank" in r.json()
    r = client.get("/api/tutor/audio/review-script", params={"child_id": "kid1"})
    assert r.status_code == 200 and r.json()["text"]


def test_writing_import_photo_and_voice_routes(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post(
        "/api/tutor/writing/import",
        data={"child_id": "kid1"},
        files={"file": ("essay.md", "# 我的作文\n\n春天来了。".encode("utf-8"), "text/markdown")},
    )
    assert r.status_code == 200
    doc = r.json()["document"]
    assert "春天来了" in doc["content"]

    from deeptutor.services.tutor_study import writing as writing_service

    async def fake_transcribe(child_id, *, image_data_url, **kwargs):
        assert image_data_url.startswith("data:image/")
        return {"text": "照片里识别出的文字", "char_count": 9, "child_id": child_id}

    monkeypatch.setattr(writing_service, "transcribe_image", fake_transcribe)
    r = client.post(
        "/api/tutor/writing/transcribe-image",
        json={
            "child_id": "kid1",
            "image_data_url": "data:image/jpeg;base64,ZmFrZQ==",
        },
    )
    assert r.status_code == 200 and r.json()["text"] == "照片里识别出的文字"

    # Voice input still uses the existing /api/voice/stt route; ensure it is
    # reachable in the full router mount check elsewhere. Here guard the shape
    # of the writing edit endpoint used after voice/photo insertion.
    r = client.post(
        "/api/tutor/writing/edit",
        json={"child_id": "kid1", "text": "", "action": "rewrite"},
    )
    assert r.status_code == 400


def test_generic_extract_text_endpoint(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post(
        "/api/tutor/input/extract-text",
        files={"file": ("goal.txt", "期末补扎实一元一次方程".encode("utf-8"), "text/plain")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True and "一元一次方程" in data["text"]
