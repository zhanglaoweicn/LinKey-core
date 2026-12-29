"""题面清洗：交接提示词里的「指令」不许进课件。

2026-12-11 真机：课件标题显示成"请把这道题做成一段简短讲解视频/课件…"，
同题缓存键随入口文案变化（同一道题从课件页和作业页生成两次）。
五个入口都会把「指令 + 题目：题干」拼成一条消息，这里只削指令。
"""

from __future__ import annotations

from deeptutor.agents.video_lesson.capability import clean_question_text

NL = "\n"
STEM = "8.已知椭圆 C：x^2/4+y^2/3=1，求离心率。"


def test_zh_handoff_keeps_only_the_stem() -> None:
    msg = f"请把这道题做成一段简短讲解视频/课件：先提示思路，再分步讲解，最后总结方法。{NL}{NL}题目：{STEM}"
    assert clean_question_text(msg) == STEM


def test_legacy_english_handoff_without_label() -> None:
    """旧文案没有「题目：」标记，只有一整行指令——照样要剥掉。"""
    msg = f"Turn this problem into a 2-4 minute video lesson. Explain why each step is taken:{NL}{STEM}"
    assert clean_question_text(msg) == STEM


def test_animator_and_visualize_handoffs() -> None:
    anim = f"请用动画把这道题讲清楚：把关键变化动起来，一步一步演示，最后给答案。{NL}{NL}题目：在△ABC中，∠A=60°，求BC。"
    assert clean_question_text(anim).startswith("在△ABC中")

    viz = f"请用图示/动画讲清楚这道题：先拆条件，再画图。{NL}读图要求：数据要逐行照抄。{NL}{NL}题目：如图，抛物线 y=x^2。"
    assert clean_question_text(viz).startswith("如图，抛物线")


def test_stem_own_label_is_not_cut_away() -> None:
    """真题干里自带「题目：」——前面没有生成意图词，一个字都不能少。

    切错题干会缺条件（2026-12-11 读题截断事故），比标题难看严重得多。
    """
    material = f"阅读下面的材料，回答后面的问题。{NL}材料一：……{NL}题目：下列选项中正确的一项是（ ）A.甲 B.乙"
    assert clean_question_text(material) == material


def test_plain_stem_is_untouched() -> None:
    plain = "1.已知两点A(2,-3),B(0,5),则线段AB的垂直平分线的方程为()"
    assert clean_question_text(plain) == plain
    assert clean_question_text("") == ""


def test_instruction_only_message_falls_back_to_raw() -> None:
    """整条都是指令（没题面）时不能返回空串——宁可原样带着。"""
    only = "请用动画把这道题讲清楚。"
    assert clean_question_text(only) == only


def test_review_handoff_drops_the_instruction_block() -> None:
    msg = (
        f"请复盘这道考试错题，按顺序回答：{NL}1）我可能错在哪；{NL}2）正确的思路与关键步骤；{NL}{NL}"
        f"题目：已知A(1,2)，求直线方程。{NL}我当时写的：x=1"
    )
    out = clean_question_text(msg)
    assert out.startswith("已知A(1,2)")
    assert "请复盘" not in out


def test_nested_handoff_is_peeled_layer_by_layer() -> None:
    """对话里再点「生成课件」会把指令叠两层——也要剥到只剩题面。"""
    one = f"请把这道题做成一段简短讲解视频/课件：先提示思路，再分步讲解，最后总结方法。{NL}{NL}题目："
    msg = f"{one}{one}{STEM}"
    assert clean_question_text(msg) == STEM

