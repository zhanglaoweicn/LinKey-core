"""LessonSpec normalization: repairs, rejections, and diagnostics."""

from __future__ import annotations

from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def _spec(**overrides):
    base = {
        "title": "测试课",
        "summary": "一句话",
        "model_limits": ["忽略空气阻力"],
        "narration": [
            {"id": "s1", "text": "第一幕。"},
            {"id": "s2", "text": "第二幕。"},
        ],
        "scenes": [
            {"voice": "s1", "frames": 180, "heading": "第一幕", "blocks": [{"type": "text", "text": "正文"}]},
            {"voice": "s2", "frames": 200, "heading": "第二幕", "blocks": [{"type": "formula", "latex": "x=1"}]},
        ],
    }
    base.update(overrides)
    return base


def _codes(result):
    return [item.code for item in result.diagnostics]


def test_valid_spec_survives_with_version():
    result = normalize_lesson_spec(_spec())
    assert result.spec is not None
    # v2（2026-12-11）只加了一个可选字段 beats，结构向后兼容。
    assert result.spec["spec_version"] == 2
    assert len(result.spec["scenes"]) == 2
    assert [line["id"] for line in result.spec["narration"]] == ["s1", "s2"]
    assert not result.error_messages()


def test_normalization_is_idempotent():
    first = normalize_lesson_spec(_spec()).spec
    assert first is not None
    second = normalize_lesson_spec(first).spec
    assert second == first


def test_unknown_block_falls_back_to_text():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{"type": "mystery", "text": "保留这句"}]},
    ]))
    assert result.spec is not None
    block = result.spec["scenes"][0]["blocks"][0]
    assert block == {"type": "text", "text": "保留这句"}
    assert "unknown-block" in _codes(result)


def test_empty_formula_is_dropped():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{"type": "formula", "latex": ""}, {"type": "text", "text": "留下"}]},
    ]))
    assert result.spec is not None
    assert len(result.spec["scenes"][0]["blocks"]) == 1
    assert result.spec["scenes"][0]["blocks"][0]["type"] == "text"
    assert "invalid-block" in _codes(result)


def test_missing_voice_is_reassigned_by_position():
    result = normalize_lesson_spec(_spec(scenes=[
        {"blocks": [{"type": "text", "text": "第一幕"}]},
        {"voice": "s2", "blocks": [{"type": "text", "text": "第二幕"}]},
    ]))
    assert result.spec is not None
    assert [scene["voice"] for scene in result.spec["scenes"]] == ["s1", "s2"]
    assert "voice-reassigned" in _codes(result)


def test_duplicate_voice_keeps_both_with_warning():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{"type": "text", "text": "A"}]},
        {"voice": "s1", "blocks": [{"type": "text", "text": "B"}]},
    ]))
    assert result.spec is not None
    assert len(result.spec["scenes"]) == 2
    assert "duplicate-voice" in _codes(result)


def test_frames_are_clamped():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "frames": 5, "blocks": [{"type": "text", "text": "A"}]},
        {"voice": "s2", "frames": 5000, "blocks": [{"type": "text", "text": "B"}]},
    ]))
    assert result.spec is not None
    assert [scene["frames"] for scene in result.spec["scenes"]] == [30, 900]
    assert _codes(result).count("frames-clamped") == 2


def test_circuit_aliases_and_wire_validation():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{
            "type": "circuit",
            "parts": [
                {"kind": "bulb", "x": 100, "y": 100},
                {"kind": "ammeter", "x": 200, "y": 100},
                {"kind": "voltmeter", "x": 300, "y": 100},
                {"kind": "wire", "points": [[0, 0], [100, 0]]},
                {"kind": "wire", "x": 1, "y": 2},
            ],
        }]},
    ]))
    assert result.spec is not None
    parts = result.spec["scenes"][0]["blocks"][0]["parts"]
    assert [part["kind"] for part in parts] == ["lamp", "meter", "meter", "wire"]
    assert parts[1]["meter"] == "A"
    assert parts[2]["meter"] == "V"
    assert parts[3]["points"] == [[0.0, 0.0], [100.0, 0.0]]
    assert "invalid-circuit-part" in _codes(result)


def test_table_and_bullets_are_clamped():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [
            {"type": "bullets", "items": list("1234567")},
            {"type": "table", "headers": list("abcdefgh"), "rows": [["1"], ["2"], ["3"], ["4"], ["5"]]},
        ]},
    ]))
    assert result.spec is not None
    blocks = result.spec["scenes"][0]["blocks"]
    assert len(blocks[0]["items"]) == 5
    assert len(blocks[1]["headers"]) == 6
    assert len(blocks[1]["rows"]) == 4


def test_card_warm_tone_maps_to_accent():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{"type": "card", "title": "t", "text": "x", "tone": "warm"}]},
    ]))
    assert result.spec is not None
    assert result.spec["scenes"][0]["blocks"][0]["tone"] == "accent"


def test_numberline_points_and_concept_tone():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{
            "type": "numberline", "min": 0, "max": 10,
            "points": [3, {"v": 4, "label": "x", "tone": "target"}],
        }]},
    ]))
    assert result.spec is not None
    points = result.spec["scenes"][0]["blocks"][0]["points"]
    assert points == [{"v": 3.0}, {"v": 4.0, "label": "x", "tone": "target"}]


def test_chart_values_become_series():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{
            "type": "chart", "chartType": "line",
            "labels": ["a", "b"], "values": [1, 2], "yLabel": "y",
        }]},
    ]))
    assert result.spec is not None
    block = result.spec["scenes"][0]["blocks"][0]
    assert block["series"] == [{"label": "", "values": [1.0, 2.0]}]
    assert block["labels"] == ["a", "b"]


def test_unused_narration_is_dropped():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{"type": "text", "text": "A"}]},
    ]))
    assert result.spec is not None
    assert [line["id"] for line in result.spec["narration"]] == ["s1"]
    assert "unused-narration" in _codes(result)


def test_no_usable_scenes_returns_none():
    result = normalize_lesson_spec(_spec(scenes=[]))
    assert result.spec is None
    assert "missing-scenes" in _codes(result)


def test_non_object_spec_returns_none():
    result = normalize_lesson_spec("not json")
    assert result.spec is None
    assert "invalid-spec" in _codes(result)


def test_numberline_keeps_a_point_at_zero():
    result = normalize_lesson_spec(_spec(scenes=[
        {"voice": "s1", "blocks": [{
            "type": "numberline", "min": -2, "max": 6, "step": 1,
            "points": [{"v": 0, "label": "0"}, {"v": 4, "label": "4"}],
            "highlight": [0, 4],
        }]},
    ]))
    assert result.spec is not None
    block = result.spec["scenes"][0]["blocks"][0]
    assert [p["v"] for p in block["points"]] == [0.0, 4.0]
    assert block["highlight"] == [0.0, 4.0]
