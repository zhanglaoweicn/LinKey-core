"""画布 ↔ 百度 OCR 双通道的参照系契约（2026-12-04）。

画布打开一条试卷后会自动跑一次 ``repair-bboxes``；读题走 OCR 通道时 bbox 是
切题引擎四角点直出的精确框，不能被"本地 OCR 按题号行重建"覆盖，也不能让
配图区域（figure_bbox）在归档时丢掉。这个文件守的就是这两条。
"""

from __future__ import annotations

import asyncio

import pytest

from deeptutor.api.routers import homework as hw


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(hw, "_session_dir", lambda: tmp_path)
    from deeptutor.services.page_read_cache import PageCache
    monkeypatch.setattr(hw, "_PAGE_CACHE", PageCache())


def _seed_session(tmp_path, reads: list[dict], sid: str = "s1") -> dict:
    sess = {"id": sid, "child_id": "default", "reads": reads, "solved_kps": []}
    hw._save_session(sess)
    return sess


def _page(**over) -> dict:
    page = {
        "n": 1,
        "image": "data:image/png;base64,AAAA",
        "marks": [],
        "problems": [
            {"id": "p1", "text": "1. 计算 1+1", "bbox": [0.05, 0.10, 0.80, 0.12]},
            {"id": "p2", "text": "2. 计算 2+2", "bbox": [0.05, 0.23, 0.80, 0.12]},
            {"id": "p3", "text": "3. 计算 3+3", "bbox": [0.05, 0.36, 0.80, 0.12]},
        ],
    }
    page.update(over)
    return page


# ── 归档：通道标记与配图区域 ────────────────────────────────────────────────


def test_archive_marks_reader_channel_and_keeps_figure_bbox(tmp_path):
    response = {
        "ok": True,
        "problems": [
            {
                "id": "p1",
                "question_text": "1. 如图，求角度",
                "bbox": [0.1, 0.2, 0.5, 0.2],
                "figure_bbox": [0.5, 0.25, 0.3, 0.3],
                "options": {},
            }
        ],
        "marks": [],
        "subject": "math",
        "reader_channel": "baidu_ocr",
        "reader_engine": "paper_cut_edu",
    }
    hw._save_session({"id": "s1", "child_id": "default", "reads": [], "solved_kps": []})
    n = hw._archive_session_read(
        "s1", "default", "junior", "math", "data:image/png;base64,AAAA", response
    )
    assert n == 1
    sess = hw._load_session("s1")
    page = sess["reads"][0]
    assert page["reader_engine"] == "paper_cut_edu"
    assert page["reader_channel"] == "baidu_ocr"
    assert page["bbox_source"] == "reader"
    assert page["bbox_revision"] == 4
    # 画布「讲这道题」裁图靠它拼配图；归档漏存会让画布永远拿不到图
    assert page["problems"][0]["figure_bbox"] == [0.5, 0.25, 0.3, 0.3]


def test_archive_keeps_answer_bbox_for_blank_paper(tmp_path):
    """手写作答框必须入档：空白卷/清空重做的蒙版与门控都吃它（2026-12-04）。"""
    response = {
        "ok": True,
        "problems": [
            {
                "id": "p1",
                "question_text": "1. 解方程",
                "bbox": [0.1, 0.2, 0.5, 0.2],
                "answer_bbox": [0.1, 0.4, 0.5, 0.2],
                "options": {},
            }
        ],
        "marks": [],
        "subject": "math",
        "reader_channel": "baidu_ocr",
        "reader_engine": "paper_cut_edu",
    }
    hw._save_session({"id": "s1", "child_id": "default", "reads": [], "solved_kps": []})
    hw._archive_session_read(
        "s1", "default", "junior", "math", "data:image/png;base64,AAAA", response
    )
    page = hw._load_session("s1")["reads"][0]
    assert page["problems"][0]["answer_bbox"] == [0.1, 0.4, 0.5, 0.2]
    # 合并视图（错题卡/列表）也要能拿到
    assert hw._session_merged(hw._load_session("s1"))[0]["answer_bbox"] == [0.1, 0.4, 0.5, 0.2]


# ── 画布打开时的自动修框：不覆盖 OCR 精确框 ────────────────────────────────


def test_repair_does_not_overwrite_reader_boxes(tmp_path, monkeypatch):
    _seed_session(tmp_path, [_page(reader_engine="paper_cut_edu", bbox_source="reader")])
    before = [list(p["bbox"]) for p in hw._load_session("s1")["reads"][0]["problems"]]

    calls = {"ocr": 0, "figure": 0}

    def _fake_ocr(image_url, problems):
        calls["ocr"] += 1
        for p in problems:
            p["bbox"] = [0, 0, 1, 1]
        return len(problems)

    def _fake_figure(image_url, problems):
        calls["figure"] += 1
        return 0

    monkeypatch.setattr(hw, "_ocr_repair_problems", _fake_ocr)
    monkeypatch.setattr(hw, "_annotate_figure_boxes", _fake_figure)

    out = asyncio.run(hw.repair_session_bboxes("s1"))
    assert out["ok"] is True
    assert calls["ocr"] == 0, "OCR 通道的精确框不该被本地 OCR 重算覆盖"
    after = [list(p["bbox"]) for p in hw._load_session("s1")["reads"][0]["problems"]]
    assert after == before


def test_repair_still_fixes_legacy_pages(tmp_path, monkeypatch):
    """旧会话（无通道标记）保持原行为：可疑框用本地 OCR 重建。"""
    _seed_session(tmp_path, [_page()])
    calls = {"ocr": 0}

    def _fake_ocr(image_url, problems):
        calls["ocr"] += 1
        return 0

    monkeypatch.setattr(hw, "_bboxes_suspect", lambda problems: True)
    monkeypatch.setattr(hw, "_ocr_repair_problems", _fake_ocr)
    monkeypatch.setattr(hw, "_fill_missing_bboxes", lambda problems: 0)
    monkeypatch.setattr(hw, "_annotate_figure_boxes", lambda image, problems: 0)

    out = asyncio.run(hw.repair_session_bboxes("s1"))
    assert out["ok"] is True
    assert calls["ocr"] == 1


# ── bbox 形态兼容 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "box,expected",
    [
        ([0.1, 0.2, 0.3, 0.4], {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}),
        ([100, 200, 300, 400], {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}),
        ({"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}, {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}),
        ({"x": 100, "y": 200, "w": 300, "h": 400}, {"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.4}),
    ],
)
def test_bbox_dict01_accepts_all_shapes(box, expected):
    assert hw._bbox_dict01(box) == pytest.approx(expected)


def test_bbox_dict01_rejects_garbage():
    assert hw._bbox_dict01(None) is None
    assert hw._bbox_dict01([0, 0, 0, 0]) is None
    assert hw._bbox_dict01({"x": "a"}) is None


# ── 缺号重读：list bbox 也要能触发 ────────────────────────────────────────


def test_fill_missing_qnos_works_with_list_bbox(monkeypatch):
    problems = [
        {"id": "p1", "question_text": "1. 甲", "bbox": [0.05, 0.10, 0.80, 0.10]},
        {"id": "p3", "question_text": "3. 丙", "bbox": [0.05, 0.40, 0.80, 0.10]},
    ]
    calls = {"read": 0}

    class _Agent:
        async def read_single(self, crop_url, **kwargs):
            calls["read"] += 1
            return {
                "ok": True,
                "problems": [{"question_text": "2. 乙", "bbox": [0.05, 0.3, 0.8, 0.1]}],
            }

    monkeypatch.setattr(hw, "_crop_for_focus", lambda url, box: ("data:image/png;base64,BBBB", (0, 0, 800, 1000)))
    monkeypatch.setattr(hw, "_img_size", lambda url: (800, 1000))

    out = asyncio.run(hw._fill_missing_qnos(_Agent(), "data:image/png;base64,AAAA", problems))
    assert calls["read"] == 1, "缺号 2 应该被重读补上（list bbox 也要能判断邻题）"
    assert [p["question_text"] for p in out] == ["1. 甲", "2. 乙", "3. 丙"]


# ── 空白卷 / 清空重做：门控不能再把 OCR 页判成“干净卷” ────────────────────


def _png_url() -> str:
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (255, 255, 255)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class _FakeLocator:
    calls = 0

    def __init__(self, *args, **kwargs):
        pass

    async def locate_handwriting(self, image_url):  # noqa: ARG002
        type(self).calls += 1
        return []


def test_blank_paper_gate_runs_locator_for_ocr_page(tmp_path, monkeypatch):
    """OCR 页没有 marks、answer_bbox 也可能为空，但有作答文本 → 必须尝试定位。"""
    import deeptutor.agents.homework_reader as reader_pkg

    _FakeLocator.calls = 0
    monkeypatch.setattr(reader_pkg, "HomeworkReaderAgent", _FakeLocator)
    page = _page(image=_png_url(), reader_engine="paper_cut_edu", bbox_source="reader")
    for prob in page["problems"]:
        prob["answer_text"] = "解：1+1=2"
    _seed_session(tmp_path, [page])

    out = asyncio.run(hw.blank_paper("s1", {"page_n": 1}))

    assert _FakeLocator.calls == 1, "有作答文本就该让手写定位判一次，不能直接短路"
    assert out.get("no_handwriting") is True
    assert "没有手写内容" not in out["error"]


def test_blank_paper_gate_skips_clean_legacy_page(tmp_path, monkeypatch):
    """旧会话、无任何手写信号：仍然短路，不为干净卷浪费视觉调用。"""
    import deeptutor.agents.homework_reader as reader_pkg

    _FakeLocator.calls = 0
    monkeypatch.setattr(reader_pkg, "HomeworkReaderAgent", _FakeLocator)
    _seed_session(tmp_path, [_page(image=_png_url())])

    out = asyncio.run(hw.blank_paper("s1", {"page_n": 1}))

    assert _FakeLocator.calls == 0
    assert out.get("no_handwriting") is True
    assert "没有手写内容" in out["error"]


# ── 手动框：写进会话后不再被自动修框覆盖 ──────────────────────────────────


def test_manual_bbox_marks_page_as_manual(tmp_path):
    _seed_session(tmp_path, [_page()])

    out = asyncio.run(hw.edit_session_problem(
        "s1",
        {"problem_text": "1. 计算 1+1", "bbox": [10, 20, 300, 100], "page_n": 1},
    ))

    assert out["ok"] is True
    page = hw._load_session("s1")["reads"][0]
    assert page["problems"][0]["bbox"] == [10, 20, 300, 100]
    assert page["bbox_source"] == "manual"
    assert page["bbox_revision"] == 4


def test_repair_never_recomputes_manual_boxes(tmp_path, monkeypatch):
    _seed_session(tmp_path, [_page(bbox_source="manual")])
    before = [list(p["bbox"]) for p in hw._load_session("s1")["reads"][0]["problems"]]
    calls = {"ocr": 0}

    def _fake_ocr(image_url, problems):
        calls["ocr"] += 1
        for prob in problems:
            prob["bbox"] = [0, 0, 1, 1]
        return len(problems)

    monkeypatch.setattr(hw, "_bboxes_suspect", lambda problems: True)
    monkeypatch.setattr(hw, "_ocr_repair_problems", _fake_ocr)
    monkeypatch.setattr(hw, "_annotate_figure_boxes", lambda image, problems: 0)

    asyncio.run(hw.repair_session_bboxes("s1"))

    assert calls["ocr"] == 0, "学生手调过的框不能被自动修框重算"
    after = [list(p["bbox"]) for p in hw._load_session("s1")["reads"][0]["problems"]]
    assert after == before


# ── 空白卷 / 清空重做：门控不能再把 OCR 页判成“干净卷” ────────────────────


def _png_url() -> str:
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (255, 255, 255)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class _FakeLocator:
    calls = 0

    def __init__(self, *args, **kwargs):
        pass

    async def locate_handwriting(self, image_url):  # noqa: ARG002
        type(self).calls += 1
        return []


def test_blank_paper_prefers_answer_bbox_over_locator(tmp_path, monkeypatch):
    """有 OCR 作答框时不再跑整页手写定位（一次视觉调用省掉，也更贴笔迹）。"""
    import deeptutor.agents.homework_reader as reader_pkg

    calls = {"locate": 0}

    class _BoomLocator:
        def __init__(self, *args, **kwargs):
            pass

        async def locate_handwriting(self, image_url):  # noqa: ARG002
            calls["locate"] += 1
            raise AssertionError("有 answer_bbox 时不该再跑整页定位")

    monkeypatch.setattr(reader_pkg, "HomeworkReaderAgent", _BoomLocator)
    page = _page(image=_png_url())
    page["problems"][0]["answer_bbox"] = [0.1, 0.2, 0.2, 0.1]
    _seed_session(tmp_path, [page])

    out = asyncio.run(hw.blank_paper("s1", {"page_n": 1}))

    assert calls["locate"] == 0
    assert out["ok"] is True


def test_blank_paper_refuses_dense_handwriting(tmp_path):
    """答题区盖住大半版面时本地按框清理会抹掉印刷题干：如实拒绝，改走 AI 清理。"""
    page = _page(image=_png_url())
    for prob in page["problems"]:
        prob["answer_bbox"] = [0.0, 0.0, 0.95, 0.45]
    _seed_session(tmp_path, [page])

    out = asyncio.run(hw.blank_paper("s1", {"page_n": 1}))

    assert out["ok"] is False
    assert out.get("needs_cloud") is True
    assert "AI" in out["error"]


# ── Seedream 主通道：缓存复用 + 输出尺寸回贴原卷 ────────────────────────────


def _gen_png(size) -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, (250, 250, 248)).save(buf, "PNG")
    return buf.getvalue()


class _FakeResp:
    def __init__(self, status_code=200, payload=None, content=b"", ctype="image/png"):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = content
        self.text = ""
        self.headers = {"content-type": ctype}

    def json(self):
        return self._payload


def _install_fake_httpx(monkeypatch, gen_size):
    """让 seededit_clean 的上游调用返回指定尺寸的生成图。"""
    from types import SimpleNamespace

    import httpx

    monkeypatch.setattr(
        "deeptutor.services.config.provider_runtime.resolve_imagegen_runtime_config",
        lambda *args, **kwargs: SimpleNamespace(
            model="doubao-seedream-5-0-pro",
            auth_style="bearer",
            api_key="test-key",
            base_url="https://fake-ark",
            extra_headers={},
            size=None,
        ),
    )

    calls = {"post": 0}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None, headers=None):  # noqa: A002
            calls["post"] += 1
            calls["json"] = json
            return _FakeResp(200, {"data": [{"url": "https://fake/gen.png"}]})

        async def get(self, url):
            size = gen_size
            if size == "request":
                req = str((calls.get("json") or {}).get("size") or "64x64")
                size = tuple(int(part) for part in req.split("x", 1))
            return _FakeResp(200, content=_gen_png(size))

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    return calls


def test_seededit_clean_reuses_page_cache(tmp_path, monkeypatch):
    """重复点「清空重做」不能重复烧生成额度：命中 page.blank_cloud 直接返回。"""
    page = _page(image=_png_url())
    page["blank_cloud"] = _png_url()
    page["blank_cloud_meta"] = {"model": "doubao-seedream-5-0-pro", "size": [40, 60]}
    _seed_session(tmp_path, [page])

    def _boom(*args, **kwargs):
        raise AssertionError("缓存命中不该再解析生成配置/调用模型")

    monkeypatch.setattr(
        "deeptutor.services.config.provider_runtime.resolve_imagegen_runtime_config", _boom
    )

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert out["ok"] is True
    assert out.get("cached") is True
    assert out["image"] == page["blank_cloud"]


def test_seededit_clean_resizes_result_to_source_page(tmp_path, monkeypatch):
    """画布坐标是 0-1000 归一化：生成图必须回贴到原图尺寸，否则笔迹/题框会漂。"""
    import base64
    import io

    from PIL import Image

    _seed_session(tmp_path, [_page(image=_png_url())])  # 原图 40×60
    calls = _install_fake_httpx(monkeypatch, (80, 120))  # 同比例、双倍尺寸

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert calls["post"] == 1
    assert out["ok"] is True
    img = Image.open(io.BytesIO(base64.b64decode(out["image"].split(",", 1)[1])))
    assert img.size == (40, 60), f"应回贴成原卷尺寸，实际 {img.size}"
    assert out["size"] == [40, 60]
    page = hw._load_session("s1")["reads"][0]
    assert page.get("blank_cloud"), "清理稿应随页入档，供试卷集/画布复用"


def test_seededit_clean_drops_drifted_result(tmp_path, monkeypatch):
    """比例跑偏的生成图宁可失败也不入档：入档等于让整页坐标错位。"""
    _seed_session(tmp_path, [_page(image=_png_url())])  # 40×60（竖）
    _install_fake_httpx(monkeypatch, (160, 40))  # 横图，比例完全不同

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert out["ok"] is False
    assert "跑偏" in out["error"]
    assert hw._load_session("s1")["reads"][0].get("blank_cloud") is None


def test_seededit_clean_preserves_wide_strip_aspect_ratio(tmp_path, monkeypatch):
    """779x142 的题图长条不能为凑 512 短边把比例算偏。

    旧算法先按总像素取 scale 再单独把短边夹到 512，会请求 2336x512
    （比例 4.56 vs 原图 5.49，偏差 16.8%），触发自身 15% 构图门控后
    两次都丢弃。共享缩放应请求 2816x512，并按原图 779x142 回贴。
    """
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (779, 142), (250, 250, 248)).save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    _seed_session(tmp_path, [_page(image=url)])
    calls = _install_fake_httpx(monkeypatch, "request")

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert out["ok"] is True, out
    assert calls["json"]["size"] == "2816x512"
    img = Image.open(io.BytesIO(base64.b64decode(out["image"].split(",", 1)[1])))
    assert img.size == (779, 142)


def test_seededit_clean_rejects_unrepresentable_aspect_ratio(tmp_path, monkeypatch):
    """超过 8:1 的极端长条在 512-4096 约束下无法保持构图，直接给出可读错误。"""
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4100, 200), (250, 250, 248)).save(buf, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    _seed_session(tmp_path, [_page(image=url)])
    calls = _install_fake_httpx(monkeypatch, "request")

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert out["ok"] is False
    assert "长宽比" in out["error"]
    assert calls["post"] == 0


def test_seededit_clean_turns_off_upstream_watermark(tmp_path, monkeypatch):
    """上游默认在右下角打「AI生成」水印（2026-12-04 真卷实测）。

    这张图的下游是**打印**——水印会原样印在纸面上，正好压住页脚的联系方式。
    请求体必须显式关掉；`size` 同时要照旧显式指定，否则构图跑偏（两者是
    同一个 body，别在修水印时把比例契约丢掉）。
    """
    _seed_session(tmp_path, [_page(image=_png_url())])  # 40×60
    calls = _install_fake_httpx(monkeypatch, (40, 60))

    out = asyncio.run(hw.seededit_clean({"session_id": "s1", "page_n": 1}))

    assert out["ok"] is True, out
    body = calls.get("json") or {}
    assert body.get("watermark") is False, f"必须显式关水印，实际 body={body}"
    assert body.get("size"), "size 仍须显式指定，否则模型自猜比例"
    assert body.get("response_format") == "url"
