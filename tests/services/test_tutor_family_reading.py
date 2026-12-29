"""Offline checks for the child-scoped reading conversation."""
from deeptutor.services.tutor_study import reading


def test_family_thread_and_other_question(tmp_path):
    owner = "family-test"
    book = reading.upload_material(owner, filename="lesson.txt", data=b"Read", home=tmp_path)
    mid = book["material_id"]

    def save(note, anchor):
        return reading.save_annotation(
            owner, mid, locator=1, note=note, source_anchor=anchor, home=tmp_path
        )

    first = save("问家长", "family:box:0.1,0.2,0.3,0.4")
    other = save("问家长", "family:box:0.5,0.1,0.2,0.2")
    for action in ("reply", "done", "again", "reply", "yes"):
        save(action, f"family:event:{first['annotation_id']}:{action}")
    save("reply", f"family:event:{other['annotation_id']}:reply")
    assert not reading.list_materials("second", home=tmp_path)
    assert reading.list_materials(owner, home=tmp_path)[0]["annotation_count"] == 2
    rows = reading.get_material(owner, mid, home=tmp_path)["annotations"]
    assert len(rows) == 8
    assert any(a["source_anchor"] == first["source_anchor"] for a in rows)
    assert reading.delete_annotation(owner, mid, first["annotation_id"], home=tmp_path)
    rows = reading.get_material(owner, mid, home=tmp_path)["annotations"]
    assert len(rows) == 2
    assert any(other["annotation_id"] in a["source_anchor"] for a in rows)


def test_family_inbox_private_notes_and_siblings(tmp_path):
    owner = "junior"
    mid = reading.upload_material(owner, filename="text.txt", data=b"demo", home=tmp_path)["material_id"]

    def add(note, anchor):
        return reading.save_annotation(owner, mid, locator=1, note=note, source_anchor=anchor, home=tmp_path)

    add("问家长", "personal:note")
    add("没看懂", "")
    assert not reading.family_inbox(owner, home=tmp_path)["books"]
    old = add("问家长", "")
    current = add("问家长 · 帮我检查", "family:ask")
    reply = add("一起看", f"family:event:{current['annotation_id']}:reply")
    assert not reading.family_inbox("second", home=tmp_path)["books"]
    inbox = reading.family_inbox(owner, home=tmp_path)
    assert not inbox["incomplete"]
    assert [a["annotation_id"] for a in inbox["books"][0]["annotations"]] == [
        item["annotation_id"] for item in [old, current, reply]
    ]


def test_hidden_profile_retains_only_personal_notes_in_views(tmp_path, monkeypatch):
    import pytest
    from deeptutor.services import profiles

    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    owner = profiles.resolve(None)
    sibling, _ = profiles.create("小青", "senior_high")
    mid = reading.upload_material(owner, filename="book.txt", data=b"demo", home=tmp_path)["material_id"]

    def add(note, anchor):
        return reading.save_annotation(owner, mid, locator=1, note=note, source_anchor=anchor, home=tmp_path)

    add("没看懂", "personal:note")
    old = add("问家长", "")
    ask = add("问家长", "family:box:0,0,1,1")
    event = "family:event:" + ask["annotation_id"] + ":reply"
    add("一起看", event)
    assert profiles.update(owner, {"family_mode": "hidden"})[0]["family_mode"] == "hidden"
    assert not profiles.update(owner, {"family_mode": "invalid"})[0]
    assert profiles.get(sibling["id"]).get("family_mode", "auto") == "auto"
    assert not reading.family_inbox(owner, home=tmp_path)["books"]
    assert reading.list_materials(owner, home=tmp_path)[0]["annotation_count"] == 1
    assert [a["note"] for a in reading.get_material(owner, mid, home=tmp_path)["annotations"]] == ["没看懂"]
    assert not reading.delete_annotation(owner, mid, old["annotation_id"], home=tmp_path)
    for anchor in ("family:ask", event, ""):
        with pytest.raises(ValueError):
            add("问家长", anchor)
    profiles.update(owner, {"family_mode": "optional"})
    assert len(reading.family_inbox(owner, home=tmp_path)["books"][0]["annotations"]) == 3
    profiles.update(owner, {"family_mode": "direct"})
    assert len(reading.get_material(owner, mid, home=tmp_path)["annotations"]) == 4


def test_student_lock_guards_profile_and_archive(tmp_path, monkeypatch):
    import pytest
    from deeptutor.services import profiles, student_privacy as privacy
    from deeptutor.capabilities.k12_tutor import profile as guardian

    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    monkeypatch.setattr(guardian, "verify_pin", lambda value: value == "382704")
    owner = profiles.resolve(None)
    other, _ = profiles.create("阿星", "junior")
    mid = reading.upload_material(other["id"], filename="test.txt", data=b"test", home=tmp_path)["material_id"]
    q = reading.save_annotation(other["id"], mid, locator=1, note="问家长", home=tmp_path)
    child = other["id"]
    def act(action, digits=""):
        return privacy.change(child, action, digits)["ok"]
    assert not act("lock", "382704")
    assert act("lock", "837162")
    assert not act("lock", "492761")
    assert not profiles.delete(child)[0]
    for mode in ("auto","direct","optional","hidden"):
        assert not profiles.update(child, {"family_mode": mode})[0]
    assert profiles.update(child, {"grade_band": "primary_low"})[0]["student_locked"]
    assert not reading.family_inbox(child, home=tmp_path)["books"]
    assert not reading.get_material(child,mid,home=tmp_path)["annotations"]
    assert not reading.list_materials(child,home=tmp_path)[0]["annotation_count"]
    assert not reading.delete_annotation(child,mid,q["annotation_id"],home=tmp_path)
    with pytest.raises(ValueError):
        reading.save_annotation(child,mid,locator=1,note="问家长",home=tmp_path)
    assert act("request") and profiles.get(child)["consent_requested"]
    assert act("decline") and not profiles.get(child)["consent_requested"]
    assert not act("approve", "382704")
    profiles.activate(owner)
    assert not act("approve", "837162")
    assert privacy.change(owner,"lock","492761")["ok"]
    assert profiles.activate(child)[0]["student_locked"]
    assert not act("approve","492761")
    assert "837162" not in str(profiles.list_payload())
    assert act("approve","837162")
    assert profiles.get(child)["family_mode"] == "optional"
    assert reading.family_inbox(child, home=tmp_path)["books"]
    assert profiles.get(owner)["student_locked"]


def test_student_lock_cooldown_survives_profile_switch(tmp_path, monkeypatch):
    from deeptutor.services import profiles, student_privacy as privacy
    monkeypatch.setattr(profiles, "_path", lambda: tmp_path / "profiles.json")
    owner = profiles.resolve(None)
    assert privacy.change(owner, "lock", "742935")["ok"]
    for _ in range(5):
        assert not privacy.change(owner,"approve","309247")["ok"]
    profiles.activate(owner)
    assert not privacy.change(owner, "approve", "742935")["ok"]
    assert profiles.get(owner)["student_locked"]
