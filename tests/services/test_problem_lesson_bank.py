"""Problem video lesson bank: local fingerprints, lookup validation, contribution."""

from __future__ import annotations

import asyncio
import base64
import json

from deeptutor.agents.video_lesson.meta import write_meta
from deeptutor.services import problem_lesson_bank as bank
from deeptutor.services.question_text import canonical_question_hash

QUESTION = "解方程：3x + 7 = 32 - 2x，求 x 的值。"
HTML = (
    '<!doctype html><html><head><meta charset="utf-8"></head><body>'
    '<div id="player"></div><script>console.log("lesson");</script></body></html>'
)


def _meta(**overrides) -> dict:
    meta = {
        "title": "一元一次方程讲解",
        "question": QUESTION,
        "subject": "math",
        "grade": "七年级",
        "duration_s": 90,
        "language": "zh",
        "summary": "移项合并，系数化为一。",
        "chapters": [{"index": 1, "title": "移项", "start_s": 0, "frame": 0}],
        "content_type": "problem",
        "scene_count": 2,
        "kp_ids": ["math-009"],
        "primary_kp": "math-009",
    }
    meta.update(overrides)
    return meta


def _write_artifacts(tmp_path, *, meta=None, html=HTML):
    art = tmp_path / "artifacts"
    art.mkdir(parents=True, exist_ok=True)
    (art / "lesson.html").write_text(html, encoding="utf-8")
    (art / "meta.json").write_text(
        json.dumps(meta or _meta(), ensure_ascii=False), encoding="utf-8"
    )
    return art


def _payload(**overrides) -> dict:
    digest = canonical_question_hash(QUESTION)
    payload = {
        "hit": True,
        "match": "exact",
        "question_hash": digest,
        "lesson": {
            "lesson_id": f"problem:{digest}",
            "version": 1,
            "title": "一元一次方程讲解",
            "subject": "math",
            "grade": "七年级",
            "duration_s": 90,
            "content_type": "problem",
            "question_hash": digest,
            "figure_hash": "",
            "player_path": f"/v1/lessons/problem_{digest}/player",
        },
        "player_path": f"/v1/lessons/problem_{digest}/player",
        "meta": {"summary": "移项合并"},
    }
    payload.update(overrides)
    return payload


def test_write_meta_persists_question_fingerprints(tmp_path):
    path = tmp_path / "meta.json"
    write_meta(
        path,
        title="方程讲解",
        question=QUESTION,
        subject="math",
        duration_s=90,
        language="zh",
        content_type="problem",
        scene_count=2,
        figure_hash="abc123",
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["question_hash"] == canonical_question_hash(QUESTION)
    assert data["template_key"]
    assert data["figure_hash"] == "abc123"
    assert data["content_type"] == "problem"
    # Whitespace/punctuation changes canonicalize to the same question hash.
    other = tmp_path / "meta2.json"
    write_meta(
        other,
        title="方程讲解",
        question="解方程: 3x+7=32-2x, 求x的值",
        subject="math",
        duration_s=90,
        language="zh",
        content_type="problem",
    )
    assert json.loads(other.read_text(encoding="utf-8"))["question_hash"] == data["question_hash"]


def test_prepare_contribution_builds_payload_and_skips_knowledge(tmp_path):
    art = _write_artifacts(tmp_path)
    payload = bank.prepare_problem_contribution(art, figure_hash="fig1")
    assert payload is not None
    assert payload["question_hash"] == canonical_question_hash(QUESTION)
    assert payload["figure_hash"] == "fig1"
    assert payload["template_key"]
    assert payload["meta"]["content_type"] == "problem"
    decoded = base64.b64decode(payload["lesson_html"]).decode("utf-8")
    assert 'id="player"' in decoded

    knowledge_art = _write_artifacts(
        tmp_path / "knowledge", meta=_meta(content_type="knowledge")
    )
    assert bank.prepare_problem_contribution(knowledge_art) is None


def test_prepare_contribution_rejects_oversized_or_missing_files(tmp_path):
    art = _write_artifacts(tmp_path)
    (art / "lesson.html").unlink()
    assert bank.prepare_problem_contribution(art) is None
    big = _write_artifacts(tmp_path / "big", html="x" * (bank.MAX_LESSON_HTML_BYTES + 1))
    assert bank.prepare_problem_contribution(big) is None


def test_validate_remote_problem_lesson_checks_hash_and_figure():
    result, reason = bank.validate_remote_problem_lesson(QUESTION, "", _payload())
    assert result is not None and reason == "ok"
    assert result["no_generation"] is True
    assert result["player_path"].startswith("/v1/lessons/problem_")

    bad_hash = _payload(question_hash="deadbeef")
    assert bank.validate_remote_problem_lesson(QUESTION, "", bad_hash)[0] is None

    with_figure = _payload()
    with_figure["lesson"]["figure_hash"] = "fig-a"
    assert bank.validate_remote_problem_lesson(QUESTION, "fig-b", with_figure)[0] is None
    assert bank.validate_remote_problem_lesson(QUESTION, "", with_figure)[0] is None
    ok, _ = bank.validate_remote_problem_lesson(QUESTION, "fig-a", with_figure)
    assert ok is not None

    not_problem = _payload()
    not_problem["lesson"]["content_type"] = "knowledge"
    assert bank.validate_remote_problem_lesson(QUESTION, "", not_problem)[0] is None


class _Resp:
    def __init__(self, status_code: int, data: dict, text: str = ""):
        self.status_code = status_code
        self._data = data
        self.text = text

    def json(self) -> dict:
        return self._data


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    async def get(self, url: str, params: dict | None = None):
        self.calls.append({"url": url, "params": params})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    async def post(self, url: str, json: dict | None = None, headers: dict | None = None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_lookup_problem_lesson_roundtrip_and_fail_open():
    client = _FakeClient(_Resp(200, _payload()))
    hit = asyncio.run(
        bank.lookup_problem_lesson(
            QUESTION, base_url="http://cloud.test", client=client
        )
    )
    assert hit is not None
    assert hit["lesson_id"].startswith("problem:")
    assert hit["player_url"].startswith("http://cloud.test/v1/lessons/")
    assert client.calls[0]["url"] == "http://cloud.test/v1/problem-lessons/resolve"
    assert client.calls[0]["json"]["question_hash"] == canonical_question_hash(QUESTION)

    for response in (_Resp(500, {}), _Resp(200, {"hit": False}), RuntimeError("down")):
        result = asyncio.run(
            bank.lookup_problem_lesson(
                QUESTION, base_url="http://cloud.test", client=_FakeClient(response)
            )
        )
        assert result is None


def test_contribute_problem_lesson_posts_bundle_and_is_best_effort(tmp_path, monkeypatch):
    art = _write_artifacts(tmp_path)
    client = _FakeClient(_Resp(200, {"ok": True, "review_status": "approved"}))
    result = asyncio.run(
        bank.contribute_problem_lesson(
            art,
            base_url="http://cloud.test",
            client=client,
            token="tok-1",
        )
    )
    assert result == {"ok": True, "review_status": "approved"}
    call = client.calls[0]
    assert call["url"] == "http://cloud.test/v1/problem-lessons/contribute"
    assert call["headers"]["X-Upload-Token"] == "tok-1"
    assert call["json"]["question_hash"] == canonical_question_hash(QUESTION)
    assert call["json"]["meta"]["content_type"] == "problem"

    failed = _FakeClient(RuntimeError("offline"))
    assert asyncio.run(
        bank.contribute_problem_lesson(
            art, base_url="http://cloud.test", client=failed
        )
    ) is None
    rejected = _FakeClient(_Resp(400, {}, text="bad"))
    assert asyncio.run(
        bank.contribute_problem_lesson(
            art, base_url="http://cloud.test", client=rejected
        )
    ) is None
