"""API smoke tests for follow-ups, physics HTML, and mistake-loop endpoints."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.services.mistakes import Mistake, MistakeStore


def _client(tmp_path, monkeypatch) -> TestClient:
    from deeptutor.api.routers import homework as homework_router

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    app = FastAPI()
    app.include_router(homework_router.router, prefix="/api")
    return TestClient(app)


def test_mistake_loop_and_paper_endpoints(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    store = MistakeStore(tmp_path)
    mistake = store.add(Mistake(
        question_text="小车从静止匀加速，求 2s 末速度",
        subject="physics",
        child_id="kid1",
        error_tags=["modeling_failure"],
        mistake_analysis="没有先画运动过程图",
        variants=[{"text": "变式：小车匀减速", "answer": "2 m/s"}],
    ))
    r = client.get("/api/homework/mistakes/loop/overview?child_id=kid1")
    assert r.status_code == 200 and r.json()["active_total"] == 1
    r = client.get(f"/api/homework/mistakes/{mistake.id}/coach?child_id=kid1")
    data = r.json()
    assert data["ok"] is True and data["next_action"] == "think_train"
    assert data["thinking_prompts"]

    r = client.post(f"/api/homework/mistakes/{mistake.id}/note", json={"student_note": "先画图"})
    assert r.json()["ok"] is True and r.json()["student_note"] == "先画图"

    r = client.post(f"/api/homework/mistakes/{mistake.id}/targeted-record", json={
        "question_text": "同类题：小车刹车", "correct_answer": "0",
    })
    assert r.json()["ok"] is True
    assert r.json()["mistake"]["parent_mistake_id"] == mistake.id

    r = client.post("/api/homework/worksheet/plan", json={
        "child_id": "kid1", "mode": "mixed", "count": 5,
        "subject": "physics", "include_variants": True,
    })
    data = r.json()
    assert data["ok"] is True and data["count"] >= 1
    assert any(item["kind"] == "variant" for item in data["items"])


def test_physics_animation_and_followup_endpoints(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/homework/physics-animation", json={
        "question_text": "小车先加速后刹车",
        "solution_text": "(1) 小车匀加速运动。\n(2) 撤去动力后匀减速运动。",
        "subject": "physics",
    })
    data = r.json()
    assert r.status_code == 200 and data["ok"] is True
    assert data["pages"] == 4
    assert 'id="pager"' in data["html"] and "上一页" in data["html"]

    r = client.post("/api/homework/follow-up-prompts", json={
        "question_text": "小车运动", "solution_text": "先求加速度，再求速度。", "subject": "physics",
    })
    data = r.json()
    assert data["ok"] is True and len(data["followups"]) >= 3

    r = client.post("/api/homework/physics-review", json={
        "question_text": "物体做匀加速直线运动，初速度0，加速度2 m/s²，2 s 后速度多少？",
        "solution_text": "v0=0，a=2，t=2，v=5 m/s。",
    })
    data = r.json()
    assert data["ok"] is True and data["status"] == "fail"

    r = client.post("/api/homework/step-rubric", json={
        "question_text": "求速度", "points": 6,
        "steps": ["受力分析列出方程并求加速度", "代入运动学公式求速度并写单位"],
    })
    data = r.json()
    assert data["ok"] is True and len(data["rubric"]["items"]) == 2

    r = client.post("/api/homework/teaching-plan", json={
        "question_text": "正数和负数表示相反意义的量",
        "solution_text": "先定基准，再定正方向，最后配符号。",
        "subject": "math",
    })
    data = r.json()
    assert data["ok"] is True and data["exam_point"]["matched"] is True
    assert data["recommendations"]["lessons"]
