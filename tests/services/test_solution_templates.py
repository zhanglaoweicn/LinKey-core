"""Same-structure cloud solution templates: local recompute, never copy answers."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from deeptutor.services import solution_bank
from deeptutor.services.question_text import (
    canonical_question_hash,
    extract_question_text,
    question_template_key,
)
from deeptutor.services.solution_templates import (
    build_template_card,
    recompute_linear_solution,
)

OLD_Q = "解方程：3x + 7 = 32 - 2x"
NEW_Q = "解方程：4x + 4 = 22 - 2x"


def _load_cloud_script():
    root = Path(__file__).resolve().parents[4]
    path = root / "scripts" / "serve_cloud_lessons.py"
    spec = importlib.util.spec_from_file_location("serve_cloud_lessons_template_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _template(overrides: dict | None = None) -> dict:
    card = {
        "id": "sol_old",
        "canonical_hash": canonical_question_hash(extract_question_text(OLD_Q)),
        "question_text": OLD_Q,
        "answer": "x = 5",
        "solution_text": "移项得 5x=25。\n答案：x = 5",
        "steps": ["移项得 5x=25", "系数化为 1 得 x=5"],
        "kp_ids": ["math-009"],
        "subject": "math",
        "grade_band": "七年级上",
        "verification_method": "knowledge_card_example+deterministic_equation_check",
        "verification_evidence": "代入验算：左=右=22",
        "status": "verified",
        "template_key": question_template_key(OLD_Q),
        "version": 1,
        "verified_at": 1760000000.0,
    }
    if overrides:
        card.update(overrides)
    return card


def test_template_key_folds_numbers_but_keeps_structure() -> None:
    assert question_template_key(OLD_Q) == question_template_key(NEW_Q)
    assert question_template_key("解方程：x/3=-4") != question_template_key(NEW_Q)
    assert question_template_key("解方程：(2x-1)/3 + (x+4)/2 = 1/2") == question_template_key(
        "解方程：(2x-1)/3 + (x+4)/2 = 1/2"
    )


def test_recompute_linear_solution_exact_rational_and_decimal() -> None:
    result = recompute_linear_solution(NEW_Q)
    assert result is not None
    assert result["answer"] == "x = 3"
    assert "6x = 18" in result["solution_text"]
    assert result["verification_evidence"] == "代入验算：左=右=16"

    fractional = recompute_linear_solution("解方程：5x + 4 = 29 - 2x")
    assert fractional is not None and fractional["answer"] == "x = 25/7"

    decimal = recompute_linear_solution("解方程：0.5x + 1.2 = 3.2")
    assert decimal is not None and decimal["answer"] == "x = 4"

    # Not a single linear equation: must fail closed, never guess.
    assert recompute_linear_solution("解方程：x^2 = 9") is None
    assert recompute_linear_solution("解方程：x/2 + 1/3 = 1/2") is not None


def test_template_card_recomputes_new_answer_instead_of_copying_old() -> None:
    card = build_template_card(NEW_Q, _template())
    assert card is not None
    assert card["match"] == "template"
    assert card["answer"] == "x = 3"
    assert "3x + 7" not in card["solution_text"]
    assert "5x = 25" not in card["solution_text"]
    assert card["kp_ids"] == ["math-009"]
    assert card["source"] == "cloud_template"
    ok, reason = solution_bank.validate_remote_solution(NEW_Q, card)
    assert ok is True and reason == "ok"


def test_template_card_rejects_unverified_or_mismatched_template() -> None:
    assert build_template_card(NEW_Q, _template({"status": "pending"})) is None
    assert build_template_card(NEW_Q, _template({"template_key": "other"})) is None
    assert build_template_card("解方程：x^2 = 9", _template()) is None


class _TemplateClient:
    def __init__(self, template: dict | None = None):
        self.template = template
        self.calls: list[dict] = []

    async def post(self, url: str, json: dict):
        self.calls.append({"url": url, "json": json})
        if url.endswith("/v1/solutions/lookup"):
            return _Resp(200, {"hit": False, "reason": "not_found"})
        if url.endswith("/v1/solutions/template-lookup"):
            if self.template is None:
                return _Resp(200, {"hit": False, "reason": "not_found"})
            return _Resp(
                200,
                {
                    "hit": True,
                    "match": "template",
                    "template_key": self.template["template_key"],
                    "templates": [self.template],
                },
            )
        return _Resp(404, {})


class _Resp:
    def __init__(self, status_code: int, data: dict):
        self.status_code = status_code
        self._data = data

    def json(self) -> dict:
        return self._data


def test_lookup_with_cloud_tries_template_after_exact_miss(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    client = _TemplateClient(_template())
    card = asyncio.run(
        solution_bank.lookup_solution_with_cloud(
            "kid-a", NEW_Q, base_url="http://cloud.test", client=client
        )
    )
    assert card is not None
    assert card["match"] == "template"
    assert card["source"] == "cloud_template"
    assert card["answer"] == "x = 3"
    assert card["kp_ids"] == ["math-009"]
    urls = [call["url"] for call in client.calls]
    assert urls == [
        "http://cloud.test/v1/solutions/lookup",
        "http://cloud.test/v1/solutions/template-lookup",
    ]
    # Template failure/absent never invents a card.
    miss = asyncio.run(
        solution_bank.lookup_solution_with_cloud(
            "kid-b", NEW_Q, base_url="http://cloud.test", client=_TemplateClient(None)
        )
    )
    assert miss is None


def test_cloud_template_endpoint_returns_verified_same_structure(tmp_path, monkeypatch) -> None:
    module = _load_cloud_script()
    client = TestClient(module.create_app(tmp_path, "bucket", "tcb", 600))
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "secret")
    created = client.post(
        "/v1/solutions/contribute",
        headers={"x-admin-token": "secret"},
        json={
            "question_text": OLD_Q,
            "answer": "x = 5",
            "solution_text": "移项得 5x=25。\n答案：x = 5",
            "steps": ["移项得 5x=25"],
            "kp_ids": ["math-009"],
            "verification_method": "deterministic_substitution+reviewer",
            "status": "verified",
        },
    ).json()
    assert created["ok"] is True
    assert created["solution"]["template_key"] == question_template_key(OLD_Q)

    new_key = question_template_key(NEW_Q)
    hit = client.post(
        "/v1/solutions/template-lookup",
        json={"question_text": NEW_Q, "template_key": new_key},
    ).json()
    assert hit["hit"] is True
    assert hit["template_key"] == new_key
    assert hit["templates"][0]["question_text"] == OLD_Q
    assert hit["templates"][0]["kp_ids"] == ["math-009"]

    mismatch = client.post(
        "/v1/solutions/template-lookup",
        json={"question_text": NEW_Q, "template_key": "wrong"},
    )
    assert mismatch.status_code == 409
    missing = client.post(
        "/v1/solutions/template-lookup",
        json={"question_text": "解方程：x/9 = 0"},
    ).json()
    assert missing["hit"] is False
