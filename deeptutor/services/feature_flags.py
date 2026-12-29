"""Local-only feature switches for LinkTutor.

The desktop app defaults to a self-contained local mode:

- knowledge micro-lessons (cloud content) are hidden and their API entry points
  are disabled; the cloud interface remains behind switches for later rollout;
- cloud courseware sharing / knowledge sync / cloud question-bank calls are off;
- local problem-solving video courseware stays enabled (UI + generation); its
  generated artifacts are retained until the user chooses to delete them.

Overrides are intentionally simple and operator-editable:

1. ``LINKEY_ENABLE_*`` environment variables (highest priority);
2. ``$DEEPTUTOR_HOME/linkey_features.json`` with snake_case boolean keys;
3. built-in defaults.

All backend and frontend switches remain in place so a cloud/shared deployment
can re-enable the features without code changes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from deeptutor.runtime.home import get_runtime_home

DEFAULTS: dict[str, bool] = {
    "knowledge_micro_lessons": False,
    "cloud_courseware_share": False,
    "problem_video_lesson_ui": True,
    "problem_video_lesson_generation": True,
    "teacher_review_mode": False,
    "subject_playbooks": True,
    "tutor_practice_center": True,
    "tutor_learning_plan": True,
    # 复习书/协作写作暂时下线：低频且名称易误导，保留数据与代码。
    "tutor_books": False,
    "tutor_reading_center": True,
    "tutor_writing": False,
    "tutor_audio_review": True,
    # 做实验栏目暂时下线：内容与云端化链路尚未闭环，保留代码/资产待恢复。
    "tutor_experiments": False,
    # 本地资料关联与个性化教学入口，仍允许档案所在设备显式关闭。
    "tutor_materials": True,
}

_ENV_KEYS: dict[str, str] = {
    "knowledge_micro_lessons": "LINKEY_ENABLE_KNOWLEDGE_MICRO_LESSONS",
    "cloud_courseware_share": "LINKEY_ENABLE_CLOUD_COURSEWARE_SHARE",
    "problem_video_lesson_ui": "LINKEY_ENABLE_PROBLEM_VIDEO_LESSON_UI",
    "problem_video_lesson_generation": "LINKEY_ENABLE_PROBLEM_VIDEO_LESSON_GENERATION",
    "teacher_review_mode": "LINKEY_ENABLE_TEACHER_REVIEW",
    "subject_playbooks": "LINKEY_ENABLE_SUBJECT_PLAYBOOKS",
    "tutor_practice_center": "LINKEY_ENABLE_TUTOR_PRACTICE_CENTER",
    "tutor_learning_plan": "LINKEY_ENABLE_TUTOR_LEARNING_PLAN",
    "tutor_books": "LINKEY_ENABLE_TUTOR_BOOKS",
    "tutor_reading_center": "LINKEY_ENABLE_TUTOR_READING_CENTER",
    "tutor_writing": "LINKEY_ENABLE_TUTOR_WRITING",
    "tutor_audio_review": "LINKEY_ENABLE_TUTOR_AUDIO_REVIEW",
    "tutor_experiments": "LINKEY_ENABLE_TUTOR_EXPERIMENTS",
    "tutor_materials": "LINKEY_ENABLE_TUTOR_MATERIALS",
}

_CAMEL_KEYS: dict[str, str] = {
    "knowledge_micro_lessons": "knowledgeMicroLessons",
    "cloud_courseware_share": "cloudCoursewareShare",
    "problem_video_lesson_ui": "problemVideoLessonUi",
    "problem_video_lesson_generation": "problemVideoLessonGeneration",
    "teacher_review_mode": "teacherReviewMode",
    "subject_playbooks": "subjectPlaybooks",
    "tutor_practice_center": "tutorPracticeCenter",
    "tutor_learning_plan": "tutorLearningPlan",
    "tutor_books": "tutorBooks",
    "tutor_reading_center": "tutorReadingCenter",
    "tutor_writing": "tutorWriting",
    "tutor_audio_review": "tutorAudioReview",
    "tutor_experiments": "tutorExperiments",
    "tutor_materials": "tutorMaterials",
}

_CONFIG_FILE = "linkey_features.json"


def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"1", "true", "yes", "on", "enabled"}:
            return True
        if text in {"0", "false", "no", "off", "disabled"}:
            return False
    return None


def features_config_path(home: str | os.PathLike | None = None) -> Path:
    base = Path(home) if home else get_runtime_home()
    return base / _CONFIG_FILE


def _read_file_flags(home: str | os.PathLike | None) -> tuple[dict[str, bool], str, list[str]]:
    path = features_config_path(home)
    if not path.is_file():
        return {}, str(path), []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, str(path), [f"config read failed: {type(exc).__name__}"]
    if not isinstance(raw, dict):
        return {}, str(path), ["config root must be a JSON object"]
    flags: dict[str, bool] = {}
    issues: list[str] = []
    for name in DEFAULTS:
        if name in raw:
            value = _parse_bool(raw[name])
            if value is None:
                issues.append(f"invalid boolean for {name}")
            else:
                flags[name] = value
        elif _CAMEL_KEYS[name] in raw:
            value = _parse_bool(raw[_CAMEL_KEYS[name]])
            if value is None:
                issues.append(f"invalid boolean for {_CAMEL_KEYS[name]}")
            else:
                flags[name] = value
    return flags, str(path), issues


def feature_flags(home: str | os.PathLike | None = None) -> dict[str, bool]:
    """Return effective boolean flags; file overrides defaults, env overrides file."""
    flags = dict(DEFAULTS)
    file_flags, _path, _issues = _read_file_flags(home)
    flags.update(file_flags)
    for name, env_key in _ENV_KEYS.items():
        if env_key in os.environ:
            value = _parse_bool(os.environ.get(env_key))
            if value is not None:
                flags[name] = value
    return flags


def feature_enabled(name: str, home: str | os.PathLike | None = None) -> bool:
    if name not in DEFAULTS:
        raise KeyError(f"unknown feature flag: {name}")
    return bool(feature_flags(home).get(name, DEFAULTS[name]))


def public_feature_flags(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """Credential-free payload consumed by the desktop/web UI."""
    flags = feature_flags(home)
    _file_flags, path, issues = _read_file_flags(home)
    env_keys = sorted(key for key in _ENV_KEYS.values() if key in os.environ)
    return {
        "features": flags,
        "config_path": path,
        "config_issues": issues,
        "env_overrides": env_keys,
    }


__all__ = [
    "DEFAULTS",
    "feature_enabled",
    "feature_flags",
    "features_config_path",
    "public_feature_flags",
]
