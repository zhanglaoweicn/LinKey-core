"""Subject inference for the courseware library.

Regression: a magnetic-flux question was filed under math because the
classifier counted distinct hits and had no ``磁通量``/``线圈`` terms, so the
single generic ``面积`` plus ``√`` beat one ``磁场`` hit.
"""

from __future__ import annotations

from deeptutor.agents.video_lesson.meta import infer_subject


def test_magnetic_flux_question_is_physics():
    text = (
        "磁通量怎么算：转一转，看有效面积\n"
        "面积大小为 S 的矩形线圈 abcd 放在磁感应强度为 B 的匀强磁场中，"
        "线圈可以绕 O1O2 转动。图示位置线圈平面与磁场垂直。"
        "当线圈转过 30° 时，Φ=(√3/2)BS。"
    )
    assert infer_subject(text) == "physics"


def test_circuit_and_lens_are_physics():
    assert infer_subject("串联电路：先加电阻，再算电流") == "physics"
    assert infer_subject("凸透镜成像：焦距 10cm、物距 30cm") == "physics"


def test_math_titles_stay_math():
    assert infer_subject("长方形的周长与面积") == "math"
    assert infer_subject("解方程 4x − 7 = 9") == "math"
    assert infer_subject("三角形全等的判定：边角对应与判定方法选择") == "math"


def test_other_subjects_unchanged():
    assert infer_subject("植物细胞的结构与功能") == "biology"
    assert infer_subject("水半球陆半球：地球陆地总面积是多少") == "geography"


def test_nervous_system_question_is_biology_not_chemistry():
    # Regression: Na⁺/K⁺ ions used to let the generic chemistry rule ("离子")
    # outvote biology even though the matched card was a biology card.
    text = (
        "图甲表示受到刺激时神经纤维上的电位变化，图乙表示突触。"
        "处于静息电位时K⁺外流，动作电位由Na⁺内流形成。"
    )
    assert infer_subject(text) == "biology"


def test_plant_cell_experiment_is_biology_not_chemistry():
    # Regression: "溶液/溶质/分子" in the options used to outvote the single
    # generic term "细胞" and file the plant-cell lesson under chemistry.
    text = (
        "探究植物细胞的吸水和失水实验不能证实的是 "
        "A. 原生质层具有选择透过性 B. 细胞处于生活状态或已死亡 "
        "C. 细胞液和周围溶液的浓度关系 D. 溶质分子进出细胞的方式"
    )
    assert infer_subject(text) == "biology"
