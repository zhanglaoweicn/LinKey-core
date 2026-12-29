# -*- coding: utf-8 -*-
"""百度 OCR 读题通道（baidu_ocr）单元测试。

不打网络：解析/归一化/设置/通道判定全走纯函数与注入形态。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.agents.homework_reader.baidu_ocr import (
    DEFAULT_SETTINGS,
    _is_layout_noise,
    group_qianfan_blocks,
    is_bearer_key,
    is_configured,
    load_settings,
    normalize_qus_result,
    normalize_vlm_result,
    parse_qianfan_blocks,
    resolve_engine,
    resolve_reader_channel,
    save_settings,
)


# ─────────────────── 四角点 → 归一化 xywh ───────────────────


def _quad(x1, y1, x2, y2, x3, y3, x4, y4):
    return [[x1, y1], [x2, y2], [x3, y3], [x4, y4]]


class TestQuadToXYWH:
    def test_basic_pixels_normalized(self):
        from deeptutor.agents.homework_reader.baidu_ocr import _quad_to_xywh

        # 1000x1000 图上 (100,200)-(300,400) 的矩形
        quad = _quad(100, 200, 300, 200, 300, 400, 100, 400)
        assert _quad_to_xywh(quad, 1000, 1000) == [0.1, 0.2, 0.2, 0.2]

    def test_flat_form(self):
        from deeptutor.agents.homework_reader.baidu_ocr import _quad_to_xywh

        flat = [0, 0, 500, 0, 500, 500, 0, 500]
        assert _quad_to_xywh(flat, 1000, 1000) == [0.0, 0.0, 0.5, 0.5]

    def test_invalid_returns_none(self):
        from deeptutor.agents.homework_reader.baidu_ocr import _quad_to_xywh

        assert _quad_to_xywh(None, 1000, 1000) is None
        assert _quad_to_xywh([1, 2, 3], 1000, 1000) is None  # 点数不对
        assert _quad_to_xywh(_quad(0, 0, 0, 0, 0, 0, 0, 0), 1000, 1000) is None  # 退化

    def test_zero_size_falls_back_to_1000_grid(self):
        from deeptutor.agents.homework_reader.baidu_ocr import _quad_to_xywh

        quad = _quad(0, 0, 500, 0, 500, 500, 0, 500)
        assert _quad_to_xywh(quad, 0, 0) == [0.0, 0.0, 0.5, 0.5]


# ─────────────────── qus_result 归一化 ───────────────────


def _sample_qus(**overrides):
    base = {
        "qus_type": 0,
        "qus_probability": 0.92,
        "qus_location": _quad(50, 100, 950, 100, 950, 400, 50, 400),
        "elem_text": {
            "stem_text": "下列说法正确的是",
            "option_text": "A．太阳从东边升起\nB．太阳从西边升起",
            "answer_text": "",
        },
        "qus_element": [
            {"elem_type": 2, "elem_location": _quad(600, 350, 950, 350, 950, 400, 600, 400)},
        ],
    }
    base.update(overrides)
    return base


class TestNormalizeQusResult:
    def test_full_mapping(self):
        raw = {"qus_result": [_sample_qus()]}
        out = normalize_qus_result(raw, 1000, 1000)
        assert len(out) == 1
        q = out[0]
        assert q["question_text"] == "下列说法正确的是"
        assert q["options"] == {"A": "太阳从东边升起", "B": "太阳从西边升起"}
        assert q["bbox"] == {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.3}
        assert q["answer_bbox"] == {"x": 0.6, "y": 0.35, "w": 0.35, "h": 0.05}
        assert 0.0 <= q["confidence"] <= 1.0
        assert q["qus_type"] == "choice"

    def test_missing_stem_dropped(self):
        raw = {"qus_result": [_sample_qus(elem_text={"stem_text": "", "option_text": "A．x"})]}
        assert normalize_qus_result(raw, 1000, 1000) == []

    def test_no_answer_element_no_bbox(self):
        qus = _sample_qus(qus_element=[])
        raw = {"qus_result": [qus]}
        q = normalize_qus_result(raw, 1000, 1000)[0]
        assert q["answer_bbox"] is None

    def test_qus_type_labels(self):
        for qtype, label in [(1, "judge"), (2, "blank"), (3, "qa"), (4, "other")]:
            raw = {"qus_result": [_sample_qus(qus_type=qtype)]}
            assert normalize_qus_result(raw, 1000, 1000)[0]["qus_type"] == label


# ─────────────────── 真实响应形态回归（2026-12-04 端到端实测发现） ───────────────────
#: paper_cut_edu 线上实测返回形态与文档/fixture 不同：
#: ① qus_location/elem_location = {"points":[{"x":..,"y":..}]} 字典包裹点对象；
#: ② qus_type / elem_type 是字符串（"0"/"2"）而非 int。
#: 两者都曾导致 normalize_qus_result 全题丢弃，此处固化为回归用例。


def _points_quad(x1, y1, x2, y2, x3, y3, x4, y4):
    return {"points": [{"x": x1, "y": y1}, {"x": x2, "y": y2},
                       {"x": x3, "y": y3}, {"x": x4, "y": y4}]}


def _live_sample_qus(**overrides):
    """按线上真实响应 1:1 构造（字符串枚举 + points 包裹 + 单行选项拼接）。"""
    base = {
        "qus_type": "0",
        "qus_probability": 0.9027468562,
        "qus_location": _points_quad(548, 446, 1518, 437, 1517, 557, 552, 564),
        "qus_element": [
            {"elem_type": "0", "elem_location": _points_quad(560, 458, 932, 452, 932, 489, 561, 497),
             "elem_word": [{"word": "1.下列各数中,最小的数是()", "word_type": "print"}]},
            {"elem_type": "2", "elem_location": _points_quad(1200, 460, 1400, 460, 1400, 540, 1200, 540),
             "elem_word": [{"word": "-5", "word_type": "hand"}]},
        ],
        "elem_text": {
            "answer_text": "",
            "option_text": "D.-5 C.1 B.0 A.-3",
            "subqus_text": "",
            "interpretation_text": "",
            "stem_text": "1.下列各数中,最小的数是()",
        },
    }
    base.update(overrides)
    return base


class TestLiveResponseShape:
    def test_points_dict_quad_accepted(self):
        out = normalize_qus_result({"qus_result": [_live_sample_qus()]}, 2560, 1920)
        assert len(out) == 1
        x, y, w, h = (out[0]["bbox"][k] for k in ("x", "y", "w", "h"))
        assert x > 0 and y > 0 and w > 0 and h > 0

    def test_string_enum_types(self):
        out = normalize_qus_result({"qus_result": [_live_sample_qus()]}, 2560, 1920)
        q = out[0]
        assert q["qus_type"] == "choice"
        # elem_type "2"（手写作答）必须被识别为答案框
        assert q["answer_bbox"] is not None

    def test_inline_options_split(self):
        out = normalize_qus_result({"qus_result": [_live_sample_qus()]}, 2560, 1920)
        assert out[0]["options"] == {"A": "-3", "B": "0", "C": "1", "D": "-5"}

    def test_string_elem_type_fallback_stem(self):
        # splice_text 未生效时（stem_text 空），手拼题干兜底必须吃字符串 elem_type
        qus = _live_sample_qus(elem_text={"answer_text": "", "option_text": "", "subqus_text": "", "stem_text": ""})
        out = normalize_qus_result({"qus_result": [qus]}, 2560, 1920)
        assert len(out) == 1
        assert out[0]["question_text"].startswith("1.下列各数中")

    def test_low_confidence_empty_block_dropped(self):
        # 线上实测的误检块：qus_element 空、无 elem_text、prob 0.18
        junk = {"qus_type": "3", "qus_probability": 0.177,
                "qus_location": _points_quad(570, 1393, 1622, 1383, 1639, 1888, 561, 1907),
                "qus_element": []}
        raw = {"qus_result": [_live_sample_qus(), junk]}
        out = normalize_qus_result(raw, 2560, 1920)
        assert len(out) == 1

    def test_bad_probability_clamped(self):
        raw = {"qus_result": [_sample_qus(qus_probability="oops")]}
        assert normalize_qus_result(raw, 1000, 1000)[0]["confidence"] == 0.5

    def test_fallback_stem_from_elements(self):
        """splice_text 未开时从 qus_element 拼题干。"""
        qus = _sample_qus(elem_text={})
        qus["qus_element"] = [
            {"elem_type": 0, "elem_word": [{"word": "计算 1+1="}]},
            {"elem_type": 2, "elem_word": [{"word": "2"}]},
        ]
        raw = {"qus_result": [qus]}
        out = normalize_qus_result(raw, 1000, 1000)
        assert out[0]["question_text"] == "计算 1+1="


# ─────────────────── 设置与通道判定 ───────────────────


class TestSettingsAndChannel:
    def test_defaults_when_missing(self, tmp_path: Path):
        settings = load_settings(tmp_path / "absent.json")
        assert settings["channel"] == DEFAULT_SETTINGS["channel"]
        assert settings["api_key"] == ""

    def test_save_and_reload_roundtrip(self, tmp_path: Path):
        target = tmp_path / "baidu_ocr.json"
        save_settings({"api_key": "k1", "secret_key": "s1", "channel": "baidu_ocr"}, target)
        loaded = json.loads(target.read_text(encoding="utf-8"))
        assert loaded["api_key"] == "k1"
        settings = load_settings(target)
        assert settings["channel"] == "baidu_ocr"
        assert is_configured(settings)

    def test_env_overrides(self, tmp_path: Path, monkeypatch):
        target = tmp_path / "baidu_ocr.json"
        monkeypatch.setenv("BAIDU_OCR_API_KEY", "env-k")
        monkeypatch.setenv("BAIDU_OCR_SECRET_KEY", "env-s")
        settings = load_settings(target)
        assert settings["api_key"] == "env-k"
        assert settings["secret_key"] == "env-s"
        assert is_configured(settings)

    def test_resolve_unconfigured_falls_to_vision(self):
        """没填 Key 时即便 channel=baidu_ocr 也走 vision（静默降级不浪费 RTT）。"""
        settings = {**DEFAULT_SETTINGS, "channel": "baidu_ocr", "api_key": "", "secret_key": ""}
        assert resolve_reader_channel(settings) == "vision_llm"

    def test_resolve_configured_baidu(self):
        settings = {**DEFAULT_SETTINGS, "channel": "baidu_ocr", "api_key": "k", "secret_key": "s"}
        assert resolve_reader_channel(settings) == "baidu_ocr"

    def test_resolve_vision_default(self):
        settings = {**DEFAULT_SETTINGS, "api_key": "k", "secret_key": "s"}
        assert resolve_reader_channel(settings) == "vision_llm"

    def test_one_leg_missing_not_configured(self):
        assert not is_configured({**DEFAULT_SETTINGS, "api_key": "k", "secret_key": ""})


# ─────────────────── agent 导入完整性 ───────────────────


def test_agent_module_imports_baidu_path():
    """agent 里的通道钩子必须可导入（防拼写/依赖错误导致读题主链路崩溃）。"""
    import deeptutor.agents.homework_reader.homework_reader_agent as m

    assert hasattr(m.HomeworkReaderAgent, "_read_via_baidu")
    assert hasattr(m.HomeworkReaderAgent, "process")


# ─────────────────── 千帆 unlimited-ocr 引擎 ───────────────────

_QF_SAMPLE = (
    "<PAGE>"
    "<BLOCK>title[71, 78, 333, 152]<FORK>数学随堂测验\n"
    "<BLOCK>text[71, 238, 568, 316]<FORK>1. 计算：$25 + 37 =$ ___\n"
    "<BLOCK>text[68, 439, 690, 515]<FORK>2. 解方程：$2x + 3 = 11$，求 $x$。\n"
    "<BLOCK>text[68, 638, 631, 814]<FORK>3. 选择题：下列哪个是偶数？\n"
    "A. 7  B. 12  C. 15"
)


class TestParseQianfanBlocks:
    def test_blocks_parsed_with_normalized_bbox(self):
        blocks = parse_qianfan_blocks(_QF_SAMPLE)
        assert len(blocks) == 4
        assert blocks[0]["type"] == "title"
        assert blocks[0]["bbox"] == [0.071, 0.078, 0.262, 0.074]
        assert blocks[1]["text"].startswith("1. 计算")

    def test_empty_and_garbage(self):
        assert parse_qianfan_blocks("") == []
        assert parse_qianfan_blocks("no blocks here") == []


class TestGroupQianfanBlocks:
    def test_three_questions_grouped(self):
        blocks = parse_qianfan_blocks(_QF_SAMPLE)
        problems, title = group_qianfan_blocks(blocks)
        assert title == "数学随堂测验"
        assert len(problems) == 3
        # 第 1 题：题号行触发新题
        assert problems[0]["question_text"].startswith("1. 计算")
        assert problems[0]["bbox"] == [0.071, 0.238, 0.497, 0.078]
        # 第 3 题：选项行并入 options 且同行多选项拆开
        assert problems[2]["qus_type"] == "choice"
        assert problems[2]["options"] == {"A": "7", "B": "12", "C": "15"}
        assert "下列哪个是偶数" in problems[2]["question_text"]
        assert "A." not in problems[2]["question_text"]

    def test_single_question_photo_no_qnum(self):
        """无题号的整页（单题拍照）收敛为一个题。"""
        blocks = [
            {"type": "text", "bbox": [0.1, 0.1, 0.8, 0.1], "text": "解方程：x + 1 = 2"},
        ]
        problems, title = group_qianfan_blocks(blocks)
        assert title == ""
        assert len(problems) == 1
        assert problems[0]["question_text"] == "解方程：x + 1 = 2"

    def test_subquestion_paren_not_new_problem(self):
        """（1）/ (1) 子题行不是新题——必须并入当前题。"""
        blocks = [
            {"type": "text", "bbox": [0.1, 0.1, 0.8, 0.05], "text": "4. 解答下列各题"},
            {"type": "text", "bbox": [0.1, 0.2, 0.8, 0.05], "text": "(1) 计算 3+4"},
            {"type": "text", "bbox": [0.1, 0.3, 0.8, 0.05], "text": "(2) 计算 5+6"},
        ]
        problems, _ = group_qianfan_blocks(blocks)
        assert len(problems) == 1
        assert "(2)" in problems[0]["question_text"]

    def test_leading_header_becomes_title_not_problem(self):
        """手写引擎无 title 类型：题号前的卷名行提为 paper_title，不生成伪题目。"""
        blocks = [
            {"type": "text", "bbox": [0.07, 0.078, 0.25, 0.07], "text": "数学随堂测验"},
            {"type": "text", "bbox": [0.075, 0.24, 0.38, 0.068], "text": "1.计算:25+37="},
            {"type": "text", "bbox": [0.071, 0.438, 0.61, 0.07], "text": "2.解方程:2x+3=11"},
        ]
        problems, title = group_qianfan_blocks(blocks)
        assert title == "数学随堂测验"
        assert len(problems) == 2
        assert all(not p["question_text"].startswith("数学") for p in problems)


class TestEngineRouting:
    def test_bearer_key_detection(self):
        assert is_bearer_key("bce-v3/ALTAK-abc/xyz")
        assert not is_bearer_key("ALTAK-abc")
        assert not is_bearer_key("")

    def test_auto_routes_by_credential_shape(self):
        qf = {**DEFAULT_SETTINGS, "api_key": "bce-v3/ALTAK-a/b"}
        assert resolve_engine(qf) == "qianfan_unlimited"
        pair = {**DEFAULT_SETTINGS, "api_key": "ALTAK-a", "secret_key": "s"}
        assert resolve_engine(pair) == "paper_cut_edu"

    def test_explicit_engine_wins(self):
        s = {**DEFAULT_SETTINGS, "engine": "paper_cut_edu", "api_key": "bce-v3/ALTAK-a/b"}
        assert resolve_engine(s) == "paper_cut_edu"

    def test_bearer_key_configured_without_secret(self):
        """千帆单串 Key 不需要 secret_key 即算接通。"""
        s = {**DEFAULT_SETTINGS, "api_key": "bce-v3/ALTAK-a/b", "secret_key": ""}
        assert is_configured(s)
        assert resolve_reader_channel({**s, "channel": "baidu_ocr"}) == "baidu_ocr"


# ─────────────────── 手写识别引擎（切题降级） ───────────────────


class TestHandwritingNormalize:
    def test_lines_to_blocks(self):
        from deeptutor.agents.homework_reader.baidu_ocr import normalize_handwriting_lines

        data = {
            "words_result_num": 3,
            "words_result": [
                {"words": "1. 计算 25 + 37", "location": {"left": 100, "top": 200, "width": 500, "height": 50}},
                {"words": "2. 解方程 2x + 3 = 11", "location": {"left": 100, "top": 400, "width": 600, "height": 50}},
                {"words": "   ", "location": {"left": 0, "top": 0, "width": 10, "height": 10}},  # 空行丢弃
            ],
        }
        blocks = normalize_handwriting_lines(data, 1000, 1000)
        assert len(blocks) == 2
        assert blocks[0]["text"] == "1. 计算 25 + 37"
        assert blocks[0]["bbox"] == [0.1, 0.2, 0.5, 0.05]
        assert blocks[0]["type"] == "text"

    def test_grouped_into_problems(self):
        """手写行 → 块 → 题号聚合，选项行并入 options（全链路一致性）。"""
        from deeptutor.agents.homework_reader.baidu_ocr import normalize_handwriting_lines

        data = {
            "words_result": [
                {"words": "1. 计算 3 + 4 = ___", "location": {"left": 50, "top": 100, "width": 400, "height": 40}},
                {"words": "2. 选择：哪个是偶数？", "location": {"left": 50, "top": 200, "width": 400, "height": 40}},
                {"words": "A. 7  B. 12  C. 15", "location": {"left": 80, "top": 260, "width": 350, "height": 40}},
            ],
        }
        blocks = normalize_handwriting_lines(data, 1000, 1000)
        problems, title = group_qianfan_blocks(blocks)
        assert title == ""
        assert len(problems) == 2
        assert problems[1]["qus_type"] == "choice"
        assert problems[1]["options"] == {"A": "7", "B": "12", "C": "15"}

    def test_bad_location_dropped(self):
        from deeptutor.agents.homework_reader.baidu_ocr import normalize_handwriting_lines

        data = {"words_result": [
            {"words": "无框的行", "location": None},
            {"words": "零宽的行", "location": {"left": 0, "top": 0, "width": 0, "height": 0}},
        ]}
        assert normalize_handwriting_lines(data, 1000, 1000) == []


def test_vision_result_marks_channel(monkeypatch):
    """vision 通道：无视觉模型时返回 no_vision 结构化错误（不抛异常）。"""
    import asyncio

    from deeptutor.agents.homework_reader.homework_reader_agent import HomeworkReaderAgent

    agent = HomeworkReaderAgent.__new__(HomeworkReaderAgent)
    # 强制 OCR 通道判定为 vision_llm（绕开本机真实设置）
    monkeypatch.setattr(
        "deeptutor.agents.homework_reader.baidu_ocr.resolve_reader_channel",
        lambda: "vision_llm",
    )
    # 强制无视觉模型 → 门禁返回可行动的结构化错误
    monkeypatch.setattr(
        "deeptutor.agents.homework_reader.homework_reader_agent.select_vision_profile",
        lambda catalog=None: None,
    )
    result = asyncio.run(agent.process("data:image/png;base64,AAAA"))
    assert result["error_kind"] == "no_vision"
    assert result["problems"] == []


def test_telemetry_event_written(tmp_path: Path, monkeypatch):
    """通道遥测落盘（2MB 轮转/静默失败语义）。"""
    from deeptutor.agents.homework_reader.baidu_ocr import log_reader_event

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    log_reader_event(channel="baidu_ocr", source="process", ok=True,
                     n_problems=3, latency_ms=1500)
    log_reader_event(channel="vision_llm", source="process", ok=False,
                     n_problems=0, latency_ms=4000, error="boom", fallback=True)
    target = tmp_path / "data" / "user" / "telemetry" / "reader_channel.jsonl"
    lines = [json.loads(x) for x in target.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(lines) == 2
    assert lines[0]["channel"] == "baidu_ocr" and lines[0]["n_problems"] == 3
    assert lines[1]["fallback"] is True and lines[1]["error"] == "boom"


class TestLayoutNoiseFilter:
    """版面噪声过滤（2026-12-04 真卷端到端实测发现的切题引擎噪声）。"""

    def test_footer_ad_dropped(self):
        qus = _live_sample_qus(elem_text={"stem_text": "若发现错漏或其它问题,敬请联系:13807693898(王老师)", "option_text": "", "answer_text": ""})
        assert normalize_qus_result({"qus_result": [qus]}, 2560, 1920) == []

    def test_answer_header_dropped(self):
        qus = _live_sample_qus(elem_text={"stem_text": "6 8 9 5 10 4 11 3 2 12 1 题号 答案", "option_text": "", "answer_text": ""})
        assert normalize_qus_result({"qus_result": [qus]}, 2560, 1920) == []

    def test_option_fragment_dropped(self):
        qus = _live_sample_qus(elem_text={"stem_text": "C.-a2-b2 B.a2+b2 A.-a2+b2", "option_text": "", "answer_text": ""})
        assert normalize_qus_result({"qus_result": [qus]}, 2560, 1920) == []

    def test_real_question_kept(self):
        qus = _live_sample_qus(elem_text={"stem_text": "(2) -xy+(10xy-3x2-2y2)-3(2xy-x2)，其中x=2", "option_text": "", "answer_text": ""})
        assert len(normalize_qus_result({"qus_result": [qus]}, 2560, 1920)) == 1

    def test_numbered_question_kept(self):
        qus = _live_sample_qus(elem_text={"stem_text": "7.下列计算正确的是", "option_text": "A. 3a-2a=1", "answer_text": ""})
        assert len(normalize_qus_result({"qus_result": [qus]}, 2560, 1920)) == 1


class TestVlmEngine:
    """paper_cut_edu_vlm 多模态切题引擎（2026-12-04 真卷实测形态）。"""

    @staticmethod
    def _vlm_qus():
        return {
            "qus_result": [
                {
                    "qus_id": 1,
                    "location": {"qus_location": [911.7, 22.2, 447.6, 79.9]},
                    "qus_elements": {
                        "qus_words": "一个多项式减去 $ -2a^{3} $ 的结果是 $ a^{2}-b^{2} $，则这个整式是",
                        "qus_choices": [
                            {"choices_label": "C", "choices_text": "$ -a^{2}-b^{2} $",
                             "choices_box": [1273.8, 33.6, 76.5, 26.5]},
                            {"choices_label": "A", "choices_text": "$ a^{2}+b^{2} $",
                             "choices_box": [1100.0, 33.6, 76.5, 26.5]},
                        ],
                        "qus_ans": [], "qus_media": [], "subQs": [],
                    },
                },
                {
                    "qus_id": 2,
                    "location": {"qus_location": [151.3, 465.3, 765.1, 301.1]},
                    "qus_elements": {
                        "qus_words": "19.（8分）在求 $ (-3x^{2}+2xy-y^{2})-(2y^{2}+2xy-3x^{2}) $ 的值",
                        "qus_choices": [],
                        "qus_ans": [{"ans_words": "解：$-3y^{2}$",
                                     "ans_location": [159.7, 533.6, 565.4, 232.8]}],
                        "qus_media": [], "subQs": [],
                    },
                },
                {   # 版面噪声：大题标题
                    "qus_id": 3,
                    "location": {"qus_location": [0.0, 111.3, 929.8, 153.9]},
                    "qus_elements": {
                        "qus_words": "一、选择题（本大题满分36分，每小题3分） 请你依次为正确的答案的字母代号填写在下表相应题号的方格内：",
                        "qus_choices": [], "qus_ans": [], "qus_media": [], "subQs": [],
                    },
                },
            ],
        }

    def test_normalize_vlm_result(self):
        out = normalize_vlm_result(self._vlm_qus(), 2560, 1920)
        assert len(out) == 2  # 大题标题被过滤
        q0, q1 = out
        assert q0["qus_type"] == "choice"
        assert "$ -2a^{3} $" in q0["question_text"]  # LaTeX 原样保留
        assert q0["options"] == {"A": "$ a^{2}+b^{2} $", "C": "$ -a^{2}-b^{2} $"}
        assert q0["bbox"] == [0.3561, 0.0116, 0.1748, 0.0416]
        assert q1["qus_type"] == "qa"
        assert q1["answer_text"].startswith("解：")
        assert q1["answer_bbox"] == [0.0624, 0.2779, 0.2209, 0.1213]

    def test_resolve_engine_auto_ak_sk_prefers_coverage(self):
        """auto + AK/SK → paper_cut_edu（覆盖率优先，vlm 是显式高质量选项）。"""
        s = {"api_key": "ak123", "secret_key": "sk456"}
        assert resolve_engine(s) == "paper_cut_edu"

    def test_resolve_engine_explicit(self):
        assert resolve_engine({"engine": "paper_cut_edu"}) == "paper_cut_edu"
        assert resolve_engine({"engine": "paper_cut_vlm"}) == "paper_cut_vlm"
        assert resolve_engine({"api_key": "bce-v3/ALTAK-x/y"}) == "qianfan_unlimited"

    def test_section_header_noise(self):
        assert _is_layout_noise("二、填空题（本大题满分12分，每小题3分）")
        assert _is_layout_noise("三、解答题（本大题满分72分）")
        assert not _is_layout_noise("21.（12分）【阅读理解】若a-b>0，则a>b")
