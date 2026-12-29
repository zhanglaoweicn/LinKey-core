"""Offline homework tests must not depend on a developer's local lessons."""
import json

import pytest


@pytest.fixture
def sample_builtin_lesson(tmp_path, monkeypatch):
    from deeptutor.services.knowledge_cards import store

    root = tmp_path / "knowledge" / "lessons"
    lesson = root / "math-003" / "lesson.html"
    lesson.parent.mkdir(parents=True)
    lesson.write_text("<html>Example</html>", encoding="utf-8")
    manifest = {"lessons": {"math-003": {"path": "math-003/lesson.html", "subject": "math"}}}
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(store, "lessons_root", lambda home=None: root)
    return lesson
