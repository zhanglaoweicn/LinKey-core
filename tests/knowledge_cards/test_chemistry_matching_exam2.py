"""Second chemistry exam page regressions: hydrogen bond / alcohol / group / VSEPR."""

from __future__ import annotations

from deeptutor.services.knowledge_cards.match import match_question


def _card(cid: str, subject: str, title: str, definition: str = "") -> dict:
    return {"id": cid, "subject": subject, "title": title, "definition": definition, "chapter": "", "key_points": []}


def test_second_exam_topic_hints() -> None:
    cards = [
        _card("chem-hbond", "chemistry", "分子间作用、氢键与物理性质：先判作用力，再判性质", "氢键影响熔沸点、密度与溶解性"),
        _card("chem-n", "chemistry", "氮及其化合物：价态转化与检验推理", "NH3 PH3 熔沸点"),
        _card("chem-alcohol", "chemistry", "醇的结构物性与反应部位、条件控制：抓结构部位，判反应路径", "醇的消去与催化氧化生成醛"),
        _card("chem-ester", "chemistry", "乙醇和乙酸的酯化反应：用方程式与流程抓条件", "乙醇 乙酸 酯化"),
        _card("chem-group", "chemistry", "有机键的极性、断裂与基团相互影响", "苯酚 甲苯 基团相互影响"),
        _card("chem-ethylene", "chemistry", "乙烯的双键、氧化与加成", "乙烯 乙烷 加成"),
        _card("chem-vsepr", "chemistry", "分子的空间结构：价层电子对互斥与杂化轨道判断", "VSEPR SO2 空间结构"),
        _card("chem-orbital", "chemistry", "基态原子与离子的电子排布", "Co2+ 3d 4s 轨道表示式"),
        _card("chem-toxic", "chemistry", "生活中有毒物质的识别与风险防范：看标签、辨来源、控暴露", "福尔马林 食物 防腐 消毒"),
    ]
    assert match_question(
        "下列物质性质与氢键无关的是 A. NH3的熔、沸点比PH3的高 B. NH3加热难分解 C. 冰的密度比液态水小",
        cards=cards,
    )[0][0]["id"] == "chem-hbond"
    assert match_question(
        "下列醇类物质中既能发生消去反应，又能发生催化氧化反应生成醛的物质是 A. 乙醇 B. 苯甲醇",
        cards=cards,
    )[0][0]["id"] == "chem-alcohol"
    assert match_question(
        "下列事实不能用有机化合物分子中基团之间的相互作用解释的是 苯酚 甲苯 硝化 高锰酸钾",
        cards=cards,
    )[0][0]["id"] == "chem-group"
    assert match_question("SO2的VSEPR模型", cards=cards)[0][0]["id"] == "chem-vsepr"
    assert match_question("基态Co2+的价电子轨道表示式 3d 4s", cards=cards)[0][0]["id"] == "chem-orbital"
    assert match_question(
        "日常生活中的化学物质无处不在，下列说法错误的是 福尔马林具有杀菌、防腐性能，可用于食物的防腐和消毒",
        cards=cards,
    )[0][0]["id"] == "chem-toxic"
