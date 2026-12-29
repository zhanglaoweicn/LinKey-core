"""Chemistry matching regressions: subject lock + options + topic hints."""

from __future__ import annotations

from deeptutor.services.knowledge_cards.match import detect_subject, match_question


def _card(cid: str, subject: str, title: str, definition: str = "", chapter: str = "") -> dict:
    return {
        "id": cid,
        "subject": subject,
        "title": title,
        "definition": definition,
        "chapter": chapter,
        "key_points": [],
    }


def test_detects_chemistry_formula_and_keywords() -> None:
    assert detect_subject(
        "下列物质的水溶液显中性的是 A. FeSO4 B. KCl C. Na2CO3 D. NaHCO3"
    ) == "chemistry"
    assert detect_subject("CH3CH2C(CH3)3 的名称为") == "chemistry"
    assert detect_subject("2022 年福建舰舰体刷涂涂装，目的之一是防止金属腐蚀") == "chemistry"


def test_subject_lock_prevents_geography_false_positive() -> None:
    cards = [
        _card("chem-s037", "chemistry", "金属的腐蚀与防护：电化学保护的核心方法", "金属腐蚀与防护，涂装隔绝空气和水。"),
        _card("geo-44", "geography", "中国人口变化、年龄结构与政策：看趋势、读结构、析政策", "中国人民解放军海军福建舰与航空母舰。"),
    ]
    query = (
        "2022年6月17日，经中央军委批准，首艘自主设计建造的弹射型航空母舰命名为"
        "“中国人民解放军海军福建舰”。下列说法正确的是 "
        "A. 高强度耐腐蚀低磁钢 B. 碳化硅材料 C. 表面涂装防止金属腐蚀 D. 重油燃料"
    )
    hits = match_question(query, cards=cards, top_k=3)
    assert hits and hits[0][0]["id"] == "chem-s037"
    assert all(c["id"] != "geo-44" for c, _ in hits)


def test_chemistry_topic_hint_breaks_tie_correctly() -> None:
    cards = [
        _card("chemistry-013", "chemistry", "化学式与化合价：由化合价推化学式", "KCl Na2CO3 NaHCO3 水溶液 中性"),
        _card("chemistry-s033", "chemistry", "盐类的水解：弱离子结合水的判断与守恒分析", "强酸强碱盐不水解，溶液呈中性。"),
    ]
    hits = match_question(
        "下列物质的水溶液显中性的是 A. FeSO4 B. KCl C. Na2CO3 D. NaHCO3",
        cards=cards,
        top_k=3,
    )
    assert hits and hits[0][0]["id"] == "chemistry-s033"


def test_chemistry_hints_pick_expected_concepts() -> None:
    cards = [
        _card("chem-bond", "chemistry", "离子键、共价键与电子式：转移与共用的判写流程", "离子化合物与共价键"),
        _card("chem-bond-base", "chemistry", "化学键：用最外层电子与电子式判断键型", "化学键"),
        _card("chem-alkane", "chemistry", "烷烃碳架的列举、命名与物性比较", "烷烃命名与同分异构"),
        _card("chem-redox", "chemistry", "氧化还原反应：看价态升降、判电子转移", "氧化还原反应"),
        _card("chem-dry", "chemistry", "浓硫酸的吸水、脱水与强氧化性", "浓硫酸吸水，干燥气体"),
    ]
    assert match_question(
        "下列离子化合物含有共价键的是 A. Na2O2 B. CaCl2 C. K2S D. Al2O3",
        cards=cards,
    )[0][0]["id"] == "chem-bond"
    assert match_question(
        "CH3CH2C(CH3)3 的名称为 A. 己烷 B. 2,2-二甲基丁烷 C. 新己烷 D. 3,3-二甲基丁烷",
        cards=cards,
    )[0][0]["id"] == "chem-alkane"
    assert match_question(
        "能与硫酸铁溶液发生氧化还原反应的电解质是 A. 氯化钡 B. 铁 C. 氢氧化钠 D. 碘化氢",
        cards=cards,
    )[0][0]["id"] == "chem-redox"
    assert match_question(
        "欲除去氯化氢气体中混有的少量水蒸气，可使气体通过洗气瓶，洗气瓶中应盛有 A. 浓氨水 B. 浓硫酸",
        cards=cards,
    )[0][0]["id"] == "chem-dry"
