"""Long-tail question attribution: pending queue + manual assignment."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers.homework import router
from deeptutor.services.knowledge_attribution import (
    apply_assigned_attribution,
    assign_attribution,
    get_attribution,
    list_attributions,
    record_pending_attribution,
)
from deeptutor.services.question_text import canonical_question_hash
from deeptutor.services.solution_cards import lookup_solution_card, save_solution_card

QUESTION = "某校组织学生参加研学活动，若每辆车坐45人则有15人没有座位，若每辆车坐50人则空出10个座位，问共有多少辆车、多少名学生？"


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_pending_attribution_is_recorded_and_upgraded(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    first = record_pending_attribution(QUESTION, subject="math")
    assert first is not None and first["status"] == "pending"
    pending = list_attributions(status="pending")
    assert pending["total"] == 1
    digest = canonical_question_hash(QUESTION)

    assigned = assign_attribution(
        canonical_hash=digest, kp_ids=["math-001"], note="teacher reviewed"
    )
    assert assigned is not None
    assert assigned["status"] == "assigned"
    assert assigned["kp_ids"] == ["math-001"]
    assert list_attributions(status="pending")["total"] == 0

    # Re-recording a no-match never downgrades an assigned attribution.
    again = record_pending_attribution(QUESTION, subject="math")
    assert again is not None and again["status"] == "assigned"
    assert get_attribution(digest)["status"] == "assigned"


def test_manual_attribution_overrides_recalled_card_and_backfills_local_cards(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="设车数为 x，列方程求解。答案：7 辆车，330 名学生。",
    )
    digest = canonical_question_hash(QUESTION)
    record_pending_attribution(QUESTION, subject="math")
    result = assign_attribution(canonical_hash=digest, kp_ids=["math-001"])
    assert result is not None
    assert result["updated_cards"] == 1
    saved = lookup_solution_card("kid-a", QUESTION)
    assert saved is not None and saved["kp_ids"] == ["math-001"]

    overlaid = apply_assigned_attribution(
        {"canonical_hash": digest, "question_text": QUESTION, "kp_ids": []}
    )
    assert overlaid is not None
    assert overlaid["kp_ids"] == ["math-001"]
    assert overlaid["kp_source"] == "manual"


def test_manual_attribution_api_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="设车数为 x，列方程求解。答案：7 辆车，330 名学生。",
    )
    record_pending_attribution(QUESTION, subject="math")
    client = _client()
    listed = client.get("/api/homework/solution-cards/attributions?status=pending").json()
    assert listed["ok"] is True and listed["total"] == 1
    digest = listed["items"][0]["canonical_hash"]

    bad = client.post(
        "/api/homework/solution-cards/attributions/assign",
        json={"canonical_hash": digest, "kp_ids": ["no-such-card"]},
    ).json()
    assert bad["ok"] is False

    assigned = client.post(
        "/api/homework/solution-cards/attributions/assign",
        json={"canonical_hash": digest, "kp_ids": ["math-001"], "note": "manual"},
    ).json()
    assert assigned["ok"] is True
    assert assigned["attribution"]["status"] == "assigned"
    assert assigned["attribution"]["updated_cards"] == 1

    looked_up = client.post(
        "/api/homework/solution-cards/lookup",
        json={"child_id": "kid-a", "question_text": QUESTION},
    ).json()
    assert looked_up["ok"] is True
    assert looked_up["card"]["kp_ids"] == ["math-001"]
    assert looked_up["card"]["kp_source"] == "manual"
