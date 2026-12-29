"""Local-only feature switch defaults and override behavior."""

from __future__ import annotations

import asyncio
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import knowledge_cards
from deeptutor.services import feature_flags, problem_lesson_bank, solution_bank


def _clear_flag_env(monkeypatch) -> None:
    for key in feature_flags._ENV_KEYS.values():
        monkeypatch.delenv(key, raising=False)


def test_local_only_defaults(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    flags = feature_flags.feature_flags(tmp_path)
    assert flags == {
        "knowledge_micro_lessons": False,
        "cloud_courseware_share": False,
        "problem_video_lesson_ui": True,
        "problem_video_lesson_generation": True,
        "teacher_review_mode": False,
        "subject_playbooks": True,
        "tutor_practice_center": True,
        "tutor_learning_plan": True,
        "tutor_books": False,
        "tutor_reading_center": True,
        "tutor_writing": False,
        "tutor_audio_review": True,
        "tutor_experiments": False,
        "tutor_materials": True,
    }
    payload = feature_flags.public_feature_flags(tmp_path)
    assert payload["features"] == flags
    assert payload["config_issues"] == []


def test_file_and_env_overrides(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    (tmp_path / "linkey_features.json").write_text(
        json.dumps(
            {
                "knowledge_micro_lessons": True,
                "problem_video_lesson_ui": True,
                "problem_video_lesson_generation": False,
            }
        ),
        encoding="utf-8",
    )
    flags = feature_flags.feature_flags(tmp_path)
    assert flags["knowledge_micro_lessons"] is True
    assert flags["problem_video_lesson_ui"] is True
    assert flags["problem_video_lesson_generation"] is False
    assert flags["cloud_courseware_share"] is False

    monkeypatch.setenv("LINKEY_ENABLE_PROBLEM_VIDEO_LESSON_GENERATION", "1")
    assert feature_flags.feature_enabled("problem_video_lesson_generation", tmp_path) is True


def test_cloud_bases_disabled_until_switched_on(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    (tmp_path / "cloud_lessons_api.txt").write_text("http://cloud.test", encoding="utf-8")
    monkeypatch.setenv("CLOUD_LESSONS_API", "http://cloud.test")
    assert solution_bank.cloud_service_base() == ""
    assert problem_lesson_bank.cloud_base() == ""
    assert knowledge_cards.cloud_lessons_base() == ""

    monkeypatch.setenv("LINKEY_ENABLE_CLOUD_COURSEWARE_SHARE", "1")
    assert solution_bank.cloud_service_base() == "http://cloud.test"
    assert problem_lesson_bank.cloud_base() == "http://cloud.test"
    assert knowledge_cards.cloud_lessons_base() == "http://cloud.test"


def test_micro_lesson_endpoints_disabled_by_default(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    app = FastAPI()
    app.include_router(knowledge_cards.router, prefix="/api")
    client = TestClient(app)
    match = client.get("/api/knowledge-cards/builtin-lessons/match", params={"q": "解方程 2x+3=7"}).json()
    assert match["hit"] is False and match["disabled"] is True
    library = client.get("/api/knowledge-cards/library").json()
    assert library["disabled"] is True and library["groups"] == []


def test_knowledge_sync_is_disabled_in_local_mode(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("CLOUD_LESSONS_API", "http://cloud.test")
    from deeptutor.services.knowledge_sync import sync_from_cloud, sync_status

    status = sync_status(tmp_path)
    assert status["enabled"] is False and status["mode"] == "local-only"
    result = asyncio.run(sync_from_cloud(home=tmp_path))
    assert result["ok"] is False and result["disabled"] is True


def test_public_feature_endpoint(monkeypatch, tmp_path) -> None:
    _clear_flag_env(monkeypatch)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    from deeptutor.api.routers.system import router

    app = FastAPI()
    app.include_router(router, prefix="/api/system")
    res = TestClient(app).get("/api/system/features").json()
    assert res["ok"] is True
    assert res["features"]["cloud_courseware_share"] is False
    assert res["features"]["problem_video_lesson_generation"] is True

def test_materials_opt_out(monkeypatch, tmp_path):
    _clear_flag_env(monkeypatch)
    (tmp_path / "linkey_features.json").write_text('{"tutor_materials":false}')
    assert not feature_flags.public_feature_flags(tmp_path)["features"]["tutor_materials"]
