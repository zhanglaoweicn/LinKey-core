from deeptutor.agents.video_lesson.beats import _subject_target, stamp_beats
from deeptutor.agents.video_lesson.narration import Clip


def stamp(block, lines, explicit=False):
    text = "".join(lines)
    scene = {"voice": "v", "blocks": [block], "frames": 330}
    if explicit:
        scene["beats"] = [{"say": lines[0], "reveal": [0], "focus": 0, "focusElement": "atom:1"},
                          {"say": lines[1], "reveal": []}]
    spec = {"scenes": [scene], "narration": [{"id": "v", "text": text}]}
    stamp_beats(spec, {"v": Clip(text, 300, [(100*i, s) for i, s in enumerate(lines)])})
    return block.get("spotSpans", [])


def test_group_or_explicit_atom():
    block = {"type": "particle", "atoms": [{"element": e} for e in "OHH"]}
    assert [s[2] for s in stamp(block, ["氧原子。", "两个氢原子。", "氢原子和氧原子。"])] == [
        "element:O", "element:H"]
    assert [s[2] for s in stamp(block, ["氢原子。", "氧原子。"], True)] == ["atom:1"]
    assert not _subject_target(block, "氢气和氧气。")


def test_map_comparison_and_duplicates():
    block = {"type": "chinaMap", "places": [{"at": "北京"}, {"at": "广州"}]}
    assert stamp(block, ["广州。", "北京。", "北京与广州。"]) == [
        [10, 110, "place:1"], [110, 210, "place:0"]]
    block["places"].append({"at": "北京"})
    assert not _subject_target(block, "北京")


def test_language_headings():
    block = {"type": "bullets", "items": ["主语：Birds", "谓语：fly"]}
    stamp(block, ["主语表示谁。", "谓语说明动作。"])
    assert block["spokenFrames"] == [10, 110]


def test_geometry_reverse_name_and_comparison():
    block = {"type": "geometry", "segments": [
        {"from": "A", "to": "D", "style": "aux"}, {"from": "B", "to": "C"}]}
    stamp(block, ["观察三角形ABC。", "作高DA。", "比较AD和BC。"])
    assert block["spokenStarts"] == {"segment:A-D": 110}
    assert _subject_target(block, "比较AD和BC。") == "pair:segment:A-D|segment:B-C"
    assert _subject_target(block, "比较BC和DA。") == "pair:segment:B-C|segment:A-D"
    assert not _subject_target(block, "比较AD和EF。")
    opening = {"type": "geometry", "segments": block["segments"]}
    stamp(opening, ["以BC为底。", "作高AD。"])
    assert "drawWindow" not in opening
    assert opening["spokenStarts"] == {"segment:A-D": 110}


def test_force_timing_and_transfer():
    from deeptutor.agents.video_lesson.beats import add_force_check
    block = {"type": "force", "forces": [
        {"id": "L", "label": "左拉力", "dir": "left", "mag": 6},
        {"id": "R", "label": "右拉力", "dir": "right", "mag": 6}]}
    stamp(block, ["观察物块。", "右拉力。", "左拉力。"])
    assert block["spokenStarts"] == {"force:R": 110, "force:L": 210}
    scene = {"blocks": [block]}
    spec = {"scenes": [scene]}
    add_force_check(spec, "zh")
    cp = scene["checkpoint"]
    assert cp["options"][cp["answer"]] == "指向左"
    add_force_check(spec, "zh")
    assert scene["checkpoint"] is cp
    scene.pop("checkpoint")
    block["forces"][1]["mag"] = 5
    add_force_check(spec, "zh")
    assert "checkpoint" not in scene
    partial = {"type": "force", "forces": block["forces"]}
    stamp(partial, ["观察物块。", "右拉力。"])
    assert "spokenStarts" not in partial
