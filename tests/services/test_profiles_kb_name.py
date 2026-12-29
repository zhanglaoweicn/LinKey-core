"""Per-profile textbook KB names.

One shared KB let a primary-school child retrieve senior-high material. Each
profile now owns an isolated library; the active profile keeps the legacy
「教材库」 on first migration so existing ingests stay reachable.
"""

from __future__ import annotations

import json

from deeptutor.services import profiles


def _use_tmp_home(monkeypatch, tmp_path):
    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    monkeypatch.setattr(profiles, "_default_band", lambda: "primary_high")


def test_fresh_install_keeps_the_legacy_library_name(monkeypatch, tmp_path):
    _use_tmp_home(monkeypatch, tmp_path)
    payload = profiles.list_payload()
    assert payload["profiles"][0]["kb_name"] == profiles.LEGACY_KB_NAME


def test_new_profile_gets_its_own_library(monkeypatch, tmp_path):
    _use_tmp_home(monkeypatch, tmp_path)
    profiles.list_payload()
    created, error = profiles.create("小明", "senior_high")
    assert error == ""
    assert created is not None
    assert created["kb_name"] == "教材库·小明"
    # The default profile keeps the legacy library.
    default = profiles.get(profiles.DEFAULT_PROFILE_ID)
    assert default is not None and default["kb_name"] == profiles.LEGACY_KB_NAME


def test_legacy_shared_library_goes_to_the_active_profile(monkeypatch, tmp_path):
    _use_tmp_home(monkeypatch, tmp_path)
    path = tmp_path / "profiles.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "active_id": "b",
                "profiles": [
                    {"id": "a", "name": "小亮", "grade_band": "middle", "color": "coral"},
                    {"id": "b", "name": "小明", "grade_band": "senior_high", "color": "teal"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    payload = profiles.list_payload()
    by_id = {p["id"]: p for p in payload["profiles"]}
    assert by_id["b"]["kb_name"] == profiles.LEGACY_KB_NAME
    assert by_id["a"]["kb_name"] == "教材库·小亮"


def test_profile_textbook_edition_can_be_created_and_updated(monkeypatch, tmp_path):
    _use_tmp_home(monkeypatch, tmp_path)
    profiles.list_payload()
    created, error = profiles.create("小红", "junior", "苏教版")
    assert error == ""
    assert created is not None
    assert created["textbook_edition"] == "sujiao"
    assert profiles.textbook_edition_for(created["id"]) == "sujiao"

    updated, error = profiles.update(created["id"], {"textbook_edition": "北师大版"})
    assert error == ""
    assert updated is not None and updated["textbook_edition"] == "beishida"
    assert profiles.textbook_edition_for(created["id"]) == "beishida"

    cleared, error = profiles.update(created["id"], {"textbook_edition": ""})
    assert error == ""
    assert cleared is not None and cleared["textbook_edition"] == ""
    assert profiles.textbook_edition_for(created["id"]) == ""
