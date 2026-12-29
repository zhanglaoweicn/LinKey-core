"""Checkpoint answer grading against meta.json + K12 evidence recording."""

from __future__ import annotations

from deeptutor.services import micro_lesson_checks as checks
from deeptutor.services.k12_study import evidence, sessions

CARD = {
    "id": "math-009",
    "subject": "math",
    "grade": "七年级上",
    "title": "椭圆的光学性质",
    "key_points": ["反射光线过另一焦点"],
    "example_problems": [],
}

META = {
    "title": "椭圆的光学性质",
    "card_id": "math-009",
    "checkpoints": [
        {
            "scene_index": 1,
            "scene": 2,
            "frame": 450,
            "start_s": 15,
            "title": "反射",
            "question": "反射光线一定经过哪个点？",
            "options": ["F1", "F2", "顶点"],
            "answer": 1,
            "explain": "椭圆上一点到两焦点距离之和为定值。",
        }
    ],
}


def _setup(monkeypatch, *, card=True):
    monkeypatch.setattr(checks, "load_lesson_meta", lambda turn_id, home=None: META)
    monkeypatch.setattr(
        checks,
        "resolve_lesson_card",
        lambda turn_id, home=None: (CARD, CARD["id"]) if card else (None, ""),
    )


def test_checkpoint_answer_grades_and_records_evidence(tmp_path, monkeypatch) -> None:
    _setup(monkeypatch)
    session = sessions.create_session(
        {
            "child_id": "kid-cp",
            "mode": "full",
            "subject": "math",
            "node_id": CARD["id"],
            "node_title": CARD["title"],
            "budget_min": 30,
        },
        home=tmp_path,
    )
    result = checks.record_checkpoint_answer(
        "test_lesson_1",
        {"child_id": "kid-cp", "scene_index": 1, "selected": 1},
        home=tmp_path,
    )
    assert result["ok"] is True
    assert result["correct"] is True
    assert result["answer"] == 1
    assert result["recorded"] is True
    assert result["session_logged"] is True
    assert result["session_id"] == session["id"]
    assert result["record"]["evidence_type"] == "retrieval"
    assert result["record"]["source"] == "micro_lesson_checkpoint"
    assert result["record"]["result"] == "correct"
    assert result["record"]["self_reported"] is True

    records = evidence.list_evidence("kid-cp", node_id=CARD["id"], home=tmp_path)
    assert records and records[0]["source"] == "micro_lesson_checkpoint"
    assert records[0]["counts_as_evidence"] is False
    events = sessions.get_session(session["id"], home=tmp_path)["events"]
    answer_events = [
        item for item in events
        if item["kind"] == "answer" and item["payload"].get("qType") == "micro_lesson_checkpoint"
    ]
    assert answer_events and answer_events[0]["payload"]["correct"] is True


def test_checkpoint_answer_wrong_option_is_incorrect(tmp_path, monkeypatch) -> None:
    _setup(monkeypatch)
    result = checks.record_checkpoint_answer(
        "test_lesson_1",
        {"child_id": "kid-cp2", "scene_index": 1, "selected": 0, "hint_used": True},
        home=tmp_path,
    )
    assert result["ok"] is True
    assert result["correct"] is False
    assert result["hint_used"] is True
    assert result["record"]["result"] == "incorrect"
    assert result["record"]["independence"] == "light_support"
    assert result["record"]["hints_level"] == 1


def test_checkpoint_answer_without_card_still_grades(tmp_path, monkeypatch) -> None:
    _setup(monkeypatch, card=False)
    result = checks.record_checkpoint_answer(
        "test_lesson_1",
        {"child_id": "kid-cp3", "scene_index": 1, "selected": 1},
        home=tmp_path,
    )
    assert result["ok"] is True
    assert result["correct"] is True
    assert result["recorded"] is False
    assert result["via"] == "none"


def test_checkpoint_answer_rejects_unknown_scene_or_bad_selection(tmp_path, monkeypatch) -> None:
    _setup(monkeypatch)
    missing = checks.record_checkpoint_answer(
        "test_lesson_1", {"scene_index": 9, "selected": 0}, home=tmp_path
    )
    assert missing["ok"] is False and "不存在" in missing["error"]
    bad_selected = checks.record_checkpoint_answer(
        "test_lesson_1", {"scene_index": 1, "selected": 7}, home=tmp_path
    )
    assert bad_selected["ok"] is False and "超出" in bad_selected["error"]
    bad_index = checks.record_checkpoint_answer(
        "test_lesson_1", {"scene_index": True, "selected": 0}, home=tmp_path
    )
    assert bad_index["ok"] is False


def test_guidance_from_checkpoint_history(tmp_path, monkeypatch):
    from deeptutor.services import lesson_adaptation as adapt
    _setup(monkeypatch)
    def priors(cid, **kwargs):
        assert kwargs["include_unreviewed"] is False
        return [{"id":"prior", "name":"光的反射"}]
    monkeypatch.setattr(adapt.curriculum_context,"prerequisites_of", priors)
    monkeypatch.setattr(adapt.curriculum_context,"enabled",lambda:True)
    def advice(kid="learner-x", card="math-009"):
        return adapt.lesson_guidance(kid,card,"junior",home=tmp_path)
    def submit(turn, choice, retry=False):
        return checks.record_checkpoint_answer(turn, {
            "child_id":"learner-x","grade_band":"junior","scene_index":1,
            "selected":choice,"retry":retry},home=tmp_path)
    assert not advice()
    result = submit("first",0)
    assert result["prior"] == "光的反射"
    assert "已知条件" in result["guidance"]
    assert "光的反射" in advice()
    assert not advice("other")
    assert not advice(card="other")
    assert "learner-x" not in advice() and META["checkpoints"][0]["question"] not in advice()
    retry = submit("first",1,True)
    assert retry["record"]["independence"] == "light_support"
    assert not retry["record"]["counts_as_evidence"]
    assert "撤去提示" in advice()
    submit("second",1)
    submit("second",1)
    assert "迁移题" not in advice()
    submit("third",1)
    assert "迁移题" in advice()
    monkeypatch.setattr(adapt,"time",lambda: 10**11)
    assert not advice()


def test_unlinked_checkpoint_advice(tmp_path,monkeypatch):
    _setup(monkeypatch,card=False)
    for band, keyword in [("primary_low","指一指"),("primary_high","圈出"),("senior_high","反例")]:
        r = checks.record_checkpoint_answer("test",{"scene_index":1,"selected":0,"grade_band":band},home=tmp_path)
        assert keyword in r["guidance"]
        assert not r["prior"] and not r["recorded"]
