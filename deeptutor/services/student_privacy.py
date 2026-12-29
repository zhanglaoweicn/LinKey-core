"""Local student consent for family reading. Never expose credentials as profile fields."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing

from deeptutor.services import profiles


def _file():
    return profiles._path().with_name("reading-consent.sqlite3")


def _connect():
    db = sqlite3.connect(_file(), timeout=5)
    db.execute("""CREATE TABLE IF NOT EXISTS consent (
        owner TEXT PRIMARY KEY COLLATE NOCASE, salt BLOB NOT NULL, secret BLOB NOT NULL,
        requested INTEGER DEFAULT 0, failures INTEGER DEFAULT 0, retry REAL DEFAULT 0
    )""")
    return db


def state(owner: str) -> tuple[bool, bool]:
    if not _file().exists():
        return False, False
    with closing(_connect()) as db:
        row = db.execute("SELECT requested FROM consent WHERE owner=?", (owner.strip(),)).fetchone()
        return row is not None, bool(row and row[0])


def public(profile: dict) -> dict:
    locked, pending = state(profile["id"])
    if not locked:
        return profile
    return {**profile, "family_mode": "hidden", "student_locked": True, "consent_requested": pending}


def _derive(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode("ascii"), salt=salt, n=32768, r=8, p=1, maxmem=67108864)


def change(owner: str, action: str, pin: str = "") -> dict:
    from deeptutor.capabilities.k12_tutor.profile import verify_pin

    def error(message):
        return {"ok": False, "error": message}

    with closing(_connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        data = profiles._load()
        profile = next((p for p in data["profiles"] if p["id"] == owner), None)
        if not profile or owner != data.get("active_id"):
            return error("学习档案已切换，请重新选择。")
        row = db.execute("SELECT salt,secret,failures,retry FROM consent WHERE owner=?", (owner,)).fetchone()
        if action in ("lock", "approve") and not (
            isinstance(pin, str) and len(pin) == 6 and pin.isascii() and pin.isdigit()
        ):
            return error("请点选 6 位数字。")
        if action == "lock":
            if row:
                return error("这个档案已经上锁，请刷新。")
            if verify_pin(pin) or len(set(pin)) == 1 or pin in ("123456", "654321"):
                return error("请换一个不容易猜到、和家长密码不同的口令。")
            salt = secrets.token_bytes(16)
            db.execute("INSERT INTO consent(owner,salt,secret) VALUES(?,?,?)",
                       (owner, salt, _derive(pin, salt)))
        elif not row:
            return error("锁定状态已改变，请刷新。")
        elif action in ("request", "decline"):
            db.execute("UPDATE consent SET requested=? WHERE owner=?", (int(action == "request"), owner))
        elif action == "approve":
            salt, secret, failures, retry = row
            if retry > time.time():
                return error("请稍后再试，锁仍然有效。")
            if not hmac.compare_digest(_derive(pin, salt), secret):
                failures += 1
                delay = min(3600, 60 * 2 ** min(6, failures - 5)) if failures >= 5 else 0
                db.execute("UPDATE consent SET failures=?,retry=? WHERE owner=?",
                           (failures, time.time()+delay, owner))
                return error("口令不对，仍然隐藏。请稍后再试。" if delay else "口令不对，仍然隐藏。")
            profile["family_mode"] = "optional"
            profiles._save(data)
            saved = next((p for p in profiles._load()["profiles"] if p["id"] == owner), {})
            if saved.get("family_mode") != "optional":
                return error("保存失败，仍然隐藏。")
            db.execute("DELETE FROM consent WHERE owner=?", (owner,))
        else:
            return error("不支持这个操作。")
    return {"ok": True}
