"""题型路由：具体学科/图形优先，未命中保留 auto 让模型按题意选择。"""

from __future__ import annotations

from deeptutor.agents.visualize.auto_route import (
    analyze_question_route,
    auto_route_visualizer,
    route_hint_text,
)
from deeptutor.services.question_text import extract_question_text

QUESTION = "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。"


def test_algebra_routes_to_formula_derivation() -> None:
    assert auto_route_visualizer(QUESTION) == ("formula", "公式推导")


def test_error_tag_context_does_not_hijack_the_route() -> None:
    raw = (
        "Explain this problem step by step:\n"
        f"{QUESTION}\n"
        "我当时的作答：-2\n"
        "我自己觉得的错因：概念记混了"
    )
    question = extract_question_text(raw)
    assert auto_route_visualizer(question) == ("formula", "公式推导")


def test_specific_subject_rules_still_win_over_formula() -> None:
    # “计算”在代数规则里，但电路关键词更具体，应该先命中 circuit。
    assert auto_route_visualizer("计算图中电路的电流，已知电源 6V、电阻 3Ω")[0] == "circuit"
    # 几何题同样不应该被“计算”抢走：改走自建 geometry（不再依赖 GeoGebra CDN）。
    assert auto_route_visualizer("计算这个三角形的面积")[0] == "geometry"


def test_force_mechanics_routes_to_force() -> None:
    assert auto_route_visualizer("质量为2kg的木块静止在倾角30°的斜面上，画出受力分析图")[0] == "force"
    assert auto_route_visualizer("物体在水平面上受重力、支持力和摩擦力，求合力")[0] == "force"


def test_function_graph_routes_to_plot() -> None:
    assert auto_route_visualizer("画出二次函数 y=x^2-2x-3 的图像")[0] == "plot"
    assert auto_route_visualizer("一辆小车运动的速度与时间图像如图所示")[0] == "plot"


def test_word_problem_and_set_routes() -> None:
    assert auto_route_visualizer("小明和小刚的和倍问题，请用线段图表示")[0] == "bar"
    assert auto_route_visualizer("已知集合 A={1,2}, B={2,3}，求交集 A∩B")[0] == "venn"


def test_logic_questions_route_to_table_or_venn_by_reasoning_object() -> None:
    assert auto_route_visualizer("根据 p→q 的真值表，判断下列推理是否正确")[0] == "table"
    assert auto_route_visualizer("甲乙丙三人各来自北京、上海、广州，完成逻辑推理题")[0] == "table"
    # 集合包含关系仍走韦恩图，不被逻辑规则抢走。
    assert auto_route_visualizer("逻辑推理：已知集合 A 是 B 的子集，求补集")[0] == "venn"


def test_unmatched_question_stays_auto_instead_of_svg_or_mermaid() -> None:
    """没有强信号时不钉死组件：由 auto 模型看完整组件目录后选择。"""
    assert auto_route_visualizer("下列说法正确的是哪一个概念？") is None
    assert auto_route_visualizer("下列关于电磁波和能量量子化的说法正确的是") is None


def test_three_view_problem_does_not_route_to_scene3d() -> None:
    """三视图题不能手写 3D：俯视图和原题对不上会直接误导。"""
    question = "由若干个小正方体组成的几何体，左视图和俯视图如图所示，求最多有多少个小正方体"
    assert auto_route_visualizer(question)[0] == "views3d"


def test_regular_solid_still_routes_to_scene3d() -> None:
    """没有三视图约束的普通立体几何仍然走 3D。"""
    question = "正方体 ABCD-A1B1C1D1 中，求体对角线 AC1 的长"
    assert auto_route_visualizer(question)[0] == "scene3d"


def test_magnetism_is_not_misrouted_to_circuit() -> None:
    question = "通电螺线管周围的磁感线方向如何判断？"
    routed = auto_route_visualizer(question)
    assert routed is None or routed[0] != "circuit"


def test_question_types_are_classified_for_route_hints() -> None:
    assert analyze_question_route("下列函数图像正确的是\nA. ...\nB. ...").question_type == "choice"
    assert analyze_question_route("根据 p→q 的真值表判断推理").question_type == "logic"
    assert analyze_question_route("某实验装置如图所示，写出实验步骤").question_type == "experiment"
    assert analyze_question_route("求证：等腰三角形两底角相等").question_type == "proof"
    assert analyze_question_route("已知函数图像经过原点，求解析式").question_type == "graph"
    assert analyze_question_route("一辆小车运动的速度与时间图像如图所示").question_type == "graph"
    assert analyze_question_route("某地区等高线地形图显示…").question_type == "map"


def test_question_type_after_content_route_keeps_both_signals() -> None:
    choice_graph = analyze_question_route("下列函数图像正确的是\nA. y=x\nB. y=x^2")
    assert choice_graph.question_type == "choice"
    assert choice_graph.visualizer == "plot"
    assert "plot" in choice_graph.candidates

    logic_choice = analyze_question_route("下列推理正确的是（ ）\nA. 甲去北京\nB. 乙去上海")
    assert logic_choice.question_type == "logic"
    assert logic_choice.visualizer == "table"


def test_choice_without_visual_object_stays_auto_with_candidates() -> None:
    route = analyze_question_route("下列说法正确的是哪一个概念？\nA. 甲\nB. 乙")
    assert route.question_type == "choice"
    assert route.visualizer is None
    assert "table" in route.candidates and "formula" in route.candidates
    hint = route_hint_text(route)
    assert "选择题" in hint and "建议候选组件" in hint and "table" in hint


def test_false_friends_do_not_steal_math_or_physics_visuals() -> None:
    # “平衡”不是力学专属词：化学平衡/生态平衡不能被路由到 force。
    assert auto_route_visualizer("化学平衡移动原理是什么？") != ("force", "受力分析图")
    assert auto_route_visualizer("生态系统的能量流动有什么特点？") != ("force", "受力分析图")
    # “圆锥曲线”是解析几何，不是立体 scene3d。
    assert auto_route_visualizer("求圆锥曲线的离心率") != ("scene3d", "立体几何 3D")
    # 代数证明没有几何对象：不应被裸“证明”送进 geometry。
    assert auto_route_visualizer("证明：a^2-b^2=(a-b)(a+b)") != ("geometry", "平面几何图")


def test_periodic_table_and_experiment_steps_route_to_matching_figures() -> None:
    assert auto_route_visualizer("元素周期表中铬元素的数据见右图，第一电离能比较")[0] == "table"
    assert auto_route_visualizer("写出该实验的操作步骤并画出实验装置图")[0] in {
        "labeled", "mermaid",
    }


def test_every_core_component_has_a_distinct_question_type_example() -> None:
    samples = {
        "views3d": ("几何体的俯视图和左视图如图所示", "三视图（单位正方体）"),
        "scene3d": ("正方体ABCD-A1B1C1D1中求异面直线所成角", "立体几何 3D"),
        "force": ("物体在斜面上静止，画出受力分析图", "受力分析图"),
        "circuit": ("画出由电源、电阻和电流表组成的电路图", "电路图"),
        "optics": ("凸透镜焦距10cm，物距30cm，画出光路图", "光路/透镜图"),
        "particle": ("画出水分子的微观粒子示意图", "微观粒子图"),
        "pedigree": ("根据遗传系谱图判断遗传方式", "遗传系谱图"),
        "labeled": ("标出植物细胞的结构示意图各部位", "结构标注图"),
        "chem-eq": ("配平化学方程式 Fe + O2 -> Fe3O4", "化学方程式"),
        "venn": ("已知集合A和B，求交集", "韦恩图"),
        "table": ("根据真值表判断命题", "表格/逻辑矩阵"),
        "number-line": ("在数轴上表示不等式解集", "数轴"),
        "tree": ("用树状图求两次摸球的概率", "树状图"),
        "chartjs": ("根据频数分布直方图求平均数", "统计图表"),
        "bar": ("和倍问题，用线段图表示", "线段图"),
        "plot": ("画出二次函数 y=x^2 的图像", "函数图像"),
        "geometry": ("求直角三角形的斜边长", "平面几何图"),
        "geogebra": ("动点P在圆上运动，求轨迹方程", "动态几何画板"),
        "mermaid": ("画出该算法的流程图", "流程图"),
        "mindmap": ("梳理本章知识框架思维导图", "思维导图"),
        "formula": ("化简 2x+3x-5", "公式推导"),
    }
    for expected, (question, label) in samples.items():
        assert auto_route_visualizer(question) == (expected, label), expected


def test_conics_and_optics_do_not_cross_route() -> None:
    # 数学圆锥曲线的“焦距/渐近线”不能被物理 optics 抢走；抛物线仍走 plot。
    assert auto_route_visualizer("已知椭圆 x^2/4+y^2/3=1，求焦距")[0] == "geogebra"
    assert auto_route_visualizer("已知双曲线的渐近线为 y=±2x，求离心率")[0] == "geogebra"
    assert auto_route_visualizer("凸透镜焦距10cm，物距30cm，求像距")[0] == "optics"
    assert auto_route_visualizer("画出抛物线 y=x^2-2x 的图像")[0] == "plot"
    assert auto_route_visualizer("球的半径为3，求球的体积")[0] == "scene3d"


def test_analytic_algebra_is_not_hijacked_by_dynamic_geometry() -> None:
    assert auto_route_visualizer("求函数 f(x)=x^2+2x 的导数")[0] == "formula"
    assert auto_route_visualizer("求曲线 y=x^2 在点(1,1)处的切线方程")[0] == "formula"
    assert auto_route_visualizer("求过点(1,2)且斜率为3的直线方程")[0] == "formula"
    assert auto_route_visualizer("动点P在圆上运动，求轨迹方程")[0] == "geogebra"
    # “摸球的概率”不能被“球的”误判为立体几何。
    assert auto_route_visualizer("用树状图求两次摸球的概率")[0] == "tree"


def test_chemistry_ionic_equation_beats_particle_word() -> None:
    assert auto_route_visualizer("下列离子方程式书写正确的是")[0] == "chem-eq"
    assert auto_route_visualizer("配平化学方程式 Fe + O2 -> Fe3O4")[0] == "chem-eq"
    assert auto_route_visualizer("画出水分子的微观粒子示意图")[0] == "particle"
    assert auto_route_visualizer("元素周期表中铬元素的第一电离能比较")[0] == "table"
    assert auto_route_visualizer("写出NaCl的电离方程式")[0] == "chem-eq"


def test_biology_structure_and_pedigree_are_narrowly_routed() -> None:
    assert auto_route_visualizer("根据遗传系谱图判断遗传方式")[0] == "pedigree"
    dna = auto_route_visualizer("DNA复制过程中需要哪些酶？")
    assert dna is None or dna[0] != "pedigree"
    mendel = auto_route_visualizer("孟德尔豌豆杂交实验中，F2的性状分离比是多少？")
    assert mendel is None or mendel[0] != "pedigree"
    assert auto_route_visualizer("细胞分裂过程中染色体数目变化曲线")[0] == "plot"
    assert auto_route_visualizer("标出植物细胞的结构示意图各部位")[0] == "labeled"


def test_science_curves_and_climate_chart_options() -> None:
    assert auto_route_visualizer("光合作用速率随光照强度变化曲线")[0] == "plot"
    assert auto_route_visualizer("根据气温曲线和降水量柱状图判断气候类型")[0] == "chartjs"
    route = analyze_question_route("读等高线地形图，判断甲地地形部位")
    assert route.question_type == "map"
    assert route.visualizer == "geo-map"
    assert "geo-map" in route.candidates
    generic_map = analyze_question_route("读某地区地图，判断甲地位于乙地的方向")
    assert generic_map.question_type == "map"
    assert generic_map.visualizer is None
    assert "geo-map" in generic_map.candidates and "svg" in generic_map.candidates


def test_geography_map_and_magnetism_have_dedicated_visualizers() -> None:
    assert auto_route_visualizer("读等高线地形图，判断甲地地形部位")[0] == "geo-map"
    assert auto_route_visualizer("用三维地形块展示两山顶之间的鞍部")[0] == "geo-map"
    assert auto_route_visualizer("根据经纬网判断乙地大致经纬度")[0] == "geo-map"
    assert auto_route_visualizer("在中国地图上标出北京到上海的位置")[0] == "geo-map"
    assert auto_route_visualizer("通电螺线管周围的磁感线方向如何判断？")[0] == "magnetism"
    assert auto_route_visualizer("导体棒在磁场中切割磁感线，求感应电动势")[0] == "magnetism"
    assert auto_route_visualizer("根据楞次定律判断感应电流方向")[0] == "magnetism"
