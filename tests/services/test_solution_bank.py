"""Cloud verified solution bank: local validation, remote lookup, schema fields."""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from deeptutor.services import solution_bank
from deeptutor.services.k12_study import evidence
from deeptutor.services.question_text import (
    canonical_question_hash,
    extract_question_text,
)
from deeptutor.services.solution_cards import (
    lookup_solution_card,
    save_solution_card,
)


QUESTION = "解方程：3x + 7 = 32 - 2x"
SOLUTION = "移项得 5x=25，系数化 1 得 x=5。\n答案：x = 5"


def _digest(question: str = QUESTION) -> str:
    return canonical_question_hash(extract_question_text(question))


def _solution_card(**overrides) -> dict:
    card = {
        "id": "sol_test",
        "canonical_hash": _digest(),
        "question_text": QUESTION,
        "answer": "x = 5",
        "solution_text": SOLUTION,
        "steps": ["移项", "合并同类项", "系数化为 1"],
        "kp_ids": ["math-009"],
        "subject": "math",
        "grade_band": "junior",
        "verification_method": "deterministic_substitution+reviewer",
        "verification_evidence": "左边=3×5+7=22，右边=32-2×5=22",
        "status": "verified",
        "version": 1,
        "verified_by": "reviewer_01",
        "verified_at": 1760000000.0,
    }
    card.update(overrides)
    return card


def test_local_solution_card_keeps_structured_verification_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    saved = save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text=SOLUTION,
        subject="math",
        grade_band="junior",
        steps=["移项", "合并同类项", "系数化为 1"],
        kp_ids=["math-009"],
        verification_method="deterministic_substitution",
        verification_evidence="左=右=22",
        status="verified",
        version=2,
        source="cloud",
        cloud_id="sol_test",
        verified_at=1760000000.0,
    )
    assert saved is not None
    assert saved["answer"] == "x = 5"
    assert saved["answer_normalized"] == "x=5"
    assert saved["steps"] == ["移项", "合并同类项", "系数化为 1"]
    assert saved["kp_ids"] == ["math-009"]
    assert saved["verification_method"] == "deterministic_substitution"
    assert saved["status"] == "verified"
    assert saved["version"] == 2
    assert saved["source"] == "cloud"
    assert saved["cloud_id"] == "sol_test"
    hit = lookup_solution_card("kid-a", QUESTION)
    assert hit is not None and hit["steps"][0] == "移项"


def test_validate_remote_solution_accepts_verified_card() -> None:
    ok, reason = solution_bank.validate_remote_solution(QUESTION, _solution_card())
    assert ok is True and reason == "ok"


def test_validate_remote_solution_rejects_unverified_or_inconsistent() -> None:
    assert solution_bank.validate_remote_solution(
        QUESTION, _solution_card(status="pending")
    )[0] is False
    assert solution_bank.validate_remote_solution(
        QUESTION, _solution_card(canonical_hash="bad")
    )[0] is False
    assert solution_bank.validate_remote_solution(
        QUESTION, _solution_card(answer="x = 6", solution_text="答案：x = 6")
    )[0] is False  # deterministic math check catches wrong answer
    assert solution_bank.validate_remote_solution(
        QUESTION, _solution_card(verification_method="")
    )[0] is False
    assert solution_bank.validate_remote_solution(
        QUESTION, _solution_card(answer="x = 5", solution_text="答案：x = 6")
    )[0] is False


class _Resp:
    def __init__(self, status_code: int, data: dict):
        self.status_code = status_code
        self._data = data

    def json(self) -> dict:
        return self._data


class _FakeClient:
    def __init__(self, response: _Resp | Exception):
        self.response = response
        self.calls: list[dict] = []

    async def post(self, url: str, json: dict):
        self.calls.append({"url": url, "json": json})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_lookup_remote_solution_returns_validated_card() -> None:
    client = _FakeClient(_Resp(200, {"hit": True, "solution": _solution_card()}))
    card = asyncio.run(
        solution_bank.lookup_remote_solution(
            QUESTION, base_url="http://cloud.test", client=client
        )
    )
    assert card is not None
    assert card["match"] == "cloud_exact"
    assert card["source"] == "cloud"
    assert client.calls[0]["url"] == "http://cloud.test/v1/solutions/lookup"
    assert client.calls[0]["json"]["canonical_hash"] == _digest()


def test_lookup_remote_solution_fails_open_on_bad_or_network() -> None:
    for response in (
        _Resp(500, {}),
        _Resp(200, {"hit": False}),
        _Resp(200, {"hit": True, "solution": _solution_card(status="pending")}),
        RuntimeError("network down"),
    ):
        card = asyncio.run(
            solution_bank.lookup_remote_solution(
                QUESTION, base_url="http://cloud.test", client=_FakeClient(response)
            )
        )
        assert card is None


def test_lookup_with_cloud_prefers_local_then_remote(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    # No local card → falls through to remote.
    client = _FakeClient(_Resp(200, {"hit": True, "solution": _solution_card()}))
    card = asyncio.run(
        solution_bank.lookup_solution_with_cloud(
            "kid-a", QUESTION, base_url="http://cloud.test", client=client
        )
    )
    assert card is not None and card["match"] == "cloud_exact"

    # Local card now exists → local wins without a remote request.
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text="本地讲解\n答案：x = 5",
    )
    untouched = _FakeClient(RuntimeError("should not be called"))
    local = asyncio.run(
        solution_bank.lookup_solution_with_cloud(
            "kid-a", QUESTION, base_url="http://cloud.test", client=untouched
        )
    )
    assert local is not None and local["match"] == "exact"
    assert untouched.calls == []


def _load_cloud_script():
    root = Path(__file__).resolve().parents[4]
    path = root / "scripts" / "serve_cloud_lessons.py"
    spec = importlib.util.spec_from_file_location("serve_cloud_lessons_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cloud_solution_store_and_api_flow(tmp_path, monkeypatch) -> None:
    module = _load_cloud_script()
    app = module.create_app(tmp_path, "bucket", "tcb", 600)
    client = TestClient(app)

    # Pending contribution is stored but never served by lookup.
    pending = client.post(
        "/v1/solutions/contribute",
        json={
            "question_text": QUESTION,
            "answer": "x = 5",
            "solution_text": SOLUTION,
            "verification_method": "model_checked",
        },
    ).json()
    assert pending["ok"] is True
    assert pending["solution"]["status"] == "pending"
    miss = client.post(
        "/v1/solutions/lookup",
        json={"question_text": QUESTION, "canonical_hash": _digest()},
    ).json()
    assert miss["hit"] is False

    # Admin token can register a verified card.
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "secret")
    verified_payload = _solution_card()
    created = client.post(
        "/v1/solutions/contribute",
        headers={"x-admin-token": "secret"},
        json={
            "question_text": QUESTION,
            "answer": "x = 5",
            "solution_text": SOLUTION,
            "steps": ["移项"],
            "kp_ids": ["math-009"],
            "verification_method": "deterministic_substitution+reviewer",
            "verification_evidence": "左=右=22",
            "status": "verified",
            "verified_by": "reviewer_01",
        },
    ).json()
    assert created["ok"] is True
    assert created["solution"]["status"] == "verified"
    solution_id = created["solution"]["id"]

    hit = client.post(
        "/v1/solutions/lookup",
        json={"question_text": QUESTION, "canonical_hash": _digest()},
    ).json()
    assert hit["hit"] is True
    assert hit["solution"]["id"] == solution_id
    assert hit["solution"]["hit_count"] == 1

    wrong_hash = client.post(
        "/v1/solutions/lookup",
        json={"question_text": QUESTION, "canonical_hash": "bad"},
    )
    assert wrong_hash.status_code == 409
    got = client.get(f"/v1/solutions/{solution_id}").json()
    assert got["solution"]["id"] == solution_id
    fb = client.post(
        f"/v1/solutions/{solution_id}/feedback",
        json={"kind": "wrong_answer", "message": "步骤有疑问"},
    ).json()
    assert fb["ok"] is True
    assert verified_payload["answer"] == "x = 5"


def _load_root_script(name: str, filename: str):
    root = Path(__file__).resolve().parents[4]
    path = root / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_admin_script_loads_files_and_local_verified_cards(tmp_path, monkeypatch):
    admin = _load_root_script("solution_bank_admin_test", "solution_bank_admin.py")
    array_file = tmp_path / "solutions.json"
    array_file.write_text(
        json.dumps(
            [
                {
                    "question_text": QUESTION,
                    "answer": "x = 5",
                    "solution_text": SOLUTION,
                    "verification_method": "reviewer",
                },
                {
                    "question_text": "另一题",
                    "answer": "1",
                    "solution_text": "过程\n答案：1",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = admin.load_solution_payloads(array_file)
    assert len(rows) == 2
    jsonl_file = tmp_path / "solutions.jsonl"
    jsonl_file.write_text(
        json.dumps({"question_text": QUESTION, "answer": "x = 5", "solution_text": SOLUTION}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    assert len(admin.load_solution_payloads(jsonl_file)) == 1
    bad = tmp_path / "bad.json"
    bad.write_text('[{"question_text": "只有题目"}]', encoding="utf-8")
    try:
        admin.load_solution_payloads(bad)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    save_solution_card(
        child_id="kid-a",
        question_text=QUESTION,
        solution_text=SOLUTION,
        steps=["移项"],
        kp_ids=["math-009"],
        verification_method="reviewer",
        status="verified",
    )
    save_solution_card(
        child_id="kid-a",
        question_text="另一题：1+1=?",
        solution_text="1+1=2\n答案：2",
        status="local",
    )
    local = admin.load_local_verified_cards(tmp_path)
    assert len(local) == 1
    assert local[0]["question_text"] == QUESTION
    assert local[0]["steps"] == ["移项"]
    assert local[0]["kp_ids"] == ["math-009"]


def test_admin_script_import_uses_admin_token(tmp_path, monkeypatch):
    admin = _load_root_script("solution_bank_admin_import_test", "solution_bank_admin.py")
    payload_file = tmp_path / "one.json"
    payload_file.write_text(
        json.dumps(
            {
                "question_text": QUESTION,
                "answer": "x = 5",
                "solution_text": SOLUTION,
                "verification_method": "reviewer",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "secret")
    captured = []

    def fake_request_json(base_url, path, **kwargs):
        captured.append((base_url, path, kwargs))
        return {"ok": True, "solution": {"id": "sol_1", "status": "verified"}}

    monkeypatch.setattr(admin, "request_json", fake_request_json)
    code = admin.main(
        ["--base-url", "http://cloud.test", "import", "--file", str(payload_file), "--status", "verified"]
    )
    assert code == 0
    assert captured[0][0] == "http://cloud.test"
    assert captured[0][1] == "/v1/solutions/contribute"
    assert captured[0][2]["token"] == "secret"
    assert captured[0][2]["payload"]["status"] == "verified"


def test_cloud_review_and_list_flow(tmp_path, monkeypatch):
    module = _load_cloud_script()
    client = TestClient(module.create_app(tmp_path, "bucket", "tcb", 600))
    created = client.post(
        "/v1/solutions/contribute",
        json={
            "question_text": QUESTION,
            "answer": "x = 5",
            "solution_text": SOLUTION,
            "verification_method": "model_checked",
        },
    ).json()
    solution_id = created["solution"]["id"]
    # 公开列表只暴露 verified；pending 行仅管理员可见。
    assert client.get("/v1/solutions?status=pending").json()["total"] == 0
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "secret")
    listed = client.get(
        "/v1/solutions?status=pending", headers={"x-admin-token": "secret"}
    ).json()
    assert listed["total"] == 1
    assert listed["solutions"][0]["id"] == solution_id

    # Non-admin cannot review.
    denied = client.post(
        f"/v1/solutions/{solution_id}/review",
        json={"status": "verified", "verification_method": "reviewer"},
    )
    assert denied.status_code == 403

    reviewed = client.post(
        f"/v1/solutions/{solution_id}/review",
        headers={"x-admin-token": "secret"},
        json={
            "status": "verified",
            "verification_method": "deterministic_substitution+reviewer",
            "verification_evidence": "左=右=22",
            "verified_by": "teacher_01",
        },
    ).json()
    assert reviewed["solution"]["status"] == "verified"
    hit = client.post(
        "/v1/solutions/lookup",
        json={"question_text": QUESTION, "canonical_hash": _digest()},
    ).json()
    assert hit["hit"] is True
    revoked = client.post(
        f"/v1/solutions/{solution_id}/review",
        headers={"x-admin-token": "secret"},
        json={"status": "revoked"},
    ).json()
    assert revoked["solution"]["status"] == "revoked"
    miss = client.post(
        "/v1/solutions/lookup",
        json={"question_text": QUESTION},
    ).json()
    assert miss["hit"] is False


def test_record_solution_view_logs_activity_only(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    card = _solution_card(kp_ids=["math-009"], id="sol_view")
    assert solution_bank.record_solution_view("kid-view", card) is True
    records = evidence.list_evidence("kid-view", node_id="math-009", home=tmp_path)
    assert records and records[0]["evidence_type"] == "activity"
    assert records[0]["source"] == "solution_recall"
    node = evidence.get_node("kid-view", "math-009", home=tmp_path)
    assert node is not None
    # Viewing a recalled explanation only touches L1; it is not mastery evidence.
    assert node["node"]["mastery_level"] == 1
    assert solution_bank.record_solution_view("kid-view", {"kp_ids": []}) is False
