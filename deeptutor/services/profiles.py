"""本地学习档案（多孩子共用一台电脑时的身份归属，2026-11-18）。

不是账号系统：没有邮箱/密码/联网，只有一个稳定的 ``child_id`` + 昵称 +
学段。所有学习记录（打卡、错题、原卷、训练、家长视图）都按 child_id 隔离。

存储：``<runtime home>/data/user/settings/profiles.json``
```
{"version": 1, "active_id": "default",
 "profiles": [{"id": "default", "name": "我", "grade_band": "senior_high",
               "color": "coral", "created_at": 1690000000}]}
```

兼容：首次启动自动创建 id="default" 的档案，承接历史上所有 child_id
为 "default" 的数据——升级不丢记录。
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

DEFAULT_PROFILE_ID = "default"
DEFAULT_PROFILE_NAME = "我的档案"

# 每个学习档案拥有自己的教材库，避免不同孩子/年级的资料混检。
# 兼容：首次迁移时，当前激活档案继承历史全局库「教材库」，
# 其余档案获得「教材库·<档案名>」。
LEGACY_KB_NAME = "教材库"
_KB_NAME_PREFIX = f"{LEGACY_KB_NAME}·"
_FORBIDDEN_KB_CHARS = set('<>:"/\\|?*#%')
_KB_NAME_MAX = 120

# 头像底色沿用「学习作战台」的科目色板
_COLORS = ("coral", "teal", "indigo", "amber", "rose", "sky", "lime", "green")


def _path() -> Path:
    from deeptutor.runtime.home import get_runtime_home

    p = get_runtime_home() / "data" / "user" / "settings" / "profiles.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _default_band() -> str:
    try:
        from deeptutor.capabilities.k12_tutor.profile import read_grade_band

        return read_grade_band()
    except Exception:  # noqa: BLE001 — 学段缺失用默认
        return "primary_high"


def _load() -> dict[str, Any]:
    path = _path()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}

    profiles = data.get("profiles")
    if not isinstance(profiles, list):
        profiles = []
    profiles = [
        p
        for p in profiles
        if isinstance(p, dict) and str(p.get("id") or "").strip() and str(p.get("name") or "").strip()
    ]
    # 默认档案旧名「我」在头像+名字上会重复，统一成「我的档案」
    renamed = False
    for profile in profiles:
        if str(profile.get("id")) == DEFAULT_PROFILE_ID and str(profile.get("name")) == "我":
            profile["name"] = DEFAULT_PROFILE_NAME
            renamed = True

    if not profiles:
        # 首次启动 / 文件损坏：创建默认档案，承接历史 default 数据
        profiles = [
            {
                "id": DEFAULT_PROFILE_ID,
                "name": DEFAULT_PROFILE_NAME,
                "grade_band": _default_band(),
                "color": _COLORS[0],
                "created_at": int(time.time()),
                "kb_name": LEGACY_KB_NAME,
            }
        ]
        data = {"version": 1, "active_id": DEFAULT_PROFILE_ID, "profiles": profiles}
        _save(data)
        return data

    active = str(data.get("active_id") or "").strip()
    if not any(str(p["id"]) == active for p in profiles):
        active = str(profiles[0]["id"])
        data["active_id"] = active
        _save(data)
    data.setdefault("version", 1)
    data["profiles"] = profiles
    kb_named = _ensure_kb_names(data)
    if renamed or kb_named:
        _save(data)
    return data


def _save(data: dict[str, Any]) -> None:
    try:
        _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _public_profile(profile: dict[str, Any]) -> dict[str, Any]:
    from deeptutor.services.student_privacy import public
    return public(profile)


def list_payload() -> dict[str, Any]:
    data = _load()
    profiles = sorted(
        data.get("profiles") or [],
        key=lambda p: (str(p.get("id")) != DEFAULT_PROFILE_ID, int(p.get("created_at") or 0)),
    )
    return {"profiles": [_public_profile(p) for p in profiles], "active_id": data.get("active_id") or DEFAULT_PROFILE_ID}


def resolve(child_id: str | None) -> str:
    """请求没带 child_id 时回退到当前激活档案。"""
    clean = str(child_id or "").strip()
    if clean:
        return clean
    return str(_load().get("active_id") or DEFAULT_PROFILE_ID)


def get(child_id: str) -> dict[str, Any] | None:
    clean = str(child_id or "").strip()
    for profile in _load().get("profiles") or []:
        if str(profile.get("id")) == clean:
            return _public_profile(profile)
    return None


def grade_band_for(child_id: str) -> str:
    profile = get(child_id)
    band = str((profile or {}).get("grade_band") or "")
    return band or _default_band()


def kb_name_for(child_id: str | None = None) -> str:
    """The isolated textbook KB for a learner profile."""
    profile = get(resolve(child_id))
    return str((profile or {}).get("kb_name") or LEGACY_KB_NAME)


def textbook_edition_for(child_id: str | None = None) -> str:
    """Selected textbook edition for a learner profile ('' when unspecified)."""
    profile = get(resolve(child_id))
    raw = str((profile or {}).get("textbook_edition") or "").strip()
    if not raw:
        return ""
    try:
        from deeptutor.services.teaching_policy import normalize_edition

        return normalize_edition(raw)
    except Exception:  # noqa: BLE001
        return raw


def _normalize_name(raw: str) -> str:
    return str(raw or "").strip()[:12]


def _kb_name_taken(profiles: list[dict[str, Any]], name: str, *, exclude: str = "") -> bool:
    target = name.strip().lower()
    return any(
        str(p.get("kb_name") or "").strip().lower() == target
        and str(p.get("id")) != exclude
        for p in profiles
    )


def _new_kb_name(profiles: list[dict[str, Any]], profile: dict[str, Any]) -> str:
    raw = f"{_KB_NAME_PREFIX}{str(profile.get('name') or '').strip()}"
    cleaned = "".join("-" if ch in _FORBIDDEN_KB_CHARS else ch for ch in raw).strip()
    cleaned = cleaned[:_KB_NAME_MAX] or LEGACY_KB_NAME
    candidate = cleaned
    n = 2
    while _kb_name_taken(profiles, candidate, exclude=str(profile.get("id"))):
        suffix = f" ({n})"
        candidate = cleaned[: _KB_NAME_MAX - len(suffix)] + suffix
        n += 1
    return candidate


def _ensure_kb_names(data: dict[str, Any]) -> bool:
    """Give every profile a stable KB name without changing its materials.

    Existing installs share one global 「教材库」. The first time this runs we
    hand that library to the active profile (preserving everything already
    ingested), then give the other profiles their own isolated libraries.
    """
    profiles = data.get("profiles") or []
    changed = False
    legacy_taken = any(
        str(p.get("kb_name") or "").strip() == LEGACY_KB_NAME for p in profiles
    )
    if not legacy_taken:
        active = str(data.get("active_id") or "")
        target = next(
            (
                p
                for p in profiles
                if str(p.get("id")) == active and not str(p.get("kb_name") or "").strip()
            ),
            None,
        )
        if target is None:
            target = next(
                (p for p in profiles if not str(p.get("kb_name") or "").strip()),
                None,
            )
        if target is not None:
            target["kb_name"] = LEGACY_KB_NAME
            legacy_taken = True
            changed = True
    for profile in profiles:
        if not str(profile.get("kb_name") or "").strip():
            profile["kb_name"] = _new_kb_name(profiles, profile)
            changed = True
    return changed


def _name_taken(data: dict[str, Any], name: str, *, exclude: str = "") -> bool:
    target = name.strip().lower()
    return any(
        str(p.get("name") or "").strip().lower() == target
        and str(p.get("id")) != exclude
        for p in data.get("profiles") or []
    )


def create(
    name: str, grade_band: str = "", textbook_edition: str = ""
) -> tuple[dict[str, Any] | None, str]:
    data = _load()
    clean_name = _normalize_name(name)
    if not clean_name:
        return None, "请填写档案名称"
    if _name_taken(data, clean_name):
        return None, "这个档案名已经用了，换一个吧"
    band = grade_band if grade_band else _default_band()
    try:
        from deeptutor.capabilities.k12_tutor.profile import BANDS

        if band not in BANDS:
            band = _default_band()
    except Exception:  # noqa: BLE001
        pass
    edition = ""
    try:
        from deeptutor.services.teaching_policy import normalize_edition

        edition = normalize_edition(textbook_edition)
    except Exception:  # noqa: BLE001
        edition = ""
    profiles = list(data.get("profiles") or [])
    profile = {
        "id": uuid.uuid4().hex[:10],
        "name": clean_name,
        "grade_band": band,
        "textbook_edition": edition,
        "color": _COLORS[len(profiles) % len(_COLORS)],
        "created_at": int(time.time()),
    }
    profile["kb_name"] = _new_kb_name(profiles + [{"kb_name": n} for n in data.get("retired_kbs", [])], profile)
    profiles.append(profile)
    data["profiles"] = profiles
    # 新建档案即切换为当前档案：前端 TutorProfileProvider 创建后会把新档案
    # 设为 active；旧实现只改本地状态、服务端 active_id 仍是旧档案，刷新后
    # 会“切回上一个孩子”。服务端与前端保持同一语义。
    data["active_id"] = profile["id"]
    _save(data)
    return profile, ""


def update(profile_id: str, patch: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    data = _load()
    profiles = list(data.get("profiles") or [])
    for profile in profiles:
        if str(profile.get("id")) != str(profile_id):
            continue
        if "name" in patch:
            clean_name = _normalize_name(str(patch.get("name") or ""))
            if not clean_name:
                return None, "请填写档案名称"
            if _name_taken(data, clean_name, exclude=str(profile_id)):
                return None, "这个档案名已经用了，换一个吧"
            profile["name"] = clean_name
        if "grade_band" in patch:
            band = str(patch.get("grade_band") or "")
            try:
                from deeptutor.capabilities.k12_tutor.profile import BANDS

                if band in BANDS:
                    profile["grade_band"] = band
            except Exception:  # noqa: BLE001
                pass
        if "family_mode" in patch:
            if _public_profile(profile).get("student_locked"):
                return None, "需要学生本人同意才能修改。"
            mode = patch["family_mode"]
            if mode not in ("direct", "optional", "hidden", "auto"):
                return None, "请选择有效的阅读求助方式"
            profile["family_mode"] = mode
        if "textbook_edition" in patch:
            raw_edition = str(patch.get("textbook_edition") or "").strip()
            try:
                from deeptutor.services.teaching_policy import normalize_edition

                profile["textbook_edition"] = normalize_edition(raw_edition)
            except Exception:  # noqa: BLE001
                profile["textbook_edition"] = raw_edition
        if "color" in patch:
            color = str(patch.get("color") or "")
            if color in _COLORS:
                profile["color"] = color
        _save(data)
        return _public_profile(profile), ""
    return None, "档案不存在"


def activate(profile_id: str) -> tuple[dict[str, Any] | None, str]:
    data = _load()
    for profile in data.get("profiles") or []:
        if str(profile.get("id")) == str(profile_id):
            data["active_id"] = str(profile_id)
            _save(data)
            return _public_profile(profile), ""
    return None, "档案不存在"


def delete(profile_id: str) -> tuple[bool, str]:
    """删除档案（至少保留一个；默认档案不可删）。"""
    data = _load()
    profiles = list(data.get("profiles") or [])
    if len(profiles) <= 1:
        return False, "至少保留一个学习档案"
    if str(profile_id) == DEFAULT_PROFILE_ID:
        return False, "默认档案不能删除"
    if any(p["id"] == profile_id and _public_profile(p).get("student_locked") for p in profiles):
        return False, "这个档案已开启学生隐私锁。"
    remaining = [p for p in profiles if str(p.get("id")) != str(profile_id)]
    if len(remaining) == len(profiles):
        return False, "档案不存在"
    # Never reassign a removed learner's on-disk library to a namesake.
    retired = set(data.get("retired_kbs") or [])
    retired.update(p["kb_name"] for p in profiles if p not in remaining and p.get("kb_name"))
    data["retired_kbs"] = sorted(retired)
    data["profiles"] = remaining
    if str(data.get("active_id")) == str(profile_id):
        data["active_id"] = str(remaining[0].get("id"))
    _save(data)
    return True, ""


__all__ = [
    "DEFAULT_PROFILE_ID",
    "LEGACY_KB_NAME",
    "activate",
    "create",
    "delete",
    "get",
    "grade_band_for",
    "kb_name_for",
    "list_payload",
    "resolve",
    "textbook_edition_for",
    "update",
]
