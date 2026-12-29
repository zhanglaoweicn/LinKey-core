"""Subject blocks: pedigree / particle / timeline / chinaMap / labeled / tree / venn.

These seven figures existed in the kit but were unreachable from the spec mode:
`lesson_spec` did not know their `type`, so the model's block fell through to
"unknown block → text" and the picture silently became a paragraph. The tests
here pin the contract each block has to satisfy before it reaches the renderer,
and pin the promise that a bad field degrades *within* the block instead of
losing the whole thing.
"""

from __future__ import annotations

from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec


def _spec(block, *, beats=None, narration="第一句。第二句。"):
    scene = {"voice": "s1", "frames": 240, "heading": "测试", "blocks": [block]}
    if beats is not None:
        scene["beats"] = beats
    return {
        "title": "测试课",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": narration}],
        "scenes": [scene],
    }


def _block(block, *, beats=None, narration="第一句。第二句。"):
    result = normalize_lesson_spec(_spec(block, beats=beats, narration=narration))
    assert result.spec is not None
    return result.spec["scenes"][0]["blocks"], [item.code for item in result.diagnostics]


def _scene(block, beats):
    result = normalize_lesson_spec(_spec(block, beats=beats))
    assert result.spec is not None
    return result.spec["scenes"][0], [item.code for item in result.diagnostics]


# ────────────────────────────────────────────────────────── pedigree (生物)


def _pedigree():
    return {
        "type": "pedigree",
        "individuals": [
            {"id": "I1", "sex": "male", "generation": 1, "order": 0, "label": "Ⅰ-1"},
            {"id": "I2", "sex": "female", "generation": 1, "order": 1, "label": "Ⅰ-2"},
            {"id": "II1", "sex": "male", "generation": 2, "order": 0, "affected": True},
        ],
        "unions": [{"parents": ["I1", "I2"], "children": ["II1"]}],
    }


def test_pedigree_keeps_people_and_unions():
    blocks, codes = _block(_pedigree())
    assert "unknown-block" not in codes
    block = blocks[0]
    assert block["type"] == "pedigree"
    assert [person["id"] for person in block["individuals"]] == ["I1", "I2", "II1"]
    assert block["individuals"][2]["affected"] is True
    assert block["unions"] == [{"parents": ["I1", "I2"], "children": ["II1"]}]


def test_pedigree_drops_a_union_that_names_an_absent_person():
    raw = _pedigree()
    raw["unions"].append({"parents": ["I1", "II9"], "children": []})
    blocks, codes = _block(raw)
    assert "pedigree-union-dropped" in codes
    assert len(blocks[0]["unions"]) == 1


def test_pedigree_drops_a_person_without_a_sex():
    raw = _pedigree()
    raw["individuals"].append({"id": "II2", "generation": 2, "order": 1})
    blocks, codes = _block(raw)
    assert "pedigree-person-dropped" in codes
    assert [person["id"] for person in blocks[0]["individuals"]] == ["I1", "I2", "II1"]


def test_pedigree_without_a_usable_person_is_dropped():
    blocks, codes = _block({"type": "pedigree", "individuals": []})
    assert "invalid-block" in codes
    assert blocks == []


def test_focus_can_name_one_person_in_a_pedigree():
    scene, codes = _scene(
        _pedigree(),
        beats=[
            {"say": "第一句。", "reveal": [0], "focus": {"block": 0, "element": "person:II1"}},
            {"say": "第二句。"},
        ],
    )
    assert scene["beats"][0]["focusElement"] == "person:II1"
    assert "beat-focus-element-dropped" not in codes


def test_focus_on_an_absent_person_falls_back_to_the_block():
    scene, codes = _scene(
        _pedigree(),
        beats=[
            {"say": "第一句。", "reveal": [0], "focus": {"block": 0, "element": "person:X9"}},
            {"say": "第二句。"},
        ],
    )
    assert "beat-focus-element-dropped" in codes
    # 退回整块指向：focus 还在，只是没有更细的 focusElement。
    assert scene["beats"][0]["focus"] == 0
    assert "focusElement" not in scene["beats"][0]


# ────────────────────────────────────────────────────────── particle (化学)


def test_particle_keeps_atoms_and_bonds():
    blocks, codes = _block({
        "type": "particle",
        "atoms": [
            {"element": "O", "x": 0, "y": 0},
            {"element": "H", "x": -70, "y": 45},
            {"element": "H", "x": 70, "y": 45},
        ],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
    })
    assert "unknown-block" not in codes
    block = blocks[0]
    assert block["type"] == "particle"
    assert len(block["atoms"]) == 3
    assert block["bonds"] == [{"from": 0, "to": 1}, {"from": 0, "to": 2}]


def test_particle_bond_to_a_missing_atom_is_dropped():
    blocks, codes = _block({
        "type": "particle",
        "atoms": [{"element": "C"}, {"element": "O"}],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 7}, {"from": "x", "to": 1}],
    })
    assert "particle-bond-dropped" in codes
    assert blocks[0]["bonds"] == [{"from": 0, "to": 1}]


def test_particle_atoms_without_coordinates_are_laid_out_in_a_row():
    # 模型经常只给元素不回给坐标；组件按坐标定包围盒，缺坐标会画出 NaN。
    blocks, _ = _block({
        "type": "particle",
        "atoms": [{"element": "C"}, {"element": "O"}, {"element": "O"}],
        "bonds": [{"from": 0, "to": 1}, {"from": 0, "to": 2}],
    })
    atoms = blocks[0]["atoms"]
    assert len({(atom["x"], atom["y"]) for atom in atoms}) == 3


def test_particle_without_atoms_is_dropped():
    blocks, codes = _block({"type": "particle", "atoms": []})
    assert "invalid-block" in codes
    assert blocks == []


# ────────────────────────────────────────────────────────── timeline (历史)


def test_timeline_sorts_events_and_derives_its_range():
    blocks, codes = _block({
        "type": "timeline",
        "events": [
            {"year": 1949, "label": "开国"},
            {"year": 1911, "label": "辛亥"},
            {"year": 1921, "label": "建党"},
        ],
    })
    assert "unknown-block" not in codes
    block = blocks[0]
    assert [event["year"] for event in block["events"]] == [1911, 1921, 1949]
    assert block["start"] <= 1911
    assert block["end"] >= 1949


def test_timeline_keeps_an_event_outside_the_declared_range():
    # 宁可把轴拉长,也不要悄悄吞掉一个事件——历史题里被吞掉的多半是关键年份。
    blocks, codes = _block({
        "type": "timeline",
        "start": 1900,
        "end": 1950,
        "events": [{"year": 1949, "label": "开国"}, {"year": 1978, "label": "改革开放"}],
    })
    assert "timeline-event-outside-range" in codes
    assert [event["year"] for event in blocks[0]["events"]] == [1949, 1978]
    assert blocks[0]["end"] >= 1978


def test_timeline_with_a_single_event_still_has_a_span():
    blocks, _ = _block({"type": "timeline", "events": [{"year": 1840, "label": "鸦片战争"}]})
    assert blocks[0]["start"] < blocks[0]["end"]


def test_timeline_without_events_is_dropped():
    blocks, codes = _block({"type": "timeline", "events": []})
    assert "invalid-block" in codes
    assert blocks == []


def test_focus_can_name_one_year_on_the_timeline():
    scene, codes = _scene(
        {"type": "timeline", "events": [{"year": 1911, "label": "辛亥"}, {"year": 1949, "label": "开国"}]},
        beats=[
            {"say": "第一句。", "reveal": [0], "focus": {"block": 0, "element": "event:1949"}},
            {"say": "第二句。"},
        ],
    )
    assert scene["beats"][0]["focusElement"] == "event:1949"
    assert "beat-focus-element-dropped" not in codes


# ────────────────────────────────────────────────────────── chinaMap (地理)


def test_china_map_keeps_known_places_and_routes():
    blocks, codes = _block({
        "type": "chinaMap",
        "places": [{"at": "瑞金", "label": "瑞金"}, {"at": "延安"}],
        "routes": [{"via": ["瑞金", "遵义", "延安"], "label": "长征"}],
    })
    assert "unknown-block" not in codes
    block = blocks[0]
    assert [place["at"] for place in block["places"]] == ["瑞金", "延安"]
    assert block["routes"][0]["via"] == ["瑞金", "遵义", "延安"]


def test_china_map_drops_a_place_the_map_does_not_know():
    # 渲染器对未知地名会抛错；spec 阶段必须先挡下,否则整片出不来。
    blocks, codes = _block({
        "type": "chinaMap",
        "places": [{"at": "瑞金"}, {"at": "瓦坎达"}],
    })
    assert "china-map-place-dropped" in codes
    assert [place["at"] for place in blocks[0]["places"]] == ["瑞金"]


def test_china_map_keeps_numeric_coordinates():
    blocks, _ = _block({
        "type": "chinaMap",
        "places": [{"at": [116.4, 39.9], "label": "北京"}],
    })
    assert blocks[0]["places"][0]["at"] == [116.4, 39.9]


def test_china_map_route_needs_two_real_places():
    blocks, codes = _block({
        "type": "chinaMap",
        "places": [{"at": "瑞金"}],
        "routes": [{"via": ["瑞金", "瓦坎达"]}, {"via": ["瑞金", "延安"]}],
    })
    assert "china-map-route-dropped" in codes
    routes = blocks[0]["routes"]
    assert len(routes) == 1


def test_china_map_without_anything_on_it_is_dropped():
    blocks, codes = _block({"type": "chinaMap", "places": [], "routes": []})
    assert "invalid-block" in codes
    assert blocks == []


# ──────────────────────────────────────────────────────── labeled (结构图)


def test_labeled_keeps_the_body_and_its_parts():
    blocks, codes = _block({
        "type": "labeled",
        "body": {"x": 220, "y": 80, "w": 320, "h": 300, "shape": "ellipse"},
        "parts": [
            {"at": [300, 160], "label": "细胞核"},
            {"at": [430, 300], "label": "液泡", "side": "right"},
        ],
    })
    assert "unknown-block" not in codes
    block = blocks[0]
    assert block["type"] == "labeled"
    assert block["body"]["shape"] == "ellipse"
    assert [part["label"] for part in block["parts"]] == ["细胞核", "液泡"]


def test_labeled_drops_a_part_outside_the_drawing_box():
    blocks, codes = _block({
        "type": "labeled",
        "body": {"x": 220, "y": 80, "w": 320, "h": 300},
        "parts": [{"at": [300, 160], "label": "细胞核"}, {"at": [900, 600], "label": "跑出画布"}],
    })
    assert "labeled-part-dropped" in codes
    assert [part["label"] for part in blocks[0]["parts"]] == ["细胞核"]


def test_labeled_clamps_a_body_that_hangs_off_the_canvas():
    blocks, _ = _block({
        "type": "labeled",
        "body": {"x": 700, "y": 400, "w": 400, "h": 300},
        "parts": [],
    })
    body = blocks[0]["body"]
    assert body["x"] + body["w"] <= 760
    assert body["y"] + body["h"] <= 480


def test_focus_can_name_one_part_of_the_structure():
    scene, codes = _scene(
        {
            "type": "labeled",
            "body": {"x": 220, "y": 80, "w": 320, "h": 300},
            "parts": [{"at": [300, 160], "label": "细胞核"}],
        },
        beats=[
            {"say": "第一句。", "reveal": [0], "focus": {"block": 0, "element": "part:0"}},
            {"say": "第二句。"},
        ],
    )
    assert scene["beats"][0]["focusElement"] == "part:0"
    assert "beat-focus-element-dropped" not in codes


# ──────────────────────────────────── labeled + base（底图 + 矢量标注）


def _base_labeled(**overrides):
    block = {
        "type": "labeled",
        "base": {"prompt": "植物细胞横切面，矩形细胞壁，中央一个大液泡"},
        "parts": [
            {"label": "细胞核", "where": "leftTop"},
            {"label": "液泡", "where": "rightMid"},
        ],
    }
    block.update(overrides)
    return block


def test_a_base_picture_takes_the_picture_box_not_the_models_body():
    """底图占哪块画布由版面决定：两侧都要留出引线和文字的地方。"""
    blocks, codes = _block(_base_labeled(body={"x": 10, "y": 10, "w": 740, "h": 460}))
    block = blocks[0]
    assert block["type"] == "labeled"
    assert block["base"]["prompt"].startswith("植物细胞横切面")
    body = block["body"]
    # 底图 620 宽，居中；两侧留给标注文字的空间来自加宽的画布（figures.tsx）。
    assert body["x"] >= 60 and body["x"] + body["w"] <= 700
    assert "labeled-body-replaced" in codes


def test_a_where_cell_becomes_a_point_inside_the_picture_box():
    """方位 → 画布坐标，渲染器才有东西可指。"""
    from deeptutor.agents.video_lesson.lesson_spec import LABEL_WHERE

    blocks, _codes = _block(_base_labeled())
    body = blocks[0]["body"]
    for part in blocks[0]["parts"]:
        nx, ny = LABEL_WHERE[part["where"]]
        assert part["at"][0] == round(body["x"] + nx * body["w"], 1)
        assert part["at"][1] == round(body["y"] + ny * body["h"], 1)
        assert body["x"] <= part["at"][0] <= body["x"] + body["w"]
        assert body["y"] <= part["at"][1] <= body["y"] + body["h"]


def test_where_accepts_the_spellings_a_model_actually_writes():
    blocks, codes = _block(_base_labeled(parts=[
        {"label": "甲", "where": "左上"},
        {"label": "乙", "where": "topLeft"},
        {"label": "丙", "where": "right-mid"},
        {"label": "丁", "where": "下方中间"},
    ]))
    assert [part["where"] for part in blocks[0]["parts"]] == [
        "lefttop",
        "lefttop",
        "rightmid",
        "midbottom",
    ]
    assert "labeled-where-ignored" not in codes


def test_an_unknown_where_falls_back_to_a_spread_not_to_the_centre():
    """六个标注全落到正中，引线会叠成一团——比指错更难看。"""
    blocks, codes = _block(_base_labeled(parts=[
        {"label": "甲", "where": "天花板上"},
        {"label": "乙"},
        {"label": "丙"},
    ]))
    wheres = [part["where"] for part in blocks[0]["parts"]]
    assert wheres == ["center", "lefttop", "rightmid"]
    assert "labeled-where-ignored" in codes
    assert "labeled-where-defaulted" in codes


def test_a_base_picture_without_labels_is_an_illustration():
    """图在那儿、没有一条引线指过去——学生看不到任何可学的东西。"""
    blocks, codes = _block(_base_labeled(parts=[]))
    assert blocks == []
    assert "invalid-block" in codes


def test_a_model_supplied_base_src_is_not_kept():
    blocks, _codes = _block(_base_labeled(base={
        "prompt": "植物细胞横切面",
        "src": "https://example.com/cell.png",
    }))
    assert "src" not in blocks[0]["base"]


def test_base_labels_are_shorter_because_the_picture_takes_the_room():
    blocks, _codes = _block(_base_labeled(parts=[{"label": "类囊体薄膜上的色素", "where": "center"}]))
    assert len(blocks[0]["parts"][0]["label"]) <= 6


def test_the_picture_box_matches_the_renderer_default():
    """Python 决定底图放在哪，渲染器要知道同一个框，否则标注整体偏移。"""
    import pathlib
    import re

    from deeptutor.agents.video_lesson.lesson_spec import BASE_BOX

    path = (
        pathlib.Path(__file__).resolve().parents[3]
        / "deeptutor"
        / "agents"
        / "video_lesson"
        / "remotion"
        / "scene_spec.tsx"
    )
    source = path.read_text(encoding="utf-8")
    match = re.search(r"block\.body \?\? \{x: (\d+), y: (\d+), w: (\d+), h: (\d+)\}", source)
    assert match, "renderer has no default body for labeled"
    renderer = dict(zip(("x", "y", "w", "h"), (float(value) for value in match.groups())))
    assert renderer == BASE_BOX


# ─────────────────────────────────────────────────── tree / venn (英语·政治)


def test_tree_keeps_nested_branches():
    blocks, codes = _block({
        "type": "tree",
        "levels": ["主句", "从句"],
        "branches": [
            {
                "label": "The boy",
                "probability": "",
                "children": [{"label": "who came", "probability": "", "children": []}],
            }
        ],
    })
    assert "unknown-block" not in codes
    assert blocks[0]["type"] == "tree"
    assert blocks[0]["branches"][0]["children"][0]["label"] == "who came"


def test_tree_is_cut_off_past_its_depth_limit():
    deep = {"label": "L0", "children": []}
    cursor = deep
    for depth in range(1, 8):
        child = {"label": f"L{depth}", "children": []}
        cursor["children"] = [child]
        cursor = child
    _blocks, codes = _block({"type": "tree", "branches": [deep]})
    assert "tree-depth-clamped" in codes


def test_venn_keeps_only_known_region_keys():
    blocks, codes = _block({
        "type": "venn",
        "circles": ["生产力", "生产关系"],
        "regions": {"a": "工具", "b": "所有制", "ab": "生产方式", "zz": "胡写"},
    })
    assert "venn-region-dropped" in codes
    assert blocks[0]["regions"] == {"a": "工具", "b": "所有制", "ab": "生产方式"}


def test_venn_needs_two_circles():
    blocks, codes = _block({"type": "venn", "circles": ["只有一个"], "regions": {}})
    assert "invalid-block" in codes
    assert blocks == []


# ────────────────────────────────────────────────────────────── 通用性质


def test_subject_blocks_survive_a_second_pass_unchanged():
    for block in (
        _pedigree(),
        {"type": "particle", "atoms": [{"element": "Na"}, {"element": "Cl"}]},
        {"type": "timeline", "events": [{"year": 1911, "label": "辛亥"}]},
        {"type": "chinaMap", "places": [{"at": "延安"}]},
        {
            "type": "labeled",
            "body": {"x": 200, "y": 100, "w": 300, "h": 260},
            "parts": [{"at": [260, 160], "label": "细胞壁"}],
        },
        {"type": "tree", "branches": [{"label": "主语", "children": []}]},
        {"type": "venn", "circles": ["甲", "乙"], "regions": {"ab": "交集"}},
        {
            "type": "solid",
            "points": [{"id": "A", "at": [0, 0, 0]}, {"id": "B", "at": [1, 0, 0]}, {"id": "C", "at": [0, 1, 0]}],
            "edges": [{"from": "A", "to": "B"}, {"from": "B", "to": "C"}, {"from": "C", "to": "A"}],
            "faces": [{"ids": ["A", "B", "C"], "opacity": 0.12}],
        },
        {
            "type": "plot",
            "xRange": [-1, 1],
            "yRange": [0, 2],
            "series": [{"label": "y=x^2", "points": [[-1, 1], [0, 0], [1, 1]]}],
        },
        {
            "type": "force",
            "surface": {"type": "horizontal"},
            "body": {"shape": "block", "label": "m"},
            "forces": [{"id": "G", "dir": "down", "mag": 10}, {"id": "N", "dir": "normal", "mag": 10}],
        },
    ):
        first = normalize_lesson_spec(_spec(block)).spec
        assert first is not None
        again = normalize_lesson_spec(first).spec
        assert again == first


# ──────────────────────────────────────────────────── 防回归：类型表与地名表


def test_every_known_block_type_survives_with_its_own_type():
    """Each block type must come back as itself, not as text.

    This is the test that would have caught `chemEq`: `_normalize_block` lowercases
    the model's `type` before comparing, so a camelCase branch never matches and the
    block is silently dropped. Table-driven on purpose — adding a block type to the
    renderer without adding it here should feel wrong.
    """
    samples = {
        "text": {"text": "正文"},
        "formula": {"latex": "x=1"},
        "bullets": {"items": ["甲", "乙"]},
        "card": {"title": "结论", "text": "一句话"},
        "flow": {"steps": [{"title": "第一步"}, {"title": "第二步"}]},
        "table": {"headers": ["量", "值"], "rows": [["u", "10"]]},
        "chart": {"chartType": "bar", "labels": ["甲"], "values": [1]},
        "numberline": {"min": 0, "max": 10, "points": [{"v": 3}]},
        "chemEq": {"left": ["2H2", "O2"], "right": ["2H2O"], "above": "点燃"},
        "geometry": {"points": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 100, "y": 0}]},
        "circuit": {"parts": [{"kind": "battery", "x": 100, "y": 100}, {"kind": "lamp", "x": 300, "y": 100},
                              {"kind": "wire", "points": [[100, 100], [300, 100]]}]},
        "optics": {"scene": "lens", "lens": "convex", "focal": 120},
        "pedigree": _pedigree(),
        "particle": {"atoms": [{"element": "Na"}, {"element": "Cl"}]},
        "timeline": {"events": [{"year": 1911, "label": "辛亥"}]},
        "chinaMap": {"places": [{"at": "延安"}]},
        "labeled": {"body": {"x": 200, "y": 100, "w": 300, "h": 260},
                    "parts": [{"at": [260, 160], "label": "细胞壁"}]},
        "tree": {"branches": [{"label": "主语"}]},
        "venn": {"circles": ["甲", "乙"], "regions": {"ab": "交集"}},
        "solid": {
            "points": [{"id": "A", "at": [0, 0, 0]}, {"id": "B", "at": [1, 0, 0]}, {"id": "C", "at": [0, 1, 0]}],
            "edges": [{"from": "A", "to": "B"}, {"from": "B", "to": "C"}],
        },
        "plot": {
            "xRange": [-1, 1],
            "series": [{"label": "y=x", "points": [[-1, -1], [0, 0], [1, 1]]}],
        },
        "force": {
            "surface": {"type": "horizontal"},
            "forces": [{"id": "G", "dir": "down", "mag": 5}],
        },
    }
    for expected, payload in samples.items():
        blocks, codes = _block({"type": expected, **payload})
        assert blocks, f"{expected} was dropped entirely (codes={codes})"
        assert blocks[0]["type"] == expected, f"{expected} came back as {blocks[0]['type']} (codes={codes})"
        assert "unknown-block" not in codes, f"{expected} fell through to the text fallback"


def test_solid_plot_force_normalizers_clean_bad_entries():
    blocks, codes = _block({
        "type": "solid",
        "points": [
            {"id": "A", "at": [0, 0, 0]},
            {"id": "B", "at": [1, 0, 0]},
            {"id": "C", "at": [0, 1, 0]},
            {"id": "bad", "at": [0, 0]},
        ],
        "edges": [
            {"from": "A", "to": "B", "style": "dashed"},
            {"from": "A", "to": "missing"},
        ],
        "faces": [{"ids": ["A", "B", "C"]}, {"ids": ["A", "missing"]}],
        "view": {"yaw": 20, "pitch": 999},
        "targets": [{"from": "A", "to": "C", "label": "AC"}],
    })
    assert "unknown-block" not in codes
    block = blocks[0]
    assert block["type"] == "solid"
    assert [p["id"] for p in block["points"]] == ["A", "B", "C"]
    assert len(block["edges"]) == 1 and block["edges"][0]["style"] == "dashed"
    assert block["view"]["pitch"] == 80.0
    assert "solid-point-dropped" in codes and "solid-edge-dropped" in codes

    blocks, codes = _block({
        "type": "plot",
        "series": [
            {"label": "line", "points": [[1, 1], [-1, -1], [0, 0]]},
            {"label": "bad", "points": [[0, 0]]},
        ],
    })
    assert blocks[0]["type"] == "plot"
    assert blocks[0]["series"][0]["points"] == [[-1.0, -1.0], [0.0, 0.0], [1.0, 1.0]]
    assert blocks[0]["xRange"] == [-1.0, 1.0]
    assert len(blocks[0]["series"]) == 1 and "plot-series-dropped" in codes

    blocks, codes = _block({
        "type": "force",
        "surface": {"type": "incline", "angle": 120},
        "body": {"shape": "rocket"},
        "forces": [
            {"id": "G", "dir": "down", "mag": 10},
            {"id": "bad", "dir": "sideways", "mag": 2},
        ],
    })
    assert blocks[0]["type"] == "force"
    assert blocks[0]["surface"]["angle"] == 85.0
    assert blocks[0]["body"]["shape"] == "block"
    assert [f["id"] for f in blocks[0]["forces"]] == ["G"]
    assert "force-arrow-dropped" in codes


def test_map_place_names_match_the_renderer():
    """The Python whitelist and `kit.tsx`'s PLACES must not drift apart.

    The renderer throws on a place name it does not know, so Python has to carry
    the same list. A hand-copied list rots; this test is the only thing keeping the
    two honest.
    """
    import pathlib
    import re

    from deeptutor.agents.video_lesson.lesson_spec import MAP_PLACES

    kit = pathlib.Path(__file__).resolve().parents[3] / "deeptutor" / "agents" / "video_lesson" / "remotion" / "kit.tsx"
    source = kit.read_text(encoding="utf-8")
    block = source.split("export const PLACES", 1)[1].split("\n};", 1)[0]
    names = set(re.findall(r"([^\s:,{}\[\]]+):\s*\[\s*-?\d", block))
    assert names, "could not parse PLACES out of kit.tsx"
    assert names == MAP_PLACES, f"only in kit.tsx: {sorted(names - MAP_PLACES)}; only in Python: {sorted(MAP_PLACES - names)}"
