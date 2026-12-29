"""Knowledge-point rules and subject inference (2026-11-25)."""

from deeptutor.services.mistakes.knowledge_points import (
    canonicalize,
    classify,
    infer_subject,
)


def test_math_function_subject_and_point() -> None:
    subject, points = classify(
        "other",
        "16. 已知函数 $f(x)=2x+\\frac{m}{x}$，且 $f(1)=3$，判断奇偶性。",
    )
    assert subject == "math"
    assert points == ["函数"]


def test_exponent_question_is_math_not_other() -> None:
    subject, points = classify("other", "6. 下列计算正确的是 a^2 · a^3 = a^6")
    assert subject == "math"
    assert "整式运算" in points


def test_triangle_angle_sum() -> None:
    subject, points = classify("other", "在△ABC中，∠A = 50°，∠B = 60°，则∠C的度数为？")
    assert subject == "math"
    assert points[:2] == ["三角形内角和", "三角形"]


def test_quadrilateral_geometry() -> None:
    subject, points = classify("other", "如图，在梯形 ABCD 中，AB ∥ CD，将△ADE 翻折。")
    assert subject == "math"
    assert points[0] == "四边形"


def test_physics_current_question() -> None:
    subject, points = classify("other", "两个电阻 R1=7Ω、R2=3Ω 串联接在 20V 电源上，求电流。")
    assert subject == "physics"
    assert points[0] == "欧姆定律"


def test_chemistry_oxygen_preparation() -> None:
    subject, points = classify("other", "实验室用高锰酸钾制取氧气，写出化学方程式，试管口为什么略向下倾斜？")
    assert subject == "chemistry"
    assert "气体制备" in points


def test_ambiguous_stays_other() -> None:
    subject, points = classify("other", "请谈谈你读完这段话的感受。")
    assert subject == "other"
    assert points == []


def test_explicit_subject_is_not_overridden() -> None:
    assert infer_subject("两个电阻串联，求电流", fallback="math") == "math"
    subject, _ = classify("geography", "水半球和陆半球")
    assert subject == "geography"


def test_square_equation_latex_form() -> None:
    subject, points = classify("other", "若 $x^{2}=9$，则 $x$ 的值为（ ）")
    assert subject == "math"
    assert "一元二次方程" in points


def test_power_expression_is_not_quadratic_equation() -> None:
    subject, points = classify("other", "不能与单项式 $2x^2y$ 合并的是 A. $xy^2$")
    assert subject == "math"
    assert "一元二次方程" not in points


def test_geometry_sqrt_is_not_real_number_operation() -> None:
    subject, points = classify(
        "other",
        "如图，在梯形 ABCD 中，PB=\\sqrt{6}，将三角形翻折。",
    )
    assert subject == "math"
    assert "实数运算" not in points
    assert "四边形" in points and "三角形" in points


def test_math_symbol_infers_subject_without_guessing_point() -> None:
    subject, points = classify("other", "17. 计算：$\\sqrt{27}+|1-\\sqrt{3}|+(\\pi-3)^{0}$")
    assert subject == "math"
    assert points == []


def test_existing_label_does_not_expand_to_broader_group() -> None:
    points = canonicalize(
        "math",
        "水半球海洋面积占90%，陆地面积占48%，设总面积为 m，求陆地总面积。",
        ["列代数式"],
    )
    assert points == ["列代数式"]


def test_canonicalize_falls_back_to_existing_labels() -> None:
    assert canonicalize("other", "请谈谈你的感受。", ["自定义标签"]) == ["自定义标签"]


def test_chemistry_exam_with_equipment_and_diagrams() -> None:
    for question in (
        "仪器下端必须插入液面以下的是 A. 长颈漏斗",
        "发生装置和收集装置都相同的是",
        "下列关于实验室制取 SO_2 的实验，其中叙述正确的是",
        "可用分液漏斗分离的混合物是",
    ):
        assert infer_subject(question) == "chemistry"
