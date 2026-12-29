"""Verify-solution integration: standard-answer anchor, second model, follow-ups."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import homework as homework_router


class FakeCfg:
    model = "main-model"
    api_key = "test-key"
    base_url = "http://example.invalid"
    binding = "openai"
    api_version = ""


class FakeCatalog:
    def load(self):
        return {}

    def get_active_profile(self, catalog, kind):
        return {"models": [{"model": "main-model"}, {"model": "qwen-test"}]}


class FakeGrading:
    calls: list[dict] = []

    def __init__(self, *args, **kwargs):
        self.model = kwargs.get("model") or "main-model"

    async def process(self, question, solution, **kwargs):
        FakeGrading.calls.append(kwargs)
        return {"correct": True, "correct_answer": "C", "explanation": "ok"}


class FakeSolver:
    calls: list[dict] = []

    def __init__(self, *args, **kwargs):
        self.model = kwargs.get("model") or "main-model"

    def get_model(self):
        return self.model

    async def solve(self, question, **kwargs):
        FakeSolver.calls.append({"model": self.model, **kwargs})
        return {"final_answer": "C", "steps": [{"claim": "先看条件", "expression": "", "result": ""}], "confidence": 0.9}


def _client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr("deeptutor.services.config.model_catalog.get_model_catalog_service", lambda: FakeCatalog())
    monkeypatch.setattr("deeptutor.services.config.provider_runtime.resolve_llm_runtime_config", lambda: FakeCfg())
    monkeypatch.setattr("deeptutor.services.keypool.primary_api_key", lambda key: "test-key")
    monkeypatch.setattr("deeptutor.agents.grading.grading_agent.GradingAgent", FakeGrading)
    monkeypatch.setattr("deeptutor.agents.grading.independent_solver.IndependentSolutionAgent", FakeSolver)
    app = FastAPI()
    app.include_router(homework_router.router, prefix="/api")
    return TestClient(app)


def test_standard_answer_anchor_and_second_model(tmp_path, monkeypatch) -> None:
    FakeGrading.calls.clear()
    FakeSolver.calls.clear()
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/homework/verify-solution", json={
        "question_text": "下列说法正确的是 A. 1 B. 2 C. 3 D. 4",
        "solution_text": "推导……\n答案：C",
        "standard_answer": "C",
        "standard_answer_source": "练习册答案页",
        "second_model": "qwen-test",
        "subject": "math",
    })
    data = r.json()
    assert data["ok"] is True
    assert data["anchor"]["provided"] is True
    assert data["anchor"]["status"] == "match"
    assert data["second_model"]["used"] == "qwen-test"
    assert data["second_model"]["status"] == "selected"
    assert any(c["name"] == "standard_answer" and c["status"] == "pass" for c in data["checks"])
    assert data["followups"]
    # Anchor is also passed into the independent solver prompt kwargs.
    assert any(call.get("anchor_answer") == "C" and call.get("anchor_source") == "练习册答案页" for call in FakeSolver.calls)


def test_standard_answer_mismatch_overrides_model_verdict(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/homework/verify-solution", json={
        "question_text": "下列说法正确的是 A. 1 B. 2 C. 3 D. 4",
        "solution_text": "推导……\n答案：B",
        "standard_answer": "C",
        "standard_answer_source": "练习册答案页",
        "subject": "math",
    })
    data = r.json()
    assert data["ok"] is True
    assert data["anchor"]["status"] == "mismatch"
    assert data["consistent"] is False
    assert data["solution_correct"] is False
    assert data["needs_review"] is True
    assert any(c["name"] == "standard_answer" and c["status"] == "fail" for c in data["checks"])
    assert "标准答案" in data["message"]


def test_physics_process_contradiction_is_flagged(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/homework/verify-solution", json={
        "question_text": "物体做匀加速直线运动，初速度0，加速度2 m/s²，2 s 后速度多少？",
        "solution_text": "已知 v0=0，a=2，t=2，v=5 m/s，所以速度为 5 m/s。答案：5 m/s",
        "subject": "physics",
    })
    data = r.json()
    assert data["ok"] is True
    assert data["physics_review"]["status"] == "fail"
    assert data["consistent"] is False
    assert any(c["name"] == "physics_numeric_consistency" and c["status"] == "fail" for c in data["checks"])
    assert "数值不一致" in data["message"]


def test_verify_persists_card_and_queues_parent_review(tmp_path, monkeypatch) -> None:
    from deeptutor.services import verification_queue
    from deeptutor.services.solution_cards import lookup_solution_card, save_solution_card

    client = _client(tmp_path, monkeypatch)
    question = "下列说法正确的是 A. 1 B. 2 C. 3 D. 4"
    save_solution_card(
        child_id="default",
        question_text=question,
        solution_text="推导……\n答案：B",
        subject="math",
    )
    data = client.post("/api/homework/verify-solution", json={
        "child_id": "default",
        "question_text": question,
        "solution_text": "推导……\n答案：B",
        "standard_answer": "C",
        "standard_answer_source": "练习册答案页",
        "subject": "math",
    }).json()
    assert data["ok"] is True and data["needs_review"] is True
    assert data["solution_card_updated"] is True
    assert data.get("verification_request_id")

    saved = lookup_solution_card("default", question)
    assert saved is not None
    assert saved["status"] == "needs_review"
    assert saved["verification_method"].startswith("verify_solution:")
    assert "标准答案" in saved["verification_evidence"]

    pending = verification_queue.list_requests(child_id="default", status="pending")
    assert any(item["id"] == data["verification_request_id"] for item in pending)
