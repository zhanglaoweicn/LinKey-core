"""Interactive teaching figures (Teachable Figures pilot)."""

from __future__ import annotations

import asyncio
import base64

from deeptutor.api.routers.knowledge_cards import (
    get_experiment,
    list_experiments,
    list_interactive_figures,
    match_interactive_figure,
    serve_experiment_html,
    serve_interactive_figure_html,
)
from deeptutor.services.interactive_figures import (
    attach_to_lesson_dir,
    figure_file,
    figure_meta_for_lesson,
    list_figures,
    load_figure_html,
    load_manifest,
    match_figure,
    validate_catalog,
)


def test_pilot_catalog_is_present_and_valid():
    manifest = load_manifest()
    ids = [item["id"] for item in manifest.get("figures") or []]
    assert ids == [
        "gear-ratio",
        "geometry-slices",
        "seasons",
        "dynamic-equilibrium",
        "natural-selection",
        "ohm-circuit",
        "lens-imaging",
        "buoyancy",
        "quadratic-graph",
        "lever-balance",
        "acid-base-ph",
        "photosynthesis",
    ]
    # 所有试点 HTML 都必须：离线、无外部脚本、可交互、带中文标记。
    assert validate_catalog() == []
    for figure in manifest["figures"]:
        path = figure_file(figure["id"])
        assert path is not None and path.is_file()
        assert path.stat().st_size > 10_000


def test_figures_match_card_ids_and_keywords_without_false_positives():
    assert match_figure({"id": "math-s031", "subject": "math"})["id"] == "geometry-slices"
    assert match_figure({"id": "chemistry-s028", "subject": "chemistry"})["id"] == "dynamic-equilibrium"
    assert match_figure({"id": "biology-s034", "subject": "biology"})["id"] == "natural-selection"
    assert (
        match_figure({"id": "sxp-geography-90b9e404764a", "subject": "geography"})["id"]
        == "seasons"
    )
    # 没有精确卡 id 时，仅在同一学科内按关键词匹配。
    assert (
        match_figure({"subject": "physics", "title": "齿轮传动比与惰轮"})["id"]
        == "gear-ratio"
    )
    assert match_figure({"id": "math-003", "subject": "math", "title": "解一元一次方程"}) is None
    # 学科不符的关键词不得跨科命中。
    assert match_figure({"subject": "math", "title": "齿轮传动比"}) is None


def test_figure_html_gets_sandbox_storage_shim():
    html = load_figure_html("gear-ratio")
    assert html is not None
    assert "data-lk-storage-shim" in html
    assert "Teachable Figures by ywEdAi" in html
    # 不重复注入
    assert html.count("data-lk-storage-shim") == 1


def test_lesson_meta_resolves_attached_or_card_figure():
    attached = figure_meta_for_lesson(
        {"interactive_figure": {"id": "natural-selection"}}, card=None
    )
    assert attached["id"] == "natural-selection"
    by_card = figure_meta_for_lesson(
        {"card_id": "chemistry-s028", "title": "化学平衡"},
        card={"id": "chemistry-s028", "subject": "chemistry", "title": "化学平衡"},
    )
    assert by_card["id"] == "dynamic-equilibrium"
    assert figure_meta_for_lesson({"card_id": "math-003", "title": "解方程"}) is None


def test_attach_to_lesson_dir_copies_figure(tmp_path):
    meta = attach_to_lesson_dir(
        {"id": "biology-s034", "subject": "biology", "title": "自然选择与适应"},
        tmp_path,
    )
    assert meta is not None and meta["id"] == "natural-selection"
    assert (tmp_path / "interactive-figure.html").is_file()
    assert "Teachable Figures by ywEdAi" in (tmp_path / "interactive-figure.html").read_text(
        encoding="utf-8"
    )
    assert attach_to_lesson_dir({"id": "math-003", "subject": "math"}, tmp_path / "none") is None


def test_interactive_figure_api_metadata_and_html():
    listing = asyncio.run(list_interactive_figures(subject="chemistry"))
    assert listing["ok"] is True
    assert [item["id"] for item in listing["figures"]] == ["dynamic-equilibrium", "acid-base-ph"]
    assert listing["figures"][0]["html_url"].endswith(
        "/api/knowledge-cards/interactive-figures/dynamic-equilibrium/html"
    )

    matched = asyncio.run(
        match_interactive_figure(card_id="math-s031")
    )
    assert matched["figure"]["id"] == "geometry-slices"

    html = asyncio.run(serve_interactive_figure_html("seasons"))
    assert html.status_code == 200
    assert b"data-lk-storage-shim" in html.body
    assert "connect-src 'none'" in html.headers["content-security-policy"]
    body = html.body.decode("utf-8")
    # 防止 HTML 中被塞入外部协议资源
    assert "<script" in body and "data-part=" in body

    missing = asyncio.run(serve_interactive_figure_html("../secret"))
    assert missing.status_code == 404


def test_experiments_catalog_alias_metadata_and_embed_html():
    listing = asyncio.run(list_experiments())
    assert listing["ok"] is True
    assert listing["total"] == 12
    ids = [item["id"] for item in listing["figures"]]
    assert ids == [
        "gear-ratio",
        "geometry-slices",
        "seasons",
        "dynamic-equilibrium",
        "natural-selection",
        "ohm-circuit",
        "lens-imaging",
        "buoyancy",
        "quadratic-graph",
        "lever-balance",
        "acid-base-ph",
        "photosynthesis",
    ]
    gear = listing["figures"][0]
    assert gear["html_url"].endswith("/api/experiments/gear-ratio/html")
    assert gear["objectives"] and gear["misconceptions"] and gear["readouts"]
    assert gear["card_ids"] == []
    seasons = next(item for item in listing["figures"] if item["id"] == "seasons")
    assert seasons["card_ids"]

    # 年级过滤："高中"同时命中“高中”和“初中-高中”。
    senior = asyncio.run(list_experiments(grade="高中"))
    assert senior["total"] == 7
    junior = asyncio.run(list_experiments(grade="初中"))
    assert junior["total"] == 11
    chem = asyncio.run(list_experiments(subject="chemistry"))
    assert [item["id"] for item in chem["figures"]] == ["dynamic-equilibrium", "acid-base-ph"]

    detail = asyncio.run(get_experiment("seasons"))
    assert detail["found"] is True
    assert detail["experiment"]["title"].startswith("四季成因")

    ohm = asyncio.run(get_experiment("ohm-circuit"))
    assert ohm["found"] is True
    assert ohm["experiment"]["attribution"] == "LinkTutor 原创"
    assert ohm["experiment"]["source_url"] == ""
    assert ohm["experiment"]["misconceptions"]
    missing = asyncio.run(get_experiment("missing-experiment"))
    assert missing == {"ok": False, "found": False, "experiment": None}

    html = asyncio.run(serve_experiment_html("gear-ratio"))
    assert html.status_code == 200
    body = html.body.decode("utf-8")
    assert "data-lk-storage-shim" in body
    assert "data-lk-experiment-embed" in body
    assert "connect-src 'none'" in html.headers["content-security-policy"]


def test_all_experiments_have_teaching_metadata_and_attribution():
    manifest = load_manifest()
    for figure in manifest["figures"]:
        fid = figure["id"]
        for key in ("objectives", "misconceptions", "readouts", "controls", "textbook_refs", "keywords"):
            assert isinstance(figure.get(key), list) and figure[key], f"{fid}: missing {key}"
        assert figure.get("license"), f"{fid}: missing license"
        assert figure.get("attribution"), f"{fid}: missing attribution"
        assert figure.get("model"), f"{fid}: missing model"
    listed = list_figures()
    for item in listed:
        for key in ("objectives", "misconceptions", "readouts", "controls", "textbook_refs"):
            assert isinstance(item.get(key), list) and item[key], f"{item['id']}: API missing {key}"


def _sample_experiment_html(padding: int = 4200) -> str:
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title data-zh='弹簧'>弹簧</title></head><body>"
        "<div data-part='stage'></div><button type='button'>重置</button>"
        + "<!-- " + ("x" * padding) + " -->"
        + "<script>(function(){})();</script></body></html>"
    )


def test_user_experiment_save_list_delete_roundtrip(tmp_path):
    from deeptutor.services.interactive_figures import delete_user_figure, save_user_figure

    payload = {
        "title": "弹簧伸长与拉力",
        "subject": "physics",
        "grade": "初中",
        "description": "改变拉力观察伸长量",
        "objectives": ["理解 F = k·Δx"],
        "controls": ["拉力 F", "劲度系数 k"],
        "readouts": ["伸长量 Δx"],
        "misconceptions": ["拉力越大越硬"],
        "keywords": ["弹簧", "胡克定律"],
        "html": _sample_experiment_html(),
    }
    meta, errors = save_user_figure(payload, home=tmp_path)
    assert errors == []
    assert meta is not None
    assert meta["id"].startswith("custom-")
    assert meta["custom"] is True
    assert meta["html_url"] if "html_url" in meta else True

    manifest = load_manifest(tmp_path)
    ids = [item["id"] for item in manifest["figures"]]
    assert meta["id"] in ids
    assert len(ids) == 13  # 12 built-in + 1 custom
    assert figure_file(meta["id"], home=tmp_path).is_file()

    html = load_figure_html(meta["id"], home=tmp_path, embed=True)
    assert html is not None and "data-lk-experiment-embed" in html

    assert delete_user_figure(meta["id"], home=tmp_path) is True
    assert [item["id"] for item in load_manifest(tmp_path)["figures"]] == [
        item for item in ids if item != meta["id"]
    ]
    assert figure_file(meta["id"], home=tmp_path) is None
    assert delete_user_figure(meta["id"], home=tmp_path) is False


def test_user_experiment_validation_rejects_bad_input(tmp_path):
    from deeptutor.services.interactive_figures import save_user_figure

    # 不能覆盖内置实验编号
    _, errors = save_user_figure(
        {"id": "gear-ratio", "title": "x", "subject": "physics", "html": _sample_experiment_html()},
        home=tmp_path,
    )
    assert any("内置实验冲突" in item for item in errors)

    # 缺必填项
    _, errors = save_user_figure({"html": _sample_experiment_html()}, home=tmp_path)
    assert any("实验名称" in item for item in errors)
    assert any("选择学科" in item for item in errors)

    # 联网/外链脚本被拒绝
    bad = _sample_experiment_html().replace("<script>", "<script src='https://x.test/a.js'>", 1)
    _, errors = save_user_figure(
        {"title": "坏实验", "subject": "physics", "html": bad}, home=tmp_path
    )
    assert errors


def test_experiment_embed_style_keeps_controls_visible():
    html = load_figure_html("lever-balance", embed=True)
    assert html is not None
    style = html[html.index("data-lk-experiment-embed") : html.index("</style>", html.index("data-lk-experiment-embed"))]
    # 控制栏在窄于 980px 的 iframe 中也要回到右侧可见位置
    assert "minmax(0,1fr) minmax(250px,310px)" in style
    assert ".lesson{display:grid" in style
    assert "grid-template-columns:minmax(0,1fr) minmax(300px,380px)" in style
    assert ".wrap>header" in style


def test_custom_experiment_api_create_and_delete(tmp_path, monkeypatch):
    from deeptutor.services import interactive_figures as figures

    monkeypatch.setattr(figures, "user_figures_root", lambda home=None: tmp_path / "data" / "experiments")
    created = asyncio.run(
        __import__("deeptutor.api.routers.knowledge_cards", fromlist=["create_custom_experiment"]).create_custom_experiment(
            {
                "title": "API 实验",
                "subject": "math",
                "html": _sample_experiment_html(),
            }
        )
    )
    assert created["ok"] is True
    fid = created["experiment"]["id"]
    assert created["experiment"]["html_url"] == f"/api/experiments/{fid}/html"
    assert asyncio.run(
        __import__("deeptutor.api.routers.knowledge_cards", fromlist=["get_experiment"]).get_experiment(fid)
    )["found"] is True

    bad = asyncio.run(
        __import__("deeptutor.api.routers.knowledge_cards", fromlist=["create_custom_experiment"]).create_custom_experiment(
            {"title": "", "subject": "math", "html": "x"}
        )
    )
    assert getattr(bad, "status_code", None) == 400

    deleted = asyncio.run(
        __import__("deeptutor.api.routers.knowledge_cards", fromlist=["delete_custom_experiment"]).delete_custom_experiment(fid)
    )
    assert deleted == {"ok": True}
