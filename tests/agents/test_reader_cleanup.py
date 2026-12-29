"""读题清洗/修复回归（2026-12-05 真实卷缺陷）。

覆盖：
- 印刷【答案】/【解析】不得进入题干；
- 卷头标题不得被当成题目；
- 题干内联选项可补拆；
- 学科/学段确定性推断；
- 末题整页框回填。
"""

from __future__ import annotations

from deeptutor.agents.homework_reader.reader_cleanup import (
    infer_band,
    infer_subject,
    looks_like_paper_header,
    looks_like_paper_instruction,
    looks_like_paper_title,
    repair_merged_options,
    repair_problem_bboxes,
    split_inline_options,
    strip_printed_answer,
)


def test_strip_printed_answer_cuts_inline_answer_and_explanation() -> None:
    text = "4.制备乙酸乙酯的说法正确的是 【答案】D\n【解析】A 错，故选 D。"
    assert strip_printed_answer(text) == "4.制备乙酸乙酯的说法正确的是"
    assert strip_printed_answer("【解析】由已知得三条直线必过同一点") == ""
    assert strip_printed_answer("2.元素X的电负性如下表 答案：A") == "2.元素X的电负性如下表"


def test_paper_title_is_not_a_question() -> None:
    assert looks_like_paper_title("2021年新教材高二上学期期中复习 数学试卷")
    assert looks_like_paper_title("第四章 数列 章末测试（提升）")
    assert not looks_like_paper_title("1.下列各数中，最小的数是（　　）")
    assert not looks_like_paper_title("4.已知三条直线不能构成三角形，则a的值")


def test_inline_options_are_recovered() -> None:
    text = "6.下列离子方程式书写正确的是 A.钠投入水中 B.铝投入盐酸 C.氢氧化钡与硫酸 D.碳酸钙与盐酸"
    stem, options = split_inline_options(text)
    assert stem.startswith("6.下列离子方程式书写正确的是")
    assert set(options) == {"A", "B", "C", "D"}


def test_subject_and_band_inference() -> None:
    assert infer_subject("", "铁块浸没水中排开 200 立方厘米水，求浮力") == "physics"
    assert infer_subject("", "下列化学用语或图示表达不正确的是 电负性 乙酸乙酯") == "chemistry"
    assert infer_subject("", "蓝细菌和酵母菌都具有的细胞器") == "biology"
    assert infer_band("2021年新教材高二上学期期中复习 数学试卷", "") == "senior_high"
    assert infer_band("2023-2024 六年级数学期末模拟卷", "") == "primary_high"
    assert infer_band("", "电负性 顺反异构 极性分子") == "senior_high"


def test_last_full_page_box_is_clamped() -> None:
    problems = [
        {"id": "q1", "bbox": [0.09, 0.20, 0.80, 0.10]},
        {"id": "q2", "bbox": [0.09, 0.32, 0.80, 0.10]},
        {"id": "q3", "bbox": [0.09, 0.44, 0.80, 0.10]},
        {"id": "q4", "bbox": [0.09, 0.05, 0.80, 0.90]},
    ]
    repair_problem_bboxes(problems)
    x, y, w, h = problems[-1]["bbox"]
    assert y > 0.5 and h < 0.3 and y + h <= 1.0


def test_fullwidth_parenthesized_options_are_split() -> None:
    text = "2.如果分式值为0,那么x的值是 （A）x=-1 （B）x=1 （C）x=-1/2 （D）x=1/2"
    stem, options = split_inline_options(text)
    assert stem == "2.如果分式值为0,那么x的值是"
    assert options == {"A": "x=-1", "B": "x=1", "C": "x=-1/2", "D": "x=1/2"}


def test_paper_header_is_not_a_question() -> None:
    header = (
        "2025-2026学年度第一学期期末考试（三） 八年级数学 "
        "本试卷共8页,满分100分,考试时长120分钟。考生务必将答案填涂在答题卡上"
    )
    assert looks_like_paper_header(header)
    assert not looks_like_paper_header("1.学校为弘扬体育精神,下列运动图标中是轴对称图形的是")


def test_two_problem_page_clamps_downward_full_page_box() -> None:
    problems = [
        {"bbox": [0.01, 0.03, 0.81, 0.63]},
        {"bbox": [0.01, 0.25, 0.94, 0.71]},
    ]
    repair_problem_bboxes(problems)
    _, y, _, h = problems[1]["bbox"]
    assert y > 0.6 and h < 0.35 and y + h <= 1.0


def test_math_subject_recognizes_geometry_notation() -> None:
    assert infer_subject("", "分式 二次根式 轴对称 无理数 角平分线 线段 取值范围") == "math"


# ── 2026-12-11「拆出来的题不完整」回归 ──────────────────────────────────────
# 真机：高二数学卷第 8 题（椭圆光学性质）题干断在「左右焦点分别为」，
# 后半段条件（F₁F₂ / 过 F₁ 的直线交椭圆于 A、B / 切线 l / 对称点 M / |AB| / 比值）
# 被当成"选项 F"丢弃，孩子拿到的是一道无解的题。
_Q8_STEM = (
    "8.椭圆具有以下光学性质:从椭圆的一个焦点发出的光线,经过椭圆反射 后,"
    "反射光线经过另一个焦点(如图)已知椭圆 C:(x^2)/(a^2)+(y^2)/(b^2)=1(a>b>0) "
    "的左、 右焦点分别为F、 F,且过 F_2 的直线与椭圆C交于A,B两点,过点A作 "
    "椭圆C的切线L ,点B关于I的对称点为M,若 AB|=(8a)/5 , (BF_1I)/(MF_1I)=2/3  ()"
)


def test_point_enumeration_is_not_cut_as_options() -> None:
    """「F、F₂」「点A、B」是顿号列举，不是选项——题干一个字都不许少。"""
    stem, options = split_inline_options(_Q8_STEM)
    assert options == {}, options
    assert stem == _Q8_STEM
    assert "交于A,B两点" in stem and "对称点为M" in stem

    stem2, options2 = split_inline_options("已知点A、B在圆O上，点C、D在圆外，则ABCD的形状是（ ）")
    assert options2 == {} and "点C、D在圆外" in stem2


def test_dot_options_still_split() -> None:
    """点形式选项（A. B. C. D.）不受影响。"""
    stem, options = split_inline_options("1.下列结论正确的是（ ）A.1 B.2 C.3 D.4")
    assert options == {"A": "1", "B": "2", "C": "3", "D": "4"}
    assert stem.startswith("1.下列结论正确的是")


def test_cjk_comma_options_need_a_group() -> None:
    """顿号形式要成组才认：A、1 B、2 C、3 D、4 拆得开，单个「A、B」拆不开。"""
    stem, options = split_inline_options("2.下列正确的是（）A、1 B、2 C、3 D、4")
    assert options == {"A": "1", "B": "2", "C": "3", "D": "4"}, options
    assert "A、1" not in stem

    stem2, options2 = split_inline_options("3.若 A、B 是直线上的两点，则 AB 的长度是（ ）")
    assert options2 == {} and "A、B 是直线上的两点" in stem2


def test_label_only_option_body_is_dropped() -> None:
    """选项正文只有标号（"C." "D."）时视为没读出来，不能显示成「C. C」。"""
    from deeptutor.agents.homework_reader.homework_reader_agent import _coerce_options

    assert _coerce_options(["C.", "D.", "A.3", "B.2"]) == {"A": "3", "B": "2"}
    assert _coerce_options({"A": "3", "C": "C.", "D": "D."}) == {"A": "3"}


def test_truncated_stem_is_detected() -> None:
    from deeptutor.agents.homework_reader.reader_cleanup import looks_truncated_stem

    assert not looks_truncated_stem(_Q8_STEM)
    assert looks_truncated_stem(_Q8_STEM.split("F、 F")[0])  # 断在「分别为」
    assert not looks_truncated_stem("2.求x的值。")
    assert looks_truncated_stem("3.若函数f(x)=x^2+1（x>0，则它的最小值是")


def test_subject_and_band_infer_on_misclassified_pages() -> None:
    """生物页不再被“二氧化碳/作出反应”抢成化学；物理页不再被“圆/直线”抢成数学。"""
    bio = (
        "在一定的空间范围内,生物与环境所形成的统一的整体叫做生态系统 "
        "由分生组织形成的营养组织和输导组织 菜豆种子的结构 桃花的基本结构 "
        "草履虫对外界刺激作出反应 二氧化碳浓度"
    )
    assert infer_subject("", bio) == "biology"
    assert infer_band("", bio) == "junior"

    physics = (
        "细绳的一端固定，另一端系一小球，让小球在竖直面内做圆周运动 "
        "小球运动到P点时的加速度方向 弯道半径 角速度 向心加速度 摩擦因数"
    )
    assert infer_subject("", physics) == "physics"
    assert infer_band("", physics) == "senior_high"

    senior_bio = "甲状腺激素 褪黑素 下丘脑 内环境 稳态 神经调节 免疫调节 细胞"
    assert infer_subject("", senior_bio) == "biology"
    assert infer_band("", senior_bio) == "senior_high"


def test_clean_paper_problems_drops_chrome_and_strips_footer() -> None:
    from deeptutor.api.routers.homework import _clean_paper_problems

    problems = [
        {"id": "q1", "question_text": "1.通过实验测定了空气的组成的科学家是", "options": {}},
        {"id": "q2", "question_text": "班级: 姓名: 学号: 第一部分", "options": {}},
        {"id": "q3", "question_text": "可能用到的相对原子质量: H1 C12 N14 O16", "options": {}},
        {"id": "q4", "question_text": "一、单项选择题:本题共8小题,每小题5分", "options": {}},
        {"id": "q5", "question_text": "6.关于哺乳动物下丘脑的叙述,错误的是()", "options": {"A": "x"}},
        {
            "id": "q6",
            "question_text": "6.关于哺乳动物下丘脑的叙述,错误的是()\n二一教育在线组卷平台(zujuan.21cnjy.com)自动生成",
            "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
        },
    ]
    out = _clean_paper_problems(problems)
    assert [p["id"] for p in out] == ["q1", "q5", "q6"]
    assert "二一教育" not in out[-1]["question_text"]
    assert out[-1]["question_text"].startswith("6.关于哺乳动物")


def test_merged_ocr_options_are_split_and_redundant_label_stripped() -> None:
    assert repair_merged_options({"B": "-2", "D": "8 C -1"}) == {
        "B": "-2", "C": "-1", "D": "8"
    }
    assert repair_merged_options(
        {"A": "A第一象限", "B": "第二象限", "C": "第三象限 D第四象限"}
    ) == {
        "A": "第一象限", "B": "第二象限", "C": "第三象限", "D": "第四象限",
    }
    assert repair_merged_options({"D": "900 C 540"}) == {"C": "540", "D": "900"}
    # Normal formulas / existing labels are left alone.
    untouched = {"A": "x+1", "B": "2"}
    assert repair_merged_options(untouched) == untouched


def test_clean_paper_problems_drops_duplicate_tail_fragment() -> None:
    from deeptutor.api.routers.homework import _clean_paper_problems

    problems = [
        {
            "id": "q6",
            "question_text": "6.安排6名志愿者去3个景点，则不同的安排方法数是()",
            "options": {"A": "240", "B": "420", "C": "540", "D": "900"},
        },
        {
            "id": "frag",
            "question_text": "数是()",
            "options": {"A": "240", "B": "420"},
        },
        {
            "id": "q7",
            "question_text": "7.圆锥的侧面积为()",
            "options": {"A": "8π", "B": "12π"},
        },
    ]
    out = _clean_paper_problems(problems)
    assert [p["id"] for p in out] == ["q6", "q7"]


def test_paper_instruction_is_not_accepted_as_title() -> None:
    instruction = (
        "2.答选择题时,选出每小题答案后,用铅笔把答题卡对应题目的答案标号涂黑。"
        "如需改动,用橡皮擦干净后,再选涂其他答案标号。"
    )
    assert looks_like_paper_instruction(instruction)
    assert not looks_like_paper_title(instruction)
    assert looks_like_paper_title("辽宁省名校联盟 2025 年高三 5 月份联合考试 数学")
    from deeptutor.agents.homework_reader.baidu_ocr import extract_paper_title

    assert extract_paper_title({"paper_title": instruction}) == ""
