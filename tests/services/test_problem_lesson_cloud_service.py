"""Cloud problem-lesson bank: upload, review gate, resolve, playback."""

from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

QUESTION = "解方程：3x + 7 = 32 - 2x，求 x 的值。"
HTML = (
    '<!doctype html><html><head><meta charset="utf-8"><title>方程讲解</title></head>'
    '<body><div id="player"></div><script>window.__LESSON__="ok";</script></body></html>'
)


def _root() -> Path:
    return Path(__file__).resolve().parents[4]


def _load_script(name: str, filename: str):
    path = _root() / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _payload(question: str = QUESTION, *, figure_hash: str = "", html: str = HTML) -> dict:
    meta = {
        "title": "一元一次方程讲解",
        "question": question,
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
    if figure_hash:
        meta["figure_hash"] = figure_hash
    return {
        "meta": meta,
        "lesson_html": base64.b64encode(html.encode("utf-8")).decode("ascii"),
        "figure_hash": figure_hash,
    }


def _make_cloud(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "catalog.json").write_text(
        json.dumps({"schema_version": 2, "lessons": [], "engines": []}),
        encoding="utf-8",
    )
    return tmp_path


def test_cloud_problem_lesson_upload_review_and_resolve(tmp_path, monkeypatch):
    module = _load_script("serve_cloud_problem_test", "serve_cloud_lessons.py")
    cloud_dir = _make_cloud(tmp_path / "cloud")
    monkeypatch.delenv("CLOUD_PROBLEM_UPLOAD_TOKEN", raising=False)
    monkeypatch.setenv("CLOUD_PROBLEM_AUTO_REVIEW", "1")
    app = module.create_app(cloud_dir, "bucket", "tcb", 600)
    client = TestClient(app)

    uploaded = client.post("/v1/problem-lessons/contribute", json=_payload()).json()
    assert uploaded["ok"] is True
    assert uploaded["duplicate"] is False
    assert uploaded["review_status"] == "approved"
    entry = uploaded["lesson"]
    assert entry["content_type"] == "problem"
    assert entry["published"] is True
    digest = uploaded["lesson"]["question_hash"]

    resolved = client.get(
        "/v1/problem-lessons/resolve",
        params={"q": QUESTION, "question_hash": digest},
    ).json()
    assert resolved["hit"] is True
    assert resolved["match"] == "exact"
    assert resolved["source"] == "question_bank"
    assert resolved["needs_generation"] is False
    assert resolved["lesson"]["lesson_id"] == f"problem:{digest}"

    # A punctuation/whitespace variant still matches the exact canonical hash.
    variant = client.get(
        "/v1/problem-lessons/resolve",
        params={"q": "解方程: 3x+7=32-2x, 求x的值"},
    ).json()
    assert variant["hit"] is True

    player = client.get(resolved["player_path"])
    assert player.status_code == 200
    assert 'id="player"' in player.text
    assert "__LESSON__" in player.text

    # Duplicate upload is idempotent and does not create another version.
    again = client.post("/v1/problem-lessons/contribute", json=_payload()).json()
    assert again["duplicate"] is True
    catalog = json.loads((cloud_dir / "catalog.json").read_text(encoding="utf-8"))
    assert len([l for l in catalog["lessons"] if l["content_type"] == "problem"]) == 1

    # The knowledge catalog endpoint must not absorb problem lessons.
    listed = client.get("/v1/lessons").json()
    assert listed["total"] == 0
    assert client.get("/v1/lessons", params={"include_problem": True}).json()["total"] == 1


def test_cloud_problem_review_gate_and_admin_actions(tmp_path, monkeypatch):
    module = _load_script("serve_cloud_problem_review_test", "serve_cloud_lessons.py")
    cloud_dir = _make_cloud(tmp_path / "cloud")
    monkeypatch.setenv("CLOUD_PROBLEM_AUTO_REVIEW", "0")
    monkeypatch.setenv("CLOUD_PROBLEM_UPLOAD_TOKEN", "up-secret")
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "admin-secret")
    app = module.create_app(cloud_dir, "bucket", "tcb", 600)
    client = TestClient(app)

    # Upload token is enforced when configured.
    denied = client.post("/v1/problem-lessons/contribute", json=_payload())
    assert denied.status_code == 401
    uploaded = client.post(
        "/v1/problem-lessons/contribute",
        json=_payload(),
        headers={"x-upload-token": "up-secret"},
    ).json()
    assert uploaded["review_status"] == "pending"
    lesson_id = uploaded["lesson"]["lesson_id"]

    # Pending uploads are not visible to matching.
    miss = client.get("/v1/problem-lessons/resolve", params={"q": QUESTION}).json()
    assert miss["hit"] is False

    assert client.get("/v1/problem-lessons/review").status_code == 401
    pending = client.get(
        "/v1/problem-lessons/review",
        params={"status": "pending"},
        headers={"x-admin-token": "admin-secret"},
    ).json()
    assert pending["total"] == 1

    approved = client.post(
        f"/v1/problem-lessons/{lesson_id}/review",
        json={"action": "approve", "note": "ok"},
        headers={"x-admin-token": "admin-secret"},
    ).json()
    assert approved["lesson"]["published"] is True
    hit = client.get("/v1/problem-lessons/resolve", params={"q": QUESTION}).json()
    assert hit["hit"] is True

    revoked = client.post(
        f"/v1/problem-lessons/{lesson_id}/review",
        json={"action": "revoke"},
        headers={"x-admin-token": "admin-secret"},
    ).json()
    assert revoked["lesson"]["published"] is False
    assert client.get("/v1/problem-lessons/resolve", params={"q": QUESTION}).json()["hit"] is False


def test_cloud_solution_contribute_requires_upload_token(tmp_path, monkeypatch):
    """solutions/contribute 与 problem-lessons/contribute 对齐：配置上传令牌后
    必须鉴权（修复安全不一致）；管理员令牌作为更高权限也可通过（安全超集，
    管理工具 solution_bank_admin.py 只携带 x-admin-token）。"""
    module = _load_script("serve_cloud_solution_token_test", "serve_cloud_lessons.py")
    cloud_dir = _make_cloud(tmp_path / "cloud")
    monkeypatch.setenv("CLOUD_PROBLEM_UPLOAD_TOKEN", "up-secret")
    monkeypatch.setenv("CLOUD_SOLUTION_ADMIN_TOKEN", "admin-secret")
    app = module.create_app(cloud_dir, "bucket", "tcb", 600)
    client = TestClient(app)

    payload = {
        "question_text": "解方程：x + 1 = 2，求 x。",
        "answer": "x=1",
        "solution_text": "移项得 x = 2 - 1 = 1。",
    }
    # 无 token：401
    assert client.post("/v1/solutions/contribute", json=payload).status_code == 401
    # 错误 token：401
    wrong = client.post(
        "/v1/solutions/contribute", json=payload,
        headers={"x-upload-token": "nope"},
    )
    assert wrong.status_code == 401
    # 正确 upload token：200，且非管理员一律 pending
    uploaded = client.post(
        "/v1/solutions/contribute", json=payload,
        headers={"x-upload-token": "up-secret"},
    ).json()
    assert uploaded["ok"] is True
    assert uploaded["solution"]["status"] == "pending"
    # 管理员令牌也可通过，且可直接 verified
    admin_payload = dict(payload, status="verified",
                         verification_method="auto-check")
    via_admin = client.post(
        "/v1/solutions/contribute", json=admin_payload,
        headers={"x-admin-token": "admin-secret"},
    ).json()
    assert via_admin["ok"] is True
    assert via_admin["solution"]["status"] == "verified"


def test_cloud_solution_contribute_open_when_token_unconfigured(tmp_path, monkeypatch):
    """未配置上传令牌时保持开放（本地/内网联调用法，向后兼容）。"""
    module = _load_script("serve_cloud_solution_open_test", "serve_cloud_lessons.py")
    cloud_dir = _make_cloud(tmp_path / "cloud")
    monkeypatch.delenv("CLOUD_PROBLEM_UPLOAD_TOKEN", raising=False)
    monkeypatch.delenv("FACTORY_UPLOAD_TOKEN", raising=False)
    app = module.create_app(cloud_dir, "bucket", "tcb", 600)
    client = TestClient(app)
    resp = client.post("/v1/solutions/contribute", json={
        "question_text": "1+1=?",
        "answer": "2",
        "solution_text": "1+1=2",
    })
    assert resp.status_code == 200
    assert resp.json()["solution"]["status"] == "pending"


def test_cloud_problem_validation_and_figure_hash(tmp_path, monkeypatch):
    module = _load_script("serve_cloud_problem_validate_test", "serve_cloud_lessons.py")
    cloud_dir = _make_cloud(tmp_path / "cloud")
    monkeypatch.setenv("CLOUD_PROBLEM_AUTO_REVIEW", "1")
    monkeypatch.delenv("CLOUD_PROBLEM_UPLOAD_TOKEN", raising=False)
    app = module.create_app(cloud_dir, "bucket", "tcb", 600)
    client = TestClient(app)

    # Missing player mount / external script are rejected.
    bad = client.post(
        "/v1/problem-lessons/contribute",
        json=_payload(html="<html><body>not a lesson page</body></html>"),
    )
    assert bad.status_code == 400
    external = client.post(
        "/v1/problem-lessons/contribute",
        json=_payload(
            html='<!doctype html><html><body><div id="player"></div>'
            '<script src="https://evil.test/x.js"></script></body></html>'
        ),
    )
    assert external.status_code == 400

    # Figure hash must match both ways.
    fig_question = "如图，求阴影部分的面积。"
    uploaded = client.post(
        "/v1/problem-lessons/contribute",
        json=_payload(fig_question, figure_hash="fig-aaa"),
    ).json()
    assert uploaded["review_status"] == "approved"
    assert client.get(
        "/v1/problem-lessons/resolve",
        params={"q": fig_question, "figure_hash": "fig-aaa"},
    ).json()["hit"] is True
    assert client.get(
        "/v1/problem-lessons/resolve",
        params={"q": fig_question, "figure_hash": "fig-bbb"},
    ).json()["hit"] is False
    assert client.get(
        "/v1/problem-lessons/resolve", params={"q": fig_question}
    ).json()["hit"] is False

    # Supplied hash mismatch is rejected.
    bad_hash = client.post(
        "/v1/problem-lessons/contribute",
        json={**_payload("计算：1+2+3+4。"), "question_hash": "deadbeef"},
    )
    assert bad_hash.status_code == 409


def test_cloud_worker_problem_methods_with_fake_storage(tmp_path):
    module = _load_script("cloud_factory_problem_test", "cloud_factory_worker.py")

    class FakeStorage:
        def __init__(self) -> None:
            self.uploads: dict[str, bytes] = {}
            self.signed: list[list[str]] = []

        def upload(self, src: Path, key: str, *, content_type: str = "", cache_control: str | None = None):
            self.uploads[key] = Path(src).read_bytes()

        def download(self, key: str, dest: Path) -> bool:
            data = self.uploads.get(key)
            if data is None:
                return False
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return True

        def sign(self, keys: list[str], ttl: int | None = None) -> dict[str, str]:
            self.signed.append(list(keys))
            return {key: f"https://storage.test/{key}" for key in keys}

    worker = module.Worker.__new__(module.Worker)
    worker.cfg = SimpleNamespace(
        home=tmp_path,
        problem_auto_review=True,
        upload_token="",
        sign_ttl=600,
    )
    worker.storage = FakeStorage()
    worker.catalog = {"schema_version": 2, "lessons": [], "engines": []}
    import threading

    worker.knowledge_lock = threading.RLock()
    worker.catalog_lock = threading.RLock()
    worker.save_catalog = lambda: None

    uploaded = module.Worker.submit_problem_lesson(worker, _payload())
    assert uploaded["ok"] is True
    assert uploaded["review_status"] == "approved"
    assert len(worker.storage.uploads) == 3
    lesson = uploaded["lesson"]
    assert lesson["lesson_id"].startswith("problem:")
    assert isinstance(lesson.get("assets"), list)

    hit = module.Worker.resolve_problem_lesson(worker, q=QUESTION)
    assert hit["hit"] is True
    assert hit["player_path"].startswith("/v1/lessons/problem_")

    # Knowledge catalog rows don't include problem contributions.
    assert module.Worker.public_lesson_rows(worker) == []

    player_html = module.Worker.public_player_html(worker, lesson)
    assert 'id="player"' in player_html
    assert "__LESSON__" in player_html
    assert "data-lk-storage-shim" in player_html
    assert "location.replace" not in player_html
    # Serving the HTML itself requires no object-storage signature.
    assert not worker.storage.signed

    # Admin revoke removes it from matching.
    module.Worker.review_problem_lesson(worker, lesson["lesson_id"], "revoke")
    assert module.Worker.resolve_problem_lesson(worker, q=QUESTION)["hit"] is False

    # Re-approving makes it visible again.
    module.Worker.review_problem_lesson(worker, lesson["lesson_id"], "approve")
    assert module.Worker.resolve_problem_lesson(worker, q=QUESTION)["hit"] is True


def _video_admin_worker(module, tmp_path):
    import threading
    from types import SimpleNamespace

    class FakeStorage:
        def __init__(self) -> None:
            self.uploads: dict[str, bytes] = {}
            self.signed: list[list[str]] = []

        def upload(self, src: Path, key: str, *, content_type: str = "", cache_control: str | None = None):
            self.uploads[key] = Path(src).read_bytes()

        def download(self, key: str, dest: Path) -> bool:
            if not key.endswith("lesson.html"):
                return False
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(
                '<!doctype html><html><head><meta charset="utf-8"><title>题</title></head>'
                '<body><div id="player"></div><script>window.__LESSON__="ok";</script></body></html>',
                encoding="utf-8",
            )
            return True

        def sign(self, keys: list[str], ttl: int | None = None) -> dict[str, str]:
            self.signed.append(list(keys))
            return {key: f"https://storage.test/{key}" for key in keys}

    worker = module.Worker.__new__(module.Worker)
    cfg = SimpleNamespace(
        home=tmp_path,
        skip_upload=True,
        publish=True,
        admin_token="secret-admin",
        model="test-model",
        catalog_path=tmp_path / "catalog.json",
        catalog_key="factory/catalog.json",
        state_path=tmp_path / "state.json",
        state_key="factory/state.json",
        storage_base_url="https://storage.test",
        gateway_url="https://gateway.test",
        sign_ttl=600,
        problem_auto_review=True,
    )
    worker.cfg = cfg
    worker.storage = FakeStorage()
    worker.knowledge_lock = threading.RLock()
    worker.catalog_lock = threading.RLock()
    worker._asset_cache = {}
    worker._asset_cache_lock = threading.Lock()
    worker._public_cache = {}
    worker._public_cache_lock = threading.Lock()
    worker._graph_summary_cache = None
    worker._snapshot_cache = None
    worker._snapshot_release_lock = threading.Lock()
    worker._snapshot_release_event = threading.Event()
    worker._snapshot_release_stop = threading.Event()
    worker._snapshot_release_thread_started = False
    worker._textbook_evidence_cache = None
    worker._textbook_structure_cache = None
    worker._lesson_audits = {}
    worker._admin_save_lock = threading.RLock()
    worker._state_save_lock = threading.RLock()
    worker._solutions_lock = threading.RLock()
    worker._solutions_index = None
    worker._solution_card_versions = {}
    worker.prereq_lookup = {}
    worker._match_cards = []
    worker.cards = []
    worker.ready = True
    worker.admin = {"cards": {}, "kps": {}}
    worker.cards_by_id = {}
    worker.kps_by_id = {}
    worker.kps_order = []
    worker.card_versions = {}
    worker.state = {
        "lessons": {
            "math-003": {"status": "done"},
            "math-004": {"status": "running"},
        }
    }
    worker.catalog = {
        "schema_version": 2,
        "engines": [],
        "lessons": [
            {
                "lesson_id": "math-003:standard",
                "version": 1,
                "lesson_key": "sha256:aaa111",
                "title": "一元一次方程微课",
                "subject": "math",
                "grade": "七年级",
                "chapter": "一元一次方程",
                "card_id": "math-003",
                "kp_ids": ["math-003"],
                "primary_kp": "math-003",
                "content_type": "knowledge",
                "duration_s": 96,
                "scene_count": 6,
                "format": "remotion-external",
                "entry": "scene.js",
                "storage_prefix": "lessons/math-003_standard/v1/aaa111/",
                "manifest": "lessons/math-003_standard/v1/aaa111/manifest.json",
                "assets": [{"path": "scene.js", "key": "lessons/math-003_standard/v1/aaa111/scene.js"}],
                "uploaded": True,
                "published": True,
                "status": "published",
                "source": "cloud_factory",
                "updated_at": "2026-12-16 10:00:00",
            },
            {
                "lesson_id": "math-004:standard",
                "version": 1,
                "lesson_key": "sha256:bbb222",
                "title": "几何微课生成中",
                "subject": "math",
                "grade": "七年级",
                "chapter": "几何",
                "card_id": "math-004",
                "content_type": "knowledge",
                "duration_s": 0,
                "scene_count": 0,
                "uploaded": True,
                "published": False,
                "status": "draft",
                "source": "cloud_factory",
                "updated_at": "2026-12-16 09:00:00",
            },
            {
                "lesson_id": "problem:abc123",
                "version": 1,
                "lesson_key": "sha256:ccc333",
                "title": "解方程 7x + 5 = 40",
                "subject": "math",
                "grade": "",
                "question": "解方程：7x + 5 = 40，求 x 的值。",
                "question_hash": "abc123",
                "content_type": "problem",
                "duration_s": 118,
                "scene_count": 7,
                "format": "remotion-html-selfcontained",
                "entry": "lesson.html",
                "storage_prefix": "lessons/problem_abc123/v1/ccc333/",
                "manifest": "lessons/problem_abc123/v1/ccc333/manifest.json",
                "assets": [
                    {"path": "lesson.html", "key": "lessons/problem_abc123/v1/ccc333/lesson.html"},
                    {"path": "meta.json", "key": "lessons/problem_abc123/v1/ccc333/meta.json"},
                ],
                "uploaded": True,
                "published": False,
                "status": "review_pending",
                "review_status": "pending",
                "source": "user_upload",
                "updated_at": "2026-12-16 11:00:00",
            },
        ],
    }
    return worker


def test_video_admin_list_filters_detail_and_preview_token(tmp_path):
    module = _load_script("cloud_factory_video_admin_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)

    listed = module.Worker.list_video_lessons(worker, limit=10)
    assert listed["ok"] is True
    assert listed["total"] == 3
    assert listed["stats"]["knowledge"] == 2
    assert listed["stats"]["problem"] == 1
    assert listed["stats"]["published"] == 1
    assert listed["stats"]["generating"] == 1
    assert listed["stats"]["pending"] == 1
    ids = [item["lesson_id"] for item in listed["items"]]
    assert ids[0] == "problem:abc123"  # newest first

    problems = module.Worker.list_video_lessons(worker, content_type="problem")
    assert [r["lesson_id"] for r in problems["items"]] == ["problem:abc123"]
    pending = module.Worker.list_video_lessons(worker, status="pending")
    assert [r["lesson_id"] for r in pending["items"]] == ["problem:abc123"]
    searched = module.Worker.list_video_lessons(worker, q="7x")
    assert [r["lesson_id"] for r in searched["items"]] == ["problem:abc123"]

    detail = module.Worker.video_lesson_detail(worker, "problem:abc123")
    assert detail["ok"] is True
    assert detail["lesson"]["content_type"] == "problem"
    assert detail["meta"]["question"] == "解方程：7x + 5 = 40，求 x 的值。"
    assert detail["preview_url"].startswith("/v1/lessons/problem_abc123/player?preview_token=")
    assert detail["public_url"] == ""
    token = detail["preview_url"].split("preview_token=", 1)[1]
    assert module.Worker.verify_preview_token(worker, "problem:abc123", token) is True
    assert module.Worker.verify_preview_token(worker, "problem:other", token) is False
    assert module.Worker.verify_preview_token(worker, "problem:abc123", token[:-1] + "x") is False

    # Safe id lookup works too.
    detail_safe = module.Worker.video_lesson_detail(worker, "math-003_standard")
    assert detail_safe["lesson"]["lesson_id"] == "math-003:standard"
    assert detail_safe["public_url"].endswith("/v1/lessons/math-003_standard/player")
    assert detail_safe["preview_url"].startswith("/v1/lessons/math-003_standard/player?preview_token=")


def test_video_admin_actions_for_knowledge_and_problem(tmp_path):
    module = _load_script("cloud_factory_video_actions_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)
    regenerated: list[str] = []
    worker.regenerate_lesson = lambda cid: regenerated.append(cid)

    # Knowledge: unpublish -> publish -> delete -> restore -> regenerate.
    out = module.Worker.video_lesson_action(worker, "math-003:standard", "unpublish", "manual")
    assert out["lesson"]["published"] is False and out["lesson"]["status"] == "draft"
    assert out["lesson"]["manual_unpublished"] is True
    out = module.Worker.video_lesson_action(worker, "math-003:standard", "publish")
    assert out["lesson"]["published"] is True and out["lesson"]["status"] == "published"
    assert "manual_unpublished" not in out["lesson"]
    out = module.Worker.video_lesson_action(worker, "math-003:standard", "regenerate")
    assert out["ok"] is True and regenerated == ["math-003"]
    out = module.Worker.video_lesson_action(worker, "math-003:standard", "delete", "测试删除")
    assert out["lesson"]["deleted"] is True and out["lesson"]["published"] is False
    assert out["lesson"]["status"] == "deleted"
    deleted = module.Worker.list_video_lessons(worker, status="deleted")
    assert [r["lesson_id"] for r in deleted["items"]] == ["math-003:standard"]
    out = module.Worker.video_lesson_action(worker, "math-003:standard", "restore")
    assert out["lesson"]["deleted"] is False and out["lesson"]["status"] == "draft"
    assert out["lesson"]["manual_unpublished"] is True

    # Problem: pending -> approve/publish -> unpublish -> reject -> restore review -> delete.
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "publish", "ok")
    assert out["lesson"]["published"] is True
    assert out["lesson"]["review_status"] == "approved"
    assert out["lesson"]["status"] == "published"
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "unpublish")
    assert out["lesson"]["published"] is False and out["lesson"]["status"] == "draft"
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "reject", "bad")
    assert out["lesson"]["review_status"] == "rejected" and out["lesson"]["published"] is False
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "approve", "fixed")
    assert out["lesson"]["review_status"] == "approved" and out["lesson"]["published"] is True
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "delete")
    assert out["lesson"]["deleted"] is True and out["lesson"]["published"] is False
    out = module.Worker.video_lesson_action(worker, "problem:abc123", "restore")
    assert out["lesson"]["deleted"] is False and out["lesson"]["published"] is False

    # Unsupported action for its type fails cleanly.
    try:
        module.Worker.video_lesson_action(worker, "problem:abc123", "regenerate")
    except module.ProblemLessonError as exc:
        assert exc.status == 400
    else:
        raise AssertionError("problem regenerate should be rejected")


def test_knowledge_resolve_never_returns_problem_lesson(tmp_path):
    """A problem lesson carries card_id for alignment, but /v1/resolve is knowledge-only."""
    module = _load_script("cloud_factory_knowledge_resolve_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)
    worker.cards_by_id = {"math-003": {"id": "math-003", "title": "方程"}}
    worker._card_review_status = lambda cid: "approved"  # type: ignore[method-assign]
    problem = [r for r in worker.catalog["lessons"] if r["lesson_id"] == "problem:abc123"][0]
    problem.update({
        "card_id": "math-003",
        "published": True,
        "review_status": "approved",
        "status": "published",
        "version": 9,
    })
    resolved = module.Worker.public_resolve(worker, card_id="math-003")
    assert resolved["hit"] is True
    assert resolved["lesson"]["lesson_id"] == "math-003:standard"


def test_deleted_problem_lesson_can_be_recontributed_as_new_version(tmp_path):
    module = _load_script("cloud_factory_problem_recontribute_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)
    worker.catalog = {"schema_version": 2, "engines": [], "lessons": []}
    first = module.Worker.submit_problem_lesson(worker, _payload())
    assert first["ok"] is True and first["duplicate"] is False
    assert first["lesson"]["version"] == 1
    lesson_id = first["lesson"]["lesson_id"]
    module.Worker.video_lesson_action(worker, lesson_id, "delete")
    second = module.Worker.submit_problem_lesson(worker, _payload())
    assert second["ok"] is True and second["duplicate"] is False
    assert second["lesson"]["version"] == 2
    assert not second["lesson"].get("deleted")


def test_auto_publish_skips_problem_and_deleted_lessons(tmp_path):
    module = _load_script("cloud_factory_video_auto_publish_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)
    worker.cards_by_id = {"math-003": {"id": "math-003"}}
    worker._card_review_status = lambda cid: "approved"  # type: ignore[method-assign]
    # Problem lesson shares the same card_id; auto-publish must not touch it.
    problem = [r for r in worker.catalog["lessons"] if r["lesson_id"] == "problem:abc123"][0]
    problem["card_id"] = "math-003"
    deleted = worker.catalog["lessons"][0]
    deleted["deleted"] = True
    deleted["published"] = False
    # 存量课件已带教材审计标记，避免测试把「首次补标记」误算成发布变更。
    for entry in worker.catalog["lessons"]:
        entry.setdefault("textbook_status", "no_evidence")
        entry.setdefault("textbook_publish_allowed", True)
    changed = module.Worker.auto_publish_catalog(worker)
    assert changed == 0
    assert problem["published"] is False
    assert deleted["published"] is False


def test_video_admin_http_routes_and_preview_player(tmp_path):
    """Exercise admin list/detail/action routes and signed admin preview page."""
    import http.client
    import json
    import threading
    from http.server import ThreadingHTTPServer

    module = _load_script("cloud_factory_video_http_test", "cloud_factory_worker.py")
    worker = _video_admin_worker(module, tmp_path)
    module.ACTIVE_WORKER = worker
    server = ThreadingHTTPServer(("127.0.0.1", 0), module._HealthHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    headers = {"X-Admin-Token": "secret-admin"}
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/admin/api/video-lessons?type=problem", headers=headers)
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert data["total"] == 1
        assert data["items"][0]["lesson_id"] == "problem:abc123"

        conn.request(
            "GET",
            "/admin/api/video-lessons/problem%3Aabc123",
            headers=headers,
        )
        resp = conn.getresponse()
        detail = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        preview = detail["preview_url"]
        assert preview.startswith("/v1/lessons/problem_abc123/player?preview_token=")

        # Admin preview works before approval/publication.
        conn.request("GET", preview)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        assert resp.status == 200
        assert resp.getheader("Content-Type") == "text/html; charset=utf-8"
        assert 'id="player"' in body
        assert "data-lk-storage-shim" in body
        assert "location.replace" not in body
        # Without a valid token an unpublished problem lesson stays hidden.
        conn.request("GET", "/v1/lessons/problem_abc123/player")
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 404

        conn.request(
            "POST",
            "/admin/api/video-lessons/problem%3Aabc123/action",
            body=json.dumps({"action": "publish", "note": "ok"}),
            headers={**headers, "Content-Type": "application/json"},
        )
        resp = conn.getresponse()
        action = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert action["lesson"]["published"] is True
        assert action["lesson"]["review_status"] == "approved"

        # Published lesson is now reachable publicly.
        conn.request("GET", "/v1/lessons/problem_abc123/player")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        assert resp.status == 200
        assert resp.getheader("Content-Type") == "text/html; charset=utf-8"
        assert 'id="player"' in body
        assert "data-lk-storage-shim" in body
        assert "location.replace" not in body
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        module.ACTIVE_WORKER = None
