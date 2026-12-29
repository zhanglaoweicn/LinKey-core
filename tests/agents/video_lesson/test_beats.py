"""节拍（beats）契约与时间轴标注的回归用例。

2026-12-11：研究 OpenMAIC 的 action 流后确认，LinKey 课件「像 PPT 配旁白」
的机械成因是渲染器把 block 的出现时刻写死成 `20 + i*15` 帧——4 个 block 在
2.2 秒内全部出现，而这一幕的旁白长达 20 多秒，剩下的时间画面完全静止。

修复方向：幕（scene）仍是布局容器，新增 beats 描述「演出序列」——每一拍说一句
话，并指定这一拍结束时画面出现哪几个 block。时序不靠模型估：按 say 的字符权重
在整幕音频窗口内分配（与 split_captions 同一套权重），Python 侧算好写进 spec，
渲染器只读一个帧号。

这些用例锁住三件事：
1. 坏 beats 必须整组丢弃并回退旧行为，绝不因为演出失败而不出片；
2. 帧号计算必须可预测（首拍 = LEAD，单调递增，权重成比例）；
3. 没有 beats 的旧 spec 必须零改动。
"""

from __future__ import annotations

from deeptutor.agents.video_lesson.beats import (
    DRAW_MIN_WINDOW,
    DRAW_SETTLE,
    MAX_BEATS,
    stamp_beats,
)
from deeptutor.agents.video_lesson.lesson_spec import normalize_lesson_spec
from deeptutor.agents.video_lesson.narration import Clip

LEAD = 10  # timeline.LEAD_FRAMES，音频起点

_SAY1 = "先看这两个焦点。"
_SAY2 = "光线从F1出发打到椭圆上，反射后一定过F2。"
_SAY3 = "所以要求的是这条路径。"
_TEXT = _SAY1 + _SAY2 + _SAY3


def _blocks() -> list[dict]:
    return [
        {"type": "formula", "latex": "x^2/a^2+y^2/b^2=1"},
        {"type": "formula", "latex": "|AB|=8a/5"},
        {"type": "text", "text": "反射路径恒过另一焦点"},
    ]


def _spec(beats=None, *, text: str = _TEXT, blocks: list[dict] | None = None) -> dict:
    scene: dict = {
        "voice": "s1",
        "heading": "椭圆的光学性质",
        "blocks": blocks if blocks is not None else _blocks(),
    }
    if beats is not None:
        scene["beats"] = beats
    return {
        "title": "椭圆光学性质",
        "summary": "一句话",
        "narration": [{"id": "s1", "text": text}],
        "scenes": [scene],
    }


def _clip(frames: int = 300, text: str = _TEXT) -> Clip:
    return Clip(text=text, frames=frames, captions=[(0, text)])


def _codes(diagnostics) -> list[str]:
    return [item.code for item in diagnostics]


# ── 规范化：beats 契约 ────────────────────────────────────────────────────


def test_beats_are_kept_when_slices_join_to_narration() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None, normalized.error_messages()
    scene = normalized.spec["scenes"][0]
    assert [b["say"] for b in scene["beats"]] == [_SAY1, _SAY2, _SAY3]
    assert scene["beats"][0]["reveal"] == [0]
    assert "beats-dropped" not in _codes(normalized.diagnostics)


def test_rewritten_beats_beyond_tolerance_are_dropped() -> None:
    """say 和旁白不是同一段文字时，宁可不要演出，也不要音画错位。"""
    beats = [
        {"say": "完全另写的一句话。", "reveal": [0]},
        {"say": "还有一句也不一样。", "reveal": [1]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert "beats" not in scene
    assert "beats-dropped" in _codes(normalized.diagnostics)


def test_small_slice_drift_is_kept_with_a_note() -> None:
    """少一个标点不该整组丢弃——15% 以内的偏移只记 info。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3.rstrip("。"), "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert len(scene["beats"]) == 3
    assert "beats-slice-drift" in _codes(normalized.diagnostics)


def test_out_of_range_reveal_is_dropped_but_beats_survive() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0, 7]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert scene["beats"][0]["reveal"] == [0]
    assert "beat-reveal-dropped" in _codes(normalized.diagnostics)


def test_out_of_order_reveal_is_dropped_to_keep_layout_stable() -> None:
    """block 是纵向堆叠：上面的块不能比下面的块后出现，否则整摞会跳。"""
    beats = [
        {"say": _SAY1, "reveal": [2]},
        {"say": _SAY2, "reveal": [0]},
        {"say": _SAY3, "reveal": [1]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert scene["beats"][0]["reveal"] == [2]
    assert scene["beats"][1]["reveal"] == []
    assert scene["beats"][2]["reveal"] == []
    assert "beat-reveal-out-of-order" in _codes(normalized.diagnostics)


def test_too_many_beats_are_dropped_whole() -> None:
    beats = [{"say": "一。", "reveal": [0]} for _ in range(MAX_BEATS + 1)]
    normalized = normalize_lesson_spec(_spec(beats, text="一。" * (MAX_BEATS + 1)))
    assert normalized.spec is not None
    assert "beats" not in normalized.spec["scenes"][0]
    assert "beats-dropped" in _codes(normalized.diagnostics)


def test_empty_say_drops_the_whole_group() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": "  ", "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    assert "beats" not in normalized.spec["scenes"][0]
    assert "beats-dropped" in _codes(normalized.diagnostics)


def test_scene_without_beats_is_untouched() -> None:
    normalized = normalize_lesson_spec(_spec(None))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert "beats" not in scene
    assert scene["voice"] == "s1"
    assert len(scene["blocks"]) == 3


def test_spec_version_is_two() -> None:
    normalized = normalize_lesson_spec(_spec(None))
    assert normalized.spec is not None
    assert normalized.spec["spec_version"] == 2


# ── 标注：帧号计算 ────────────────────────────────────────────────────────


def _stamped(beats, *, frames: int = 300, text: str | None = None) -> dict:
    spec = _spec(beats, text=text if text is not None else _TEXT)
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None, normalized.error_messages()
    stamp_beats(normalized.spec, {"s1": _clip(frames, text if text is not None else _TEXT)})
    return normalized.spec["scenes"][0]


def test_equal_weight_beats_split_the_window_evenly() -> None:
    beats = [{"say": "甲甲", "reveal": [0]}, {"say": "乙乙", "reveal": [1]}, {"say": "丙丙", "reveal": [2]}]
    scene = _stamped(beats, text="甲甲乙乙丙丙")
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 100, LEAD + 200]


def test_heavier_beat_gets_a_longer_window() -> None:
    beats = [{"say": "甲", "reveal": [0]}, {"say": "乙乙乙乙", "reveal": [1]}]
    scene = _stamped(beats, text="甲乙乙乙乙")
    # 权重 1 : 4，总 5；300 帧的 1/5 = 60
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 60]


def test_block_reveal_frame_is_the_beat_that_first_shows_it() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [2]},
        {"say": _SAY3, "reveal": []},
    ]
    scene = _stamped(beats)
    at = [b["atFrames"] for b in scene["beats"]]
    assert scene["blocks"][0]["revealAtFrames"] == at[0]
    assert scene["blocks"][2]["revealAtFrames"] == at[1]


def test_unrevealed_block_still_appears_at_the_first_beat() -> None:
    """漏写的块不能永远不出现——宁可早出现，也不能缺内容。"""
    beats = [{"say": _SAY1, "reveal": [0]}, {"say": _SAY2 + _SAY3, "reveal": []}]
    scene = _stamped(beats)
    assert scene["blocks"][1]["revealAtFrames"] == LEAD
    assert scene["blocks"][2]["revealAtFrames"] == LEAD


def test_beats_without_any_reveal_keep_everything_visible() -> None:
    beats = [{"say": _SAY1, "reveal": []}, {"say": _SAY2 + _SAY3, "reveal": []}]
    scene = _stamped(beats)
    assert all(block["revealAtFrames"] == LEAD for block in scene["blocks"])


def test_single_sentence_scene_keeps_the_old_stagger() -> None:
    """只有一句话就没有"分拍"可言：spec 一字不改，渲染器继续用旧的固定 stagger。"""
    spec = _spec(None, text="先看这道题的条件。")
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(text="先看这道题的条件。")})
    assert diagnostics == []
    assert "beats" not in normalized.spec["scenes"][0]
    assert all(
        "revealAtFrames" not in block for block in normalized.spec["scenes"][0]["blocks"]
    )


def test_missing_beats_are_derived_from_the_sentences() -> None:
    """模型没写 beats 也要让画面跟话走——按旁白句号切，一句一块。"""
    normalized = normalize_lesson_spec(_spec(None))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert "beats" not in scene  # 规范化阶段不造节拍

    diagnostics = stamp_beats(normalized.spec, {"s1": _clip()})
    assert "beat-batch-reveal" not in [d.code for d in diagnostics]
    beats = scene["beats"]
    assert [b["say"] for b in beats] == [_SAY1, _SAY2, _SAY3]
    assert [b["reveal"] for b in beats] == [[0], [1], [2]]
    assert [b["atFrames"] for b in beats] == sorted(b["atFrames"] for b in beats)
    assert [block["revealAtFrames"] for block in scene["blocks"]] == [
        b["atFrames"] for b in beats
    ]


def test_derived_beats_merge_extra_blocks_into_the_last_beat() -> None:
    """块比句子多：多出来的块跟最后一拍一起上，绝不会有块永远不出现。"""
    raw = _spec(None, text=_SAY1 + _SAY2)
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    stamp_beats(normalized.spec, {"s1": _clip(frames=240, text=_SAY1 + _SAY2)})
    assert [b["reveal"] for b in scene["beats"]] == [[0], [1, 2]]
    assert all("revealAtFrames" in block for block in scene["blocks"])


def test_missing_clip_falls_back_to_planned_frames() -> None:
    spec = _spec([{"say": _SAY1, "reveal": [0]}, {"say": _SAY2 + _SAY3, "reveal": [1]}])
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None
    stamp_beats(normalized.spec, {})
    scene = normalized.spec["scenes"][0]
    assert scene["beats"][0]["atFrames"] == LEAD
    asset = scene["beats"][1]["atFrames"]
    assert LEAD < asset < LEAD + scene["frames"]


def test_revealing_everything_in_one_beat_is_reported() -> None:
    beats = [{"say": _SAY1, "reveal": [0, 1, 2]}, {"say": _SAY2 + _SAY3, "reveal": []}]
    spec = _spec(beats)
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip()})
    assert "beat-batch-reveal" in [item.code for item in diagnostics]


def test_at_frames_stay_inside_the_scene() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    scene = _stamped(beats, frames=48)
    assert all(LEAD <= b["atFrames"] <= LEAD + 48 for b in scene["beats"])


# ── 静止时长：本改动的验收口径 ────────────────────────────────────────────
# 「画面跟着话走」唯一能量化的指标是「最长连续静止」。20 秒的一幕配 3 拍，
# 每两次变化之间隔 6-7 秒，观感依旧是被动看图。诊断要把这件事报出来，
# 否则我们没有依据判断改完到底有没有变好。


def test_long_static_gap_is_reported() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    # 30 秒一幕 / 3 拍 → 最长一段静止远超 4 秒
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(frames=900)})
    gap = [d for d in diagnostics if d.code == "beat-static-gap"]
    assert gap, [d.code for d in diagnostics]
    seconds = float(gap[0].message.split("for ")[1].split("s;")[0])
    assert seconds > 4


def test_dense_beats_do_not_report_a_static_gap() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    # 6 秒一幕 / 3 拍 → 最长一段不足 4 秒，不该报
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(frames=180)})
    assert "beat-static-gap" not in [d.code for d in diagnostics]


def test_single_block_scene_is_not_flagged_for_static_gap() -> None:
    """只有一块的幕没有分拍空间，报静止时长是噪音（那是布局问题）。"""
    beats = [{"say": _SAY1, "reveal": [0]}, {"say": _SAY2 + _SAY3, "reveal": []}]
    spec = _spec(beats, blocks=[{"type": "text", "text": "只有一句话"}])
    normalized = normalize_lesson_spec(spec)
    assert normalized.spec is not None
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(frames=900)})
    assert "beat-static-gap" not in [d.code for d in diagnostics]


# ── 兜底推导的边界 ────────────────────────────────────────────────────────
# 英文课件也走同一条管线，句子切错会把一拍切成两拍、声音和画面对不上。


def test_derivation_handles_english_sentences() -> None:
    from deeptutor.agents.video_lesson.beats import derive_beats

    text = "First look at the two foci. Light from F1 reflects through F2. So this path is what we need."
    beats = derive_beats(text, 3)
    assert [b["say"] for b in beats] == [
        "First look at the two foci.",
        "Light from F1 reflects through F2.",
        "So this path is what we need.",
    ]


def test_derivation_does_not_split_on_a_decimal_point() -> None:
    from deeptutor.agents.video_lesson.beats import derive_beats

    text = "The slope is 1.5 here. Then plug it in to get the answer."
    beats = derive_beats(text, 2)
    assert len(beats) == 2
    assert beats[0]["say"] == "The slope is 1.5 here."


# ── P1：指向（focus）与停顿（think） ──────────────────────────────────────
# 指向 = 讲到某一块时把其余块压暗，观感上"老师的手指在动"。
# 停顿 = 说完最后一句留白，让学习者有时间自己想。
#
# 为什么 think 只能放在末拍：整幕旁白是一条 clip，音频是连续的。中间插静默
# 就等于把后半句整体往后推，音画会当场错位。幕尾留白没有这个问题（clip 结束后
# 本来就有 TAIL），而且「先想想，想好了我们看下一幕」正是需要停顿的位置。


def test_focus_kept_when_it_points_at_a_revealed_block() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0], "focus": 0},
        {"say": _SAY2, "reveal": [1], "focus": 1},
        {"say": _SAY3, "reveal": [2], "focus": 2},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    assert [b.get("focus") for b in normalized.spec["scenes"][0]["beats"]] == [0, 1, 2]


def test_focus_out_of_range_is_dropped_but_beats_survive() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0], "focus": 9},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert len(scene["beats"]) == 3
    assert "focus" not in scene["beats"][0]
    assert "beat-focus-dropped" in _codes(normalized.diagnostics)


def test_focus_on_a_block_that_is_not_on_screen_yet_is_dropped() -> None:
    """压暗一个还没出现的块没有意义，还会让"当前该看哪"变得莫名其妙。"""
    beats = [
        {"say": _SAY1, "reveal": [0], "focus": 2},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    assert "focus" not in normalized.spec["scenes"][0]["beats"][0]
    assert "beat-focus-dropped" in _codes(normalized.diagnostics)


def test_think_on_the_last_beat_is_kept() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2], "think": 45},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    assert normalized.spec["scenes"][0]["beats"][-1]["think"] == 45


def test_think_on_a_middle_beat_is_dropped() -> None:
    """中间插不了静默——音频是连续的，只能作废这个字段。"""
    beats = [
        {"say": _SAY1, "reveal": [0], "think": 45},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    assert "think" not in normalized.spec["scenes"][0]["beats"][0]
    assert "beat-think-dropped" in _codes(normalized.diagnostics)


def test_think_is_clamped_to_the_ceiling() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2], "think": 9999},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    beats_out = normalized.spec["scenes"][0]["beats"]
    assert beats_out[-1]["think"] == 90
    assert "beat-think-clamped" in _codes(normalized.diagnostics)


def test_focus_dims_the_other_blocks_until_the_next_beat() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1], "focus": 1},
        {"say": _SAY3, "reveal": [2], "focus": 2},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    stamp_beats(normalized.spec, {"s1": _clip(frames=300)})
    _b0, b1, b2 = (b["atFrames"] for b in scene["beats"])
    blocks = scene["blocks"]
    # 第 2 拍聚焦 block 1 → block 0(已在屏上)从第 2 拍压暗到第 3 拍；
    # block 1 这一拍不压暗，但第 3 拍换了焦点，它也会跟着暗下去。
    # 末拍一直压到这一幕结束（含尾部 20 帧），否则收尾会突然回亮。
    end = 10 + 300 + 20
    assert blocks[0]["dimSpans"] == [[b1, b2], [b2, end]]
    assert blocks[1]["dimSpans"] == [[b2, end]]
    # 最后一拍才出现的 block 2 全程都是焦点，不会被压暗
    assert blocks[2]["dimSpans"] == []


def test_no_focus_means_nothing_is_dimmed() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    stamp_beats(normalized.spec, {"s1": _clip(frames=300)})
    assert all(block["dimSpans"] == [] for block in scene["blocks"])


def test_think_extends_the_scene_so_the_pause_is_not_cut_off() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2], "think": 60},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    before = int(scene.get("frames") or 0)
    stamp_beats(normalized.spec, {"s1": _clip(frames=300)})
    # 渲染器与时间轴都按 max(frames, LEAD+audio+20) 取幕长，所以加长 frames 一处生效
    assert scene["frames"] >= 10 + 300 + 60
    assert scene["frames"] > before


def test_a_deliberate_thinking_pause_is_not_reported_as_a_static_gap() -> None:
    """刻意的停顿不是缺陷——把它算进静止时长，等于让诊断骂自己设计好的行为。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2], "think": 90},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    # 6 秒一幕：3 拍本来就密，末拍再停 3 秒也不该被报成"画面卡住"
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(frames=180)})
    codes = [d.code for d in diagnostics]
    assert "beat-static-gap" not in codes
    assert scene["frames"] >= 10 + 180 + 90


def test_total_thinking_pause_has_a_budget() -> None:
    """每幕都停下来"想一想"，节奏就散了——整节课的留白总量也要有上限。"""
    raw = {
        "title": "t",
        "summary": "s",
        "narration": [{"id": f"s{i}", "text": f"第{i}幕只说这一句。"} for i in (1, 2, 3)],
        "scenes": [
            {
                "voice": f"s{i}",
                "heading": f"幕{i}",
                "blocks": [{"type": "text", "text": f"内容{i}"}],
                "beats": [{"say": f"第{i}幕只说这一句。", "reveal": [0], "think": 90}],
            }
            for i in (1, 2, 3)
        ],
    }
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    assert "think-budget-exceeded" in _codes(normalized.diagnostics)


def test_a_single_pause_stays_within_budget() -> None:
    raw = {
        "title": "t",
        "summary": "s",
        "narration": [{"id": "s1", "text": "这一句说完就停一下。"}],
        "scenes": [{
            "voice": "s1",
            "heading": "幕",
            "blocks": [{"type": "text", "text": "内容"}],
            "beats": [{"say": "这一句说完就停一下。", "reveal": [0], "think": 60}],
        }],
    }
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    assert "think-budget-exceeded" not in _codes(normalized.diagnostics)


# ── P2：逐笔绘制（drawWindow） ────────────────────────────────────────────
# 分拍只决定「整块什么时候上屏」。几何/光学/流程这类块内部还是一口气铺满：
# 讲到第二条光线时三条早画完了。这里把块内部摊进它自己那一拍，渲染器只拿到
# 两个帧号，每个图元落在哪一帧由渲染器均分——它依旧是只读数字的消费者。

_GEO = {
    "type": "geometry",
    "points": [{"id": "A", "x": 100, "y": 100}, {"id": "B", "x": 500, "y": 100}],
    "segments": [{"from": "A", "to": "B"}],
}


def _draw_scene(beats, blocks, *, frames: int = 300) -> dict:
    raw = _spec(beats, blocks=blocks)
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None, normalized.error_messages()
    stamp_beats(normalized.spec, {"s1": _clip(frames=frames)})
    return normalized.spec["scenes"][0]


def test_draw_window_spans_this_beat_only() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    scene = _draw_scene(beats, [_GEO, {"type": "text", "text": "结论"}])
    at = [b["atFrames"] for b in scene["beats"]]
    # 几何块在第 1 拍上屏，就画到第 2 拍之前（留几帧给下一拍从画好的图上开始）
    assert scene["blocks"][0]["drawWindow"] == [at[0], at[1] - DRAW_SETTLE]


def test_only_drawable_blocks_get_a_window() -> None:
    """文字/公式没有「一笔一笔画」可言，给它们窗口只会让文字慢慢浮出来。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    scene = _draw_scene(beats, [_GEO, {"type": "text", "text": "结论"}])
    assert "drawWindow" in scene["blocks"][0]
    assert "drawWindow" not in scene["blocks"][1]


def test_last_beat_window_stops_at_the_audio_end() -> None:
    """末拍的窗口不能伸进 think 留白：停顿期间画面必须真的停住。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2], "think": 60},
    ]
    scene = _draw_scene(beats, [{"type": "text", "text": "条件"}, {"type": "text", "text": "整理"}, _GEO])
    window = scene["blocks"][2]["drawWindow"]
    assert scene["blocks"][2]["revealAtFrames"] == scene["beats"][2]["atFrames"]
    assert window[1] == LEAD + 300
    assert scene["frames"] >= LEAD + 300 + 60  # 幕确实被 think 拉长了
    assert window[1] < scene["frames"]


def test_window_too_short_is_skipped_so_nothing_flickers() -> None:
    """一拍只有几帧时逐个出现等于闪一下，不如一次画完。"""
    beats = [{"say": "甲", "reveal": [0]}, {"say": "乙" * 24, "reveal": [1]}]
    scene = _draw_scene(beats, [_GEO, {"type": "text", "text": "结论"}], frames=DRAW_MIN_WINDOW)
    assert "drawWindow" not in scene["blocks"][0]


def test_optics_and_flow_are_drawable_too() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    blocks = [
        {"type": "optics", "scene": "lens", "focal": 10, "objectDistance": 30},
        {"type": "flow", "steps": [{"title": "第一步"}, {"title": "第二步"}]},
        {"type": "text", "text": "结论"},
    ]
    scene = _draw_scene(beats, blocks)
    assert scene["blocks"][0]["drawWindow"][0] == scene["beats"][0]["atFrames"]
    assert scene["blocks"][1]["drawWindow"][0] == scene["beats"][1]["atFrames"]


def test_scene_without_beats_gets_no_draw_window() -> None:
    """没有分拍的幕（一句话）连 revealAtFrames 都没有，更不该有 drawWindow。"""
    raw = _spec(None, text="先说这一句。", blocks=[_GEO, {"type": "text", "text": "结论"}])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    stamp_beats(normalized.spec, {"s1": _clip(frames=300, text="先说这一句。")})
    assert "drawWindow" not in normalized.spec["scenes"][0]["blocks"][0]


# ── ①：用 TTS 报出的真实句边界，而不是字符权重 ──────────────────────────
# TTS 在合成时就吐出了每句的起点帧（edge-tts 的 SentenceBoundary、PCM 路径的
# 逐句拼接长度）。字符权重只是"没有真值时的估计"——既然有真值，就该用真值：
# 否则 beat-static-gap 报的是估出来的间隔，指向和绘制窗口也跟着一起偏。


def _clip_with(captions: list[tuple[int, str]], frames: int = 300) -> Clip:
    return Clip(text="".join(text for _, text in captions), frames=frames, captions=captions)


def _stamped_with(captions: list[tuple[int, str]], frames: int = 300) -> dict:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None, normalized.error_messages()
    stamp_beats(normalized.spec, {"s1": _clip_with(captions, frames)})
    return normalized.spec["scenes"][0]


def test_beats_snap_to_the_measured_sentence_boundaries() -> None:
    """TTS 说第 2 句从第 120 帧开始，画面就必须在第 120 帧换，而不是权重算的 62。"""
    scene = _stamped_with([(0, _SAY1), (120, _SAY2), (210, _SAY3)])
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 120, LEAD + 210]


def test_measured_boundaries_are_reported_in_the_diagnostics() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    diagnostics = stamp_beats(
        normalized.spec, {"s1": _clip_with([(0, _SAY1), (120, _SAY2), (210, _SAY3)])}
    )
    assert "beat-timing-from-captions" in [item.code for item in diagnostics]


def test_a_beat_spanning_two_sentences_starts_at_the_first_one() -> None:
    """一拍可能是两句（模型合并了），起点仍然取它覆盖的第一句。"""
    beats = [{"say": _SAY1, "reveal": [0]}, {"say": _SAY2 + _SAY3, "reveal": [1, 2]}]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    stamp_beats(normalized.spec, {"s1": _clip_with([(0, _SAY1), (100, _SAY2), (240, _SAY3)])})
    scene = normalized.spec["scenes"][0]
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 100]


def test_a_beat_splitting_one_sentence_interpolates_inside_that_sentence() -> None:
    """拍切在句子中间时没有真值可用，只能在这句的真实窗口里按字数插值。"""
    captions = [(0, _SAY1 + _SAY2), (200, _SAY3)]
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    stamp_beats(normalized.spec, {"s1": _clip_with(captions)})
    scene = normalized.spec["scenes"][0]
    # 第 2 拍起点 = 第 1 句字数 / 整条字幕字数 × 200 帧
    share = len(_SAY1) / (len(_SAY1) + len(_SAY2))
    assert scene["beats"][1]["atFrames"] == LEAD + round(share * 200)
    assert scene["beats"][2]["atFrames"] == LEAD + 200


def test_caption_text_that_does_not_match_the_narration_falls_back_to_weights() -> None:
    """TTS 可能把数字念成汉字、把符号读掉——对不上就别硬对，退回权重。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [1]},
        {"say": _SAY3, "reveal": [2]},
    ]
    normalized = normalize_lesson_spec(_spec(beats))
    assert normalized.spec is not None
    diagnostics = stamp_beats(
        normalized.spec,
        {"s1": _clip_with([(0, "第一句话。"), (120, "第二句话。"), (210, "第三句话。")])},
    )
    scene = normalized.spec["scenes"][0]
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 62, LEAD + 215]
    assert "beat-timing-from-captions" not in [item.code for item in diagnostics]


def test_a_single_caption_carries_no_boundary_so_weights_are_kept() -> None:
    """整条旁白只有一条字幕等于没有边界信息，硬用会把所有拍压到第 0 帧。"""
    scene = _stamped_with([(0, _SAY1 + _SAY2 + _SAY3)])
    assert [b["atFrames"] for b in scene["beats"]] == [LEAD, LEAD + 62, LEAD + 215]


def test_measured_frames_are_clamped_inside_the_scene() -> None:
    """音频比字幕短（或字幕报错）时不能把拍推到幕外。"""
    scene = _stamped_with([(0, _SAY1), (240, _SAY2), (900, _SAY3)], frames=300)
    assert all(LEAD <= b["atFrames"] <= LEAD + 300 for b in scene["beats"])
    assert scene["beats"][2]["atFrames"] == LEAD + 300


# ── ②：指向下沉到元素级 ──────────────────────────────────────────────────
# OpenMAIC 的 spotlight 是 `{elementId, dimOpacity}`——指一页里的**某一个元素**。
# 我们原来只能指一整块，"指着 F₁ 这个点"做不到：几何块整块不压暗，等于没指。
# 现在 focus 可以带一个元素选择器，Python 只负责把它翻译成帧区间，渲染器照旧只读数字。


def _geo_scene(beats, blocks=None) -> dict:
    blocks = blocks if blocks is not None else [_GEO]
    normalized = normalize_lesson_spec(_spec(beats, blocks=blocks))
    assert normalized.spec is not None, normalized.error_messages()
    stamp_beats(normalized.spec, {"s1": _clip(frames=300)})
    return normalized.spec["scenes"][0]


def test_focus_can_name_a_point_inside_a_geometry_block() -> None:
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": []},
        {"say": _SAY3, "reveal": [], "focus": {"block": 0, "element": "point:A"}},
    ]
    scene = _geo_scene(beats)
    assert scene["beats"][2]["focus"] == 0
    assert scene["beats"][2]["focusElement"] == "point:A"


def test_element_focus_that_does_not_exist_falls_back_to_the_block() -> None:
    """写了个不存在的点：退回整块指向，别把这一拍的打光整个丢掉。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "point:Z"}},
        {"say": _SAY3, "reveal": []},
    ]
    raw = _spec(beats, blocks=[_GEO])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    beat = normalized.spec["scenes"][0]["beats"][1]
    assert beat["focus"] == 0
    assert "focusElement" not in beat
    assert "beat-focus-element-dropped" in _codes(normalized.diagnostics)


def test_segment_selector_ignores_endpoint_order() -> None:
    """`segment:P-A` 和 `segment:A-P` 是同一条边；模型不必记住点的书写顺序。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "segment:B-A"}},
        {"say": _SAY3, "reveal": []},
    ]
    assert _geo_scene(beats)["beats"][1]["focusElement"] == "segment:A-B"


def test_element_focus_writes_a_spot_span_on_the_block() -> None:
    """整块不压暗（它是焦点），压暗与高亮交给块内部的 spotSpans。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "point:A"}},
        {"say": _SAY3, "reveal": []},
    ]
    scene = _geo_scene(beats)
    _b0, b1, b2 = (b["atFrames"] for b in scene["beats"])
    assert scene["blocks"][0]["spotSpans"] == [[b1, b2, "point:A"]]
    assert scene["blocks"][0]["dimSpans"] == []


def test_spot_spans_are_merged_so_the_element_stays_lit() -> None:
    """连续两拍指同一个点不该中间闪一下：同一目标相邻区间合并成一段。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "point:A"}},
        {"say": _SAY3, "reveal": [], "focus": {"block": 0, "element": "point:A"}},
    ]
    scene = _geo_scene(beats)
    marks = [b["atFrames"] for b in scene["beats"]]
    b1, b2 = marks[1], marks[2]
    assert scene["blocks"][0]["spotSpans"] == [[b1, 10 + 300 + 20, "point:A"]]
    assert b2 > b1
    assert len(scene["blocks"][0]["spotSpans"]) == 1


def test_flow_step_selector_is_validated_against_the_steps() -> None:
    flow = {"type": "flow", "steps": [{"title": "读条件"}, {"title": "列式"}]}
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "step:1"}},
        {"say": _SAY3, "reveal": [], "focus": {"block": 0, "element": "step:9"}},
    ]
    raw = _spec(beats, blocks=[flow])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert scene["beats"][1]["focusElement"] == "step:1"
    assert "focusElement" not in scene["beats"][2]
    assert "beat-focus-element-dropped" in _codes(normalized.diagnostics)


def test_optics_can_point_at_one_ray_or_the_image() -> None:
    optics = {"type": "optics", "scene": "lens", "focal": 10, "objectDistance": 30}
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "ray:1"}},
        {"say": _SAY3, "reveal": [], "focus": {"block": 0, "element": "image"}},
    ]
    raw = _spec(beats, blocks=[optics])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    scene = normalized.spec["scenes"][0]
    assert scene["beats"][1]["focusElement"] == "ray:1"
    assert scene["beats"][2]["focusElement"] == "image"
    assert "beat-focus-element-dropped" not in _codes(normalized.diagnostics)


def test_selector_for_the_wrong_block_type_is_dropped() -> None:
    """给文字块写 point:A 没有意义，按写错处理。"""
    beats = [
        {"say": _SAY1, "reveal": [0]},
        {"say": _SAY2, "reveal": [], "focus": {"block": 0, "element": "point:A"}},
        {"say": _SAY3, "reveal": []},
    ]
    raw = _spec(beats, blocks=[{"type": "text", "text": "条件"}])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    assert "focusElement" not in normalized.spec["scenes"][0]["beats"][1]
    assert "beat-focus-element-dropped" in _codes(normalized.diagnostics)


def test_table_gets_item_window_for_staged_rows() -> None:
    """表格/要点/流程图块要拿到整幕音频窗口，渲染器才能逐行显现并高亮。"""
    table = {"type": "table", "headers": ["步骤", "结果"], "rows": [["一", "x=1"], ["二", "x=2"], ["三", "x=3"]]}
    beats = [
        {"say": _SAY1, "reveal": [0], "focus": 0},
        {"say": _SAY2, "reveal": [], "focus": 0},
        {"say": _SAY3, "reveal": [], "focus": 0},
    ]
    raw = _spec(beats, blocks=[table])
    normalized = normalize_lesson_spec(raw)
    assert normalized.spec is not None
    spec = normalized.spec
    clip = _clip(frames=300)
    stamp_beats(spec, {"s1": clip})
    block = spec["scenes"][0]["blocks"][0]
    first = spec["scenes"][0]["beats"][0]["atFrames"]
    assert block["itemWindow"] == [first, 10 + 300]
    assert "drawWindow" not in block


def test_active_item_window_is_not_reported_as_static_gap() -> None:
    flow = {
        "type": "flow",
        "steps": [{"title": "第一步"}, {"title": "第二步"}, {"title": "第三步"}],
    }
    text = {"type": "text", "text": "说明"}
    beats = [
        {"say": _SAY1, "reveal": [0], "focus": 0},
        {"say": _SAY2, "reveal": [], "focus": 0},
        {"say": _SAY3, "reveal": [1]},
    ]
    normalized = normalize_lesson_spec(_spec(beats, blocks=[flow, text]))
    assert normalized.spec is not None
    diagnostics = stamp_beats(normalized.spec, {"s1": _clip(frames=900)})
    assert "beat-static-gap" not in [d.code for d in diagnostics]
    block = normalized.spec["scenes"][0]["blocks"][0]
    assert block["itemWindow"] == [LEAD, LEAD + 900]
