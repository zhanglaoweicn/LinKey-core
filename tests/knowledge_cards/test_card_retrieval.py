"""Hybrid retrieval + multi-concept option matching regressions."""

from __future__ import annotations

from deeptutor.services.knowledge_cards.retrieval import (
    search_cards,
    search_cards_detailed,
    split_options,
)


def _card(cid: str, subject: str, title: str, definition: str = "", key_points=None) -> dict:
    return {
        "id": cid,
        "subject": subject,
        "title": title,
        "definition": definition,
        "chapter": "",
        "key_points": key_points or [],
        "visual_needs": [],
    }


def test_split_options_keeps_formulas_and_sequential_letters() -> None:
    stem, options = split_options(
        "下列物质的水溶液显中性的是 A. FeSO4 B. KCl C. Na2CO3 D. NaHCO3"
    )
    assert "水溶液显中性" in stem
    assert options == {"A": "FeSO4", "B": "KCl", "C": "Na2CO3", "D": "NaHCO3"}


def test_hybrid_retrieval_field_weighting_and_formula_tokens() -> None:
    cards = [
        _card("chem-salt", "chemistry", "盐类的水解：弱离子结合水的判断与守恒分析", "强酸强碱盐不水解，溶液呈中性。"),
        _card("chem-formula", "chemistry", "化学式与化合价：由化合价推化学式", "Na2CO3 NaHCO3 水溶液 中性"),
        _card("geo-pop", "geography", "中国人口变化与政策", "福建舰 航空母舰 中国 海军"),
    ]
    hits = search_cards(
        "下列物质的水溶液显中性的是 A. FeSO4 B. KCl C. Na2CO3 D. NaHCO3",
        cards=cards,
        top_k=3,
    )
    assert hits and hits[0][0]["id"] == "chem-salt"
    assert all(card["id"] != "geo-pop" for card, _ in hits)


def test_multi_concept_question_returns_option_matches() -> None:
    cards = [
        _card("chem-quartz", "chemistry", "硅、二氧化硅的性质与材料用途", "石英的分子式为SiO2"),
        _card("chem-electronic", "chemistry", "离子键、共价键与电子式", "HClO的电子式"),
        _card("chem-vsepr", "chemistry", "分子的空间结构：价层电子对互斥与杂化轨道判断", "SO2的VSEPR模型"),
        _card("chem-orbital", "chemistry", "基态原子与离子的电子排布", "Co2+的价电子轨道表示式 3d 4s"),
    ]
    detail = search_cards_detailed(
        "下列化学用语或图示表达正确的是 A. 石英的分子式为SiO2 B. HClO的电子式为H:Cl:O: "
        "C. SO2的VSEPR模型 D. 基态Co2+的价电子轨道表示式为3d5 4s2",
        cards=cards,
        top_k=2,
    )
    assert detail["matches"]
    assert set(detail["option_matches"]) == {"A", "B", "C", "D"}
    assert detail["option_matches"]["A"][0][0]["id"] == "chem-quartz"
    assert detail["option_matches"]["B"][0][0]["id"] == "chem-electronic"
    assert detail["option_matches"]["C"][0][0]["id"] == "chem-vsepr"
    assert detail["option_matches"]["D"][0][0]["id"] == "chem-orbital"
    assert detail["related"]
