"""Unified teaching policy: subject/question type/edition → animation & image policy."""

from __future__ import annotations

from deeptutor.services.teaching_policy import (
    build_teaching_policy,
    detect_edition,
    enforce_image_policy,
    normalize_edition,
    policy_prompt_block,
)


def _spec(blocks: list[dict]) -> dict:
    return {"scenes": [{"blocks": blocks}]}


def test_edition_detection_and_normalization() -> None:
    assert normalize_edition("苏教版") == "sujiao"
    assert normalize_edition("PEP") == "renjiao"
    assert normalize_edition("unknown edition") == ""
    assert detect_edition("这是一道苏教版七年级数学题") == "sujiao"
    assert detect_edition("人教版的完全平方公式") == "renjiao"
    assert detect_edition("没有版本信息") == ""


def test_policy_uses_question_edition_over_hint_and_card() -> None:
    card = {"subject": "math", "source": "依据人教版七年级上册目录"}
    policy = build_teaching_policy(
        "苏教版七年级上册：相反数和数轴",
        edition_hint="beishida",
        card=card,
    )
    assert policy.subject == "math"
    assert policy.textbook_edition == "sujiao"
    assert policy.edition_source == "question"


def test_policy_detects_edition_from_profile_hint_or_card() -> None:
    card = {"subject": "physics", "source": "依据人教版物理八年级目录"}
    from_profile = build_teaching_policy(
        "画出斜面上物块的受力分析图",
        edition_hint="renjiao",
        card=card,
    )
    assert from_profile.textbook_edition == "renjiao"
    from_card = build_teaching_policy("画出斜面上物块的受力分析图", card=card)
    assert from_card.textbook_edition == "renjiao"
    assert from_card.edition_source == "knowledge_card"


def test_strategy_and_image_policy_by_subject_and_question_type() -> None:
    force = build_teaching_policy("质量为2kg的木块静止在斜面上，画出受力分析图")
    assert force.subject == "physics"
    assert force.strategy_key == "force_analysis"
    assert force.image_mode == "disabled"
    assert force.image_allowed is False

    geometry = build_teaching_policy("求直角三角形斜边上的高，画出图形")
    assert geometry.subject == "math"
    assert geometry.strategy_key == "geometry_construction"
    assert geometry.image_mode == "disabled"

    word_problem = build_teaching_policy("小明买了3支笔，每支4元，一共多少元？这是应用题")
    assert word_problem.subject == "math"
    assert word_problem.image_mode == "allowed"
    assert word_problem.image_kinds == ("illustration",)
    assert word_problem.image_max == 1

    cell = build_teaching_policy("植物细胞的结构示意图，标出细胞核、液泡和叶绿体")
    assert cell.subject == "biology"
    assert cell.strategy_key == "structure_anatomy"
    assert cell.image_mode == "allowed"
    assert cell.image_kinds == ("labeled", "illustration")
    assert cell.image_max == 2

    pedigree = build_teaching_policy("根据遗传系谱图判断该遗传病的遗传方式")
    assert pedigree.subject == "biology"
    assert pedigree.image_mode == "disabled"

    chem_eq = build_teaching_policy("配平化学方程式 Fe + O2 -> Fe3O4")
    assert chem_eq.subject == "chemistry"
    assert chem_eq.strategy_key == "equation_balance"
    assert chem_eq.image_mode == "disabled"

    chem_exp = build_teaching_policy("写出实验室制取氧气的实验装置和操作步骤")
    assert chem_exp.subject == "chemistry"
    assert chem_exp.image_mode == "allowed"
    assert "labeled" in chem_exp.image_kinds
    assert chem_exp.image_max == 1

    geo_map = build_teaching_policy("读等高线地形图，判断该区域的气候类型")
    assert geo_map.subject == "geography"
    assert geo_map.question_type == "map"
    assert geo_map.strategy_key == "map_region"
    assert geo_map.image_mode == "disabled"

    english_grammar = build_teaching_policy("分析这个英语句子的从句结构 grammar")
    assert english_grammar.subject == "english"
    assert english_grammar.image_mode == "disabled"


def test_prompt_block_contains_subject_type_strategy_image_and_edition() -> None:
    policy = build_teaching_policy(
        "植物细胞的结构示意图，标出细胞核和液泡",
        edition_hint="renjiao",
    )
    block = policy_prompt_block(policy, mode="video")
    for token in ("学科：生物", "题型：", "动画生成逻辑", "图片模型策略：允许", "人教版", "教材口径"):
        assert token in block
    visual_block = policy_prompt_block(policy, mode="visual")
    assert "推荐画图组件" in visual_block
    assert "图片模型策略" not in visual_block


def test_enforce_image_policy_disabled_strips_image_requests_but_keeps_vectors() -> None:
    policy = build_teaching_policy("求直角三角形的斜边，画出几何图形")
    assert policy.image_mode == "disabled"
    spec = _spec([
        {"type": "illustration", "prompt": "画一个三角形"},
        {
            "type": "labeled",
            "body": {"x": 70, "y": 60, "w": 620, "h": 360},
            "parts": [{"label": "细胞核", "at": [200, 150], "where": "leftTop"}],
            "base": {"prompt": "画细胞底图"},
        },
        {
            "type": "labeled",
            "body": {"x": 70, "y": 60, "w": 620, "h": 360},
            "parts": [{"label": "A", "at": [100, 100]}],
            "base": {"ref": "question_figure"},
        },
    ])
    diagnostics = enforce_image_policy(spec, policy)
    blocks = spec["scenes"][0]["blocks"]
    assert [b["type"] for b in blocks] == ["labeled", "labeled"]
    assert "base" not in blocks[0]
    # The student's own figure reference is not image generation: untouched.
    assert blocks[1]["base"] == {"ref": "question_figure"}
    assert len(diagnostics) == 2
    assert all(d["code"] == "image-policy-blocked" for d in diagnostics)


def test_enforce_image_policy_caps_allowed_images() -> None:
    policy = build_teaching_policy("植物细胞的结构示意图，标出细胞核和液泡", edition_hint="renjiao")
    assert policy.image_allowed and policy.image_max == 2
    spec = _spec([
        {"type": "illustration", "prompt": "cell 1"},
        {"type": "labeled", "parts": [], "base": {"prompt": "cell 2"}},
        {"type": "illustration", "prompt": "cell 3"},
    ])
    diagnostics = enforce_image_policy(spec, policy)
    blocks = spec["scenes"][0]["blocks"]
    assert [b["type"] for b in blocks] == ["illustration", "labeled"]
    assert "base" in blocks[1]
    assert len(diagnostics) == 1


def test_prompt_block_adapts_visual_language_to_grade_band() -> None:
    primary = build_teaching_policy("小明有3支笔，每支4元，求总价", grade_band="primary_low")
    primary_visual = policy_prompt_block(primary, mode="visual")
    assert "学段画面适配" in primary_visual
    assert "小学低年级" in primary_visual
    assert "实物图" in primary_visual
    senior = build_teaching_policy("正方体 ABCD-A1B1C1D1 中求外接球表面积", grade_band="senior_high")
    senior_video = policy_prompt_block(senior, mode="video")
    assert "高中" in senior_video
    assert "空间几何" in senior_video
    assert "学段画面适配" in senior_video


def test_primary_column_arithmetic_policy_for_56_plus_78() -> None:
    primary = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "primary_low"}
    )
    assert primary.subject == "math"
    assert primary.question_type == "calculation"
    assert primary.visual_primary == "column-arithmetic"
    assert primary.strategy_key == "primary_column_low"
    assert "竖式" in primary.strategy_guidance and "进位" in primary.strategy_guidance
    assert "不用方程和字母" in primary.strategy_guidance or "不用字母" in primary.strategy_guidance
    visual = policy_prompt_block(primary, mode="visual")
    assert "小学低年级" in visual and "column-arithmetic" in visual

    high_primary = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "primary_high"}
    )
    assert high_primary.visual_primary == "column-arithmetic"
    assert high_primary.strategy_key == "primary_column_high"
    assert "估算" in high_primary.strategy_guidance

    junior = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "junior"}
    )
    assert junior.visual_primary != "column-arithmetic"
    assert "竖式" not in junior.strategy_guidance
    assert junior.strategy_key == "stepwise_symbolic"

    senior = build_teaching_policy(
        "计算：56+78", overrides={"subject": "math", "grade_band": "senior_high"}
    )
    assert senior.visual_primary != "column-arithmetic"
    assert senior.strategy_key == "stepwise_symbolic"


def test_band_register_guidance_and_subject_override() -> None:
    from deeptutor.services.teaching_policy import (
        band_register_guidance,
        resolve_subject,
    )

    assert "学段语域" in band_register_guidance("primary_low")
    assert band_register_guidance("") == ""
    assert band_register_guidance("primary_low", language="en").startswith("[Grade-band register]")
    assert resolve_subject("计算：56+78", subject_hint="physics") == "physics"
    assert resolve_subject("计算：56+78") == "math"
    # Explicit override subject/grade_band reach build_teaching_policy without hints.
    policy = build_teaching_policy(
        "这是一道题", overrides={"subject": "chemistry", "grade_band": "junior"}
    )
    assert policy.subject == "chemistry"
    assert policy.grade_band == "junior"
