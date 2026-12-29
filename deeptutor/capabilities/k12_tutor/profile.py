"""K12 家庭档案存取 —— 学段档位 + 家长门 PIN（T5.1/T7.5 前置）。

存储：DEEPTUTOR_HOME/data/user/settings/k12_profile.json
    {"grade_band": "primary_high", "pin_salt": "...", "pin_hash": "..."}
PIN 是 UX 级门禁（防孩子误入家长区）；真正的安全边界是内核 auth（T7.5）。
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from pathlib import Path

BANDS = ("primary_low", "primary_high", "junior", "senior_high")
_PROFILE_FILENAME = "k12_profile.json"
_DEFAULT_BAND = "primary_high"


def _profile_path() -> Path:
    home = os.environ.get("DEEPTUTOR_HOME") or "."
    return Path(home) / "data" / "user" / "settings" / _PROFILE_FILENAME


def _read() -> dict:
    path = _profile_path()
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    return {}


def _write(data: dict) -> None:
    path = _profile_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _hash(pin: str, salt: str) -> str:
    return hashlib.sha256((salt + pin).encode()).hexdigest()


def read_grade_band() -> str:
    band = str(_read().get("grade_band", ""))
    return band if band in BANDS else _DEFAULT_BAND


def write_grade_band(band: str) -> None:
    if band not in BANDS:
        raise ValueError(f"unknown band: {band}")
    data = _read()
    data["grade_band"] = band
    _write(data)


def has_pin() -> bool:
    return bool(_read().get("pin_hash"))


def verify_pin(pin: str) -> bool:
    """未设置 PIN 时拒绝——首启必须走 setup 流程显式设置。

    2026-11-06 审计修复：此前未设置时会自动落盘默认 PIN 1234 并放行，
    知道默认码的任何人都进得了家长中心，且 has_pin 永远为真，锁屏页的
    首启判定（has_pin===false → setup）永远不触发。现在未设置 = 拒绝。
    """
    data = _read()
    salt, pin_hash = data.get("pin_salt"), data.get("pin_hash")
    if not (salt and pin_hash):
        return False
    return secrets.compare_digest(_hash(str(pin), str(salt)), str(pin_hash))


def set_pin(pin: str, old_pin: str | None = None) -> bool:
    """设置/修改 PIN。已有 PIN 时必须验证旧 PIN；4-8 位数字。"""
    if not (pin.isdigit() and 4 <= len(pin) <= 8):
        raise ValueError("PIN 须为 4-8 位数字")
    data = _read()
    if has_pin():
        if old_pin is None or not verify_pin(old_pin):
            return False
    salt = secrets.token_hex(8)
    data["pin_salt"] = salt
    data["pin_hash"] = _hash(pin, salt)
    _write(data)
    return True


# ── 家长管理项（2026-11-06：设置从 localStorage 升级为落库，换端/重装不丢） ──
# 键与 contract.ts DEFAULT_LIMITS 一致（snake_case），summary.limits 同源返回。
_LIMIT_DEFAULTS: dict[str, object] = {
    "daily_minutes": 30,
    "break_policy": "allow_once",
    "grading_strictness": "normal",
    "show_answer_policy": "parent_only",
}
_LIMIT_ENUMS = {
    "break_policy": ("allow", "allow_once", "deny"),
    "grading_strictness": ("loose", "normal", "strict"),
    "show_answer_policy": ("parent_only", "after_exhausted"),
}


def read_limits() -> dict:
    """家长管理项读取；文件缺失/字段非法时逐项回退默认档（不抛）。"""
    merged = dict(_LIMIT_DEFAULTS)
    raw = _read().get("parent_limits")
    if isinstance(raw, dict):
        minutes = raw.get("daily_minutes")
        if isinstance(minutes, int) and 10 <= minutes <= 180:
            merged["daily_minutes"] = minutes
        for key, allowed in _LIMIT_ENUMS.items():
            if raw.get(key) in allowed:
                merged[key] = raw[key]
    return merged


def write_limits(patch: dict) -> dict:
    """合并写入家长管理项；只认已知键，非法值抛 ValueError（路由转 message）。"""
    if not isinstance(patch, dict):
        raise ValueError("payload 须为对象")
    current = read_limits()
    for key, allowed in _LIMIT_ENUMS.items():
        if key in patch:
            if patch[key] not in allowed:
                raise ValueError(f"{key} 取值必须是 {'/'.join(allowed)}")
            current[key] = patch[key]
    if "daily_minutes" in patch:
        minutes = patch["daily_minutes"]
        if not isinstance(minutes, int) or not 10 <= minutes <= 180:
            raise ValueError("daily_minutes 须为 10-180 的整数")
        current["daily_minutes"] = minutes
    data = _read()
    data["parent_limits"] = current
    _write(data)
    return current
