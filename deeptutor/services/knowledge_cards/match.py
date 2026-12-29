"""题目 → 知识点归类 —— 确定性字符匹配，离线毫秒级，零 token。

- bigram 重叠 + 标题/章节加权；宁缺毋滥，第一名须过阈值和优势校验。
- 学科锁定：有明确学科信号时只在同科卡片中匹配，防止短题干跨科误配。
- 化学主题词规则：化学题关键信息常在选项里，识别主题后用规范术语重查并
  校验卡标题。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from deeptutor.services.knowledge_cards.store import list_cards

#: 清洗掉数字/标点/空白，保留 ASCII 字母与中文。
_NOISE = re.compile(r"[\s\d\u3000-\u303F!-/:-@\[-`{-~，。；：？！（）《》“”‘’、·…—]+")
_MIN_SCORE = 6
_DOMINANCE = 1.3

_POWER2_RE = re.compile(r"([A-Za-z])\s*\^\s*2|([A-Za-z])²")
_POWER3_RE = re.compile(r"([A-Za-z])\s*\^\s*3|([A-Za-z])³")
_POWER_WORD_RE = re.compile(r"的(?:平方|立方)(?![根差和])|次方")

#: 化学式（FeSO4 / Na2CO3 / KCl / H2O / CH3CH2 / C6H4）。
_CHEM_FORMULA_RE = re.compile(r"(?:[A-Z][a-z]?\d*){2,}|[A-Z][a-z]?\d+")


def _has_chem_formula(text: str) -> bool:
    """Chemical formula evidence must contain lowercase or digit.

    Geometry labels such as ``ABCD`` / ``ABFE`` are all-uppercase and would
    otherwise match the element-run regex, locking geometry questions into the
    chemistry subject by mistake. Real formulas (FeSO4, Na2CO3, KCl, H2O,
    CH3CH2) all carry at least one lowercase letter or digit.
    """
    for match in _CHEM_FORMULA_RE.finditer(str(text or "")):
        token = match.group(0)
        if re.search(r"[a-z0-9]", token):
            return True
    return False

_SUBJECT_STRONG: dict[str, tuple[str, ...]] = {
    "chemistry": (
        "化学", "化学式", "化合价", "分子式", "结构式", "同分异构", "一氯代物",
        "等效氢", "烷烃", "烯烃", "炔烃", "芳香烃", "苯炔", "苯环", "官能团",
        "有机物", "有机化合物", "氧化还原", "氧化剂", "还原剂", "电解质",
        "离子键", "共价键", "化学键", "离子化合物", "共价化合物", "盐类的水解",
        "中和反应", "金属腐蚀", "电化学腐蚀", "原电池", "电解池", "电极反应",
        "化学方程式", "离子方程式", "碳化硅", "浓硫酸", "洗气瓶", "氯化氢",
        "硫酸铁", "氮气", "液氨", "硝酸", "铵盐", "氨水", "纯碱", "小苏打",
        "二氧化碳", "氧气", "氢气", "含氮物质", "氯化钠", "碳酸钠", "碳酸氢钠", "盐酸",
        "氢氧化钠", "物质的变化", "化学变化", "物理变化", "溶液", "溶质",
        "溶剂", "溶解度", "酸碱", "pH", "元素周期", "原子结构", "分子结构",
        "晶体", "反应热", "燃烧热", "酯化", "水解", "合金", "金属材料",
        "无机非金属材料", "催化剂", "离子反应", "电化学", "腐蚀", "防护",
        "化学用语", "冠醚", "超分子", "福尔马林", "甲醛", "甲酸", "石英",
        "二氧化硅", "氢键", "分子间作用", "醇", "酚", "醛", "酮", "羧酸",
        "酯", "消去", "催化氧化", "加成反应", "取代反应", "苯酚", "甲苯",
        "硝化反应", "氧化反应", "还原反应", "摩尔", "物质的量",
        "阿伏加德罗", "气体摩尔体积", "摩尔质量", "摩尔体积",
        "物质的量浓度", "阿伏加德罗常数", "化学计量", "空气", "空气的组成",
        "空气成分", "空气的成分", "体积分数", "稀有气体", "蔗糖", "冰糖", "高分子", "同系物", "极性分子",
    ),
    "physics": (
        "物理", "速度", "加速度", "匀变速", "自由落体", "牛顿", "摩擦力",
        "重力", "弹力", "浮力", "压强", "密度", "杠杆", "滑轮", "机械效率",
        "动能", "势能", "机械能", "内能", "比热容", "电路", "电流", "电压",
        "电阻", "欧姆定律", "电功率", "焦耳定律", "串联", "并联", "磁场",
        "磁感线", "电磁感应", "洛伦兹力", "安培力", "折射", "反射", "透镜",
        "凸透镜", "凹透镜", "声速", "回声", "振动", "频率", "波长", "波速",
        "圆周运动", "向心力", "向心加速度", "万有引力", "卫星", "动量",
        "冲量", "简谐运动", "机械波", "交变电流", "变压器", "光电效应",
        "原子核", "电阻率", "电动势", "电容", "电势", "电场强度", "带电粒子",
    ),
    "math": (
        "数学", "方程", "函数", "不等式", "数列", "等差", "等比", "向量",
        "三角形", "四边形", "多边形", "几何", "立体几何", "空间几何", "空间向量", "面积", "体积", "表面积", "周长",
        "正方形", "长方形", "平行四边形", "菱形", "矩形", "梯形", "等腰梯形",
        "外接球", "内切球", "球心", "球面", "多面体", "二面角", "异面直线",
        "线面角", "空间直角坐标系", "正方体", "长方体", "四面体", "三棱锥", "棱台", "圆台",
        "角平分线", "垂直平分线", "直角", "锐角", "钝角", "正弦", "余弦",
        "正切", "概率", "统计", "平均数", "方差", "中位数", "众数", "分数",
        "小数", "整数", "有理数", "无理数", "实数", "平方根", "立方根",
        "乘方", "指数", "对数", "导数", "微积分", "坐标系", "解析式",
        "抛物线", "双曲线", "椭圆", "棱柱", "棱锥", "圆柱", "圆锥", "球体",
        "集合", "复数", "排列", "组合", "二项式", "数列求和", "三角函数",
    ),
    "biology": (
        "生物", "细胞", "组织", "器官", "系统", "植物", "动物", "微生物",
        "细菌", "真菌", "病毒", "遗传", "基因", "染色体", "DNA", "RNA",
        "光合作用", "呼吸作用", "蒸腾作用", "生态系统", "食物链", "食物网",
        "种群", "群落", "消化", "循环系统", "神经调节", "反射弧", "激素",
        "免疫", "抗原", "抗体", "疫苗", "进化", "自然选择", "生物多样性",
        "显微镜", "细胞分裂", "有丝分裂", "减数分裂", "酶", "ATP", "内环境",
        "稳态", "基因表达", "转录", "翻译", "基因工程", "细胞工程",
    ),
    "geography": (
        "地理", "经纬", "纬度", "经度", "地形", "地势", "气候", "气温",
        "降水", "季风", "气压带", "风带", "洋流", "河流", "湖泊", "山脉",
        "高原", "平原", "盆地", "地形区", "人口", "城市", "城市化", "农业",
        "工业", "交通", "区域", "大洲", "大洋", "板块", "地震", "火山",
        "自然资源", "可持续发展", "地图", "等高线", "比例尺", "人口迁移",
        "人口增长", "行政区", "国土", "疆域", "民族", "经济带",
    ),
}

#: 卡片词面缓存：键为 list_cards() 的同一列表对象。
_VOCAB_CACHE: dict[str, Any] = {"cards": None, "items": []}

_GENERIC_TITLE_BIGRAMS = frozenset({
    "为什", "什么", "说明", "么是", "解释",
    "的意", "意义", "数的", "的概", "概念", "的性", "性质", "的定", "定义",
    "的用", "应用", "的计", "计算", "的运", "运算", "的关", "关系", "公式",
    "方法", "的方", "的识", "认识", "的理", "理解", "的基", "基础", "原理",
})


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or "")))


def detect_subject(text: str) -> str:
    """从题目文本推断学科；信号不足或打平时返回空串（不做跨科硬猜）。"""
    compact = _compact(text)
    if not compact:
        return ""
    upper = compact.upper()
    scores: dict[str, int] = {}
    for subject, words in _SUBJECT_STRONG.items():
        hit = sum(1 for word in words if word in compact or (word.isascii() and word.upper() in upper))
        if hit:
            scores[subject] = hit
    if _has_chem_formula(compact):
        scores["chemistry"] = scores.get("chemistry", 0) + 3
    if not scores:
        return ""
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_subject, best = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0
    if best < 1:
        return ""
    if second and best < second * 1.3 and best - second < 2:
        return ""
    return best_subject


def _chem_metal_corrosion(t: str, u: str) -> bool:
    if any(k in t for k in (
        "金属腐蚀", "电化学腐蚀", "耐腐蚀", "防腐蚀", "防止金属腐蚀",
        "牺牲阳极", "外加电流保护", "涂装", "低磁钢",
    )):
        return True
    return "合金" in t and any(k in t for k in ("熔点", "性能", "材料", "用途"))


def _chem_salt_solution(t: str, u: str) -> bool:
    if "盐类的水解" in t:
        return True
    return "水溶液" in t and any(k in t for k in ("中性", "酸性", "碱性", "酸碱性"))


def _chem_alkane_naming(t: str, u: str) -> bool:
    if any(k in t for k in ("二甲基丁烷", "新己烷")):
        return True
    return ("命名" in t or "名称" in t) and any(k in t for k in ("烷", "CH3", "CH2", "一氯代物", "二甲基"))


def _chem_chemical_bond(t: str, u: str) -> bool:
    if "离子化合物" in t and "共价键" in t:
        return True
    if "离子键" in t and "共价键" in t:
        return True
    return "化学键" in t and any(k in t for k in ("离子", "共价", "电子式"))


def _chem_gas_drying(t: str, u: str) -> bool:
    if "洗气瓶" in t:
        return True
    if "浓硫酸" in t and "吸水" in t:
        return True
    return ("干燥" in t or "水蒸气" in t) and (
        "气体" in t or "氯化氢" in t or "HCL" in u
    )


def _chem_redox(t: str, u: str) -> bool:
    if "氧化还原" in t:
        return True
    if "氧化剂" in t and "还原剂" in t:
        return True
    return "硫酸铁" in t and "电解质" in t


def _chem_equivalent_h(t: str, u: str) -> bool:
    return "一氯代物" in t or "等效氢" in t


def _chem_aromatic(t: str, u: str) -> bool:
    if any(k in t for k in ("苯炔", "芳香烃", "不对称催化")):
        return True
    return "苯环" in t and ("结构" in t or "芳香" in t)


def _chem_nitrogen(t: str, u: str) -> bool:
    if any(k in t for k in ("含氮物质", "氮及其化合物")):
        return True
    return any(k in u for k in ("N2", "NH3", "HNO3")) and any(
        k in t for k in ("性质", "用途", "对应关系")
    )


def _chem_hydrogen_bond(t: str, u: str) -> bool:
    return "氢键" in t


def _chem_alcohol_reactions(t: str, u: str) -> bool:
    return "醇" in t and any(k in t for k in ("消去", "催化氧化", "氧化", "生成醛", "羟基"))


def _chem_group_effect(t: str, u: str) -> bool:
    if "基团之间的相互作用" in t or "基团相互影响" in t:
        return True
    return "基团" in t and any(k in t for k in ("相互作用", "相互影响", "影响"))


def _chem_electronic_formula(t: str, u: str) -> bool:
    return "电子式" in t


def _chem_orbital_config(t: str, u: str) -> bool:
    return any(k in t for k in ("价电子轨道", "轨道表示式", "电子排布式", "价层电子")) and any(
        k in u for k in ("CO", "FE", "CU", "ZN", "NA", "CL", "O", "N", "C")
    )


def _chem_vsepr(t: str, u: str) -> bool:
    return "VSEPR" in u or "价层电子对" in t or "空间结构" in t and any(
        k in u for k in ("SO2", "NH3", "H2O", "CO2", "CH4", "BF3")
    )


def _chem_silica(t: str, u: str) -> bool:
    if "石英" in t:
        return True
    return "二氧化硅" in t and any(k in t for k in ("分子式", "结构", "材料", "性质", "用途"))


def _chem_formic(t: str, u: str) -> bool:
    return "甲酸" in t


def _chem_toxic_formalin(t: str, u: str) -> bool:
    if "福尔马林" in t:
        return True
    return "甲醛" in t and any(k in t for k in ("防腐", "食物", "食品", "消毒", "毒性"))


def _chem_crown_ether(t: str, u: str) -> bool:
    return "冠醚" in t or ("空穴" in t and "碱金属离子" in t)


def _chem_carboxyl_acid(t: str, u: str) -> bool:
    return any(k in t for k in ("羧酸", "酯化", "乙酸", "羧基"))


#: 化学主题词规则（顺序即优先级；verify 只校验卡标题，防止 hint 再跑偏）。
_CHEMISTRY_TOPIC_HINTS: tuple[dict[str, Any], ...] = (
    {"key": "hydrogen_bond", "hint": "分子间作用、氢键与物理性质 先判作用力再判性质",
     "verify": re.compile(r"氢键|分子间作用"), "match": _chem_hydrogen_bond},
    {"key": "alcohol_reactions", "hint": "醇的结构物性与反应部位、条件控制 抓结构部位，判反应路径",
     "verify": re.compile(r"醇"), "match": _chem_alcohol_reactions},
    {"key": "group_effect", "hint": "有机键的极性、断裂与基团相互影响",
     "verify": re.compile(r"基团|相互影响"), "match": _chem_group_effect},
    {"key": "molecular_shape_vsepr", "hint": "分子的空间结构 价层电子对互斥与杂化轨道判断",
     "verify": re.compile(r"空间结构|价层电子对|杂化"), "match": _chem_vsepr},
    {"key": "electronic_formula", "hint": "离子键、共价键与电子式 转移与共用的判写流程",
     "verify": re.compile(r"电子式"), "match": _chem_electronic_formula},
    {"key": "orbital_configuration", "hint": "基态原子与离子的电子排布 按能量填充，按得失电子调整",
     "verify": re.compile(r"电子排布|能层|能级|轨道"), "match": _chem_orbital_config},
    {"key": "toxic_formalin", "hint": "生活中有毒物质的识别与风险防范 看标签、辨来源、控暴露",
     "verify": re.compile(r"有毒物质|风险防范"), "match": _chem_toxic_formalin},
    {"key": "silica_quartz", "hint": "硅、二氧化硅的性质与材料用途 结构—性质—用途推断法",
     "verify": re.compile(r"二氧化硅|硅"), "match": _chem_silica},
    {"key": "formic_acid", "hint": "羧酸结构、甲酸特例与酸性证据链",
     "verify": re.compile(r"甲酸"), "match": _chem_formic},
    {"key": "crown_ether", "hint": "超分子的分子识别与自组装 冠醚",
     "verify": re.compile(r"超分子"), "match": _chem_crown_ether},
    {"key": "metal_corrosion", "hint": "金属的腐蚀与防护 电化学保护 涂装 防止金属腐蚀",
     "verify": re.compile(r"金属的腐蚀与防护|金属材料|合金|无机非金属材料"),
     "match": _chem_metal_corrosion},
    {"key": "salt_solution_neutral", "hint": "盐类的水解 弱离子结合水 溶液显中性",
     "verify": re.compile(r"盐类的水解|溶液的pH|酸和碱"), "match": _chem_salt_solution},
    {"key": "alkane_naming", "hint": "烷烃碳架的列举、命名与物性比较 烷烃",
     "verify": re.compile(r"烷烃"), "match": _chem_alkane_naming},
    {"key": "chemical_bond", "hint": "离子键 共价键 电子式 化学键",
     "verify": re.compile(r"离子键|共价键|化学键"), "match": _chem_chemical_bond},
    {"key": "gas_drying", "hint": "浓硫酸的吸水、脱水与强氧化性 干燥气体",
     "verify": re.compile(r"浓硫酸"), "match": _chem_gas_drying},
    {"key": "redox", "hint": "氧化还原反应 电子转移 氧化剂 还原剂",
     "verify": re.compile(r"氧化还原"), "match": _chem_redox},
    {"key": "equivalent_h", "hint": "等效氢与一氯代物数目 对称分组计数法",
     "verify": re.compile(r"等效氢|一氯代物"), "match": _chem_equivalent_h},
    {"key": "aromatic_hydrocarbon", "hint": "芳香烃 苯环结构 烃的分类",
     "verify": re.compile(r"芳香烃|苯环"), "match": _chem_aromatic},
    {"key": "nitrogen_compounds", "hint": "氮及其化合物 价态转化 检验推理",
     "verify": re.compile(r"氮及其化合物"), "match": _chem_nitrogen},
)


def _detect_chemistry_hint(text: str) -> dict[str, Any] | None:
    compact = _compact(text)
    upper = compact.upper()
    for rule in _CHEMISTRY_TOPIC_HINTS:
        if rule["match"](compact, upper):
            return rule
    return None


def _normalize_for_match(text: str) -> str:
    t = str(text or "")
    t = _POWER2_RE.sub(lambda m: (m.group(1) or m.group(2) or "") + "二次", t)
    t = _POWER3_RE.sub(lambda m: (m.group(1) or m.group(2) or "") + "三次", t)
    if "两根" in t or "两个根" in t:
        t = t + " 求根 根"
    if _POWER_WORD_RE.search(t):
        t = t + " 乘方 底数 指数 幂"
    return t


def _bigrams(text: str) -> set[str]:
    chars = _NOISE.sub("", text)
    if len(chars) < 2:
        return set()
    return {chars[i : i + 2] for i in range(len(chars) - 1)}


def generic_prompt_overlap(question: str, title: str) -> bool:
    """A shared question stem alone cannot identify the topic of a legacy card."""
    overlap = _bigrams(question) & _bigrams(title)
    return bool(overlap & {"为什", "什么", "解释", "说明"}) and not (overlap - _GENERIC_TITLE_BIGRAMS)


def _card_vocab(card: dict[str, Any]) -> tuple[set[str], set[str]]:
    aliases = " ".join(
        str(item) for item in (card.get("aliases") or []) if str(item).strip()
    )
    strong = " ".join(str(card.get(k) or "") for k in ("title", "chapter"))
    if aliases:
        strong += " " + aliases
    weak = " ".join(str(card.get(k) or "") for k in ("definition",))
    weak += " " + " ".join(str(k) for k in (card.get("key_points") or []) if str(k))
    return _bigrams(strong + " " + weak), _bigrams(strong)


def _vocab_items(cards: list[dict[str, Any]]) -> list[tuple[dict[str, Any], set[str], set[str], str]]:
    if _VOCAB_CACHE.get("cards") is cards and _VOCAB_CACHE.get("items"):
        return _VOCAB_CACHE["items"]
    items: list[tuple[dict[str, Any], set[str], set[str], str]] = []
    for card in cards:
        full, strong = _card_vocab(card)
        title_clean = _NOISE.sub("", str(card.get("title") or "")).lower()
        items.append((card, full, strong, title_clean))
    _VOCAB_CACHE["cards"] = cards
    _VOCAB_CACHE["items"] = items
    return items


def _rank_cards(
    text: str,
    cards: list[dict[str, Any]],
) -> tuple[list[tuple[int, int, dict[str, Any]]], str, set[str]]:
    text = _normalize_for_match(text)
    q_big = _bigrams(text)
    q_clean = _NOISE.sub("", text).lower()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    if not q_big:
        return scored, q_clean, q_big
    for idx, (card, full, strong, title_clean) in enumerate(_vocab_items(cards)):
        if not full:
            continue
        score = len(q_big & full) + 2 * len(q_big & strong)
        if len(title_clean) >= 4 and title_clean in q_clean:
            score += min(10, len(title_clean))
        if score > 0:
            scored.append((score, idx, card))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return scored, q_clean, q_big


def _hits_from_scored(
    scored: list[tuple[int, int, dict[str, Any]]],
    *,
    q_clean: str,
    q_big: set[str],
    top_k: int,
    min_score: int,
    min_title: int,
) -> list[tuple[dict[str, Any], float]]:
    if not scored or scored[0][0] <= 0:
        return []
    best, _, best_card = scored[0]
    second, _, second_card = scored[1] if len(scored) > 1 else (0, 0, None)
    if best < min_score:
        return []
    if min_title:
        title_text = str(best_card.get("title") or "")
        alias_text = " ".join(
            str(item) for item in (best_card.get("aliases") or []) if str(item).strip()
        )
        title_big = _bigrams(title_text + (" " + alias_text if alias_text else ""))
        title_clean = _NOISE.sub("", title_text).lower()
        title_in_question = len(title_clean) >= 2 and title_clean in q_clean
        meaningful = (q_big & title_big) - _GENERIC_TITLE_BIGRAMS
        if not title_in_question and len(meaningful) < min_title:
            return []
    if second > 0 and best < second * _DOMINANCE:
        same_chapter = (
            second_card is not None
            and second_card.get("subject") == best_card.get("subject")
            and second_card.get("chapter") == best_card.get("chapter")
        )
        same_subject = (
            second_card is not None
            and second_card.get("subject") == best_card.get("subject")
        )
        close_same_subject = same_subject and (
            best >= second * 1.1 or (best == second and best >= 8)
        )
        if not (same_chapter or close_same_subject):
            return []
    out: list[tuple[dict[str, Any], float]] = [(best_card, float(best))]
    for score, _, card in scored[1:]:
        if score < min_score:
            break
        out.append((card, float(score)))
        if len(out) >= max(1, top_k):
            break
    return out


#: Subjects that can fall back to the BM25 hybrid retriever when the legacy
#: bigram matcher misses or is clearly weaker. Chemistry has its own
#: always-hybrid path + curated topic hints above.
_HYBRID_FALLBACK_SUBJECTS = frozenset({"math", "physics", "biology", "geography"})
_HYBRID_MIN_SCORE = 25.0
_HYBRID_DOMINANCE = 1.08
_HYBRID_LEGACY_MARGIN = 2.0


def _accept_hybrid(
    hybrid_hits: list[tuple[dict[str, Any], float]],
    legacy_hits: list[tuple[dict[str, Any], float]],
    top_k: int,
) -> bool:
    """Gate hybrid fallback so noisy/nonsense queries keep the legacy refuse contract."""
    if not hybrid_hits:
        return False
    top_score = float(hybrid_hits[0][1])
    if top_score < _HYBRID_MIN_SCORE:
        return False
    if len(hybrid_hits) > 1:
        second_score = float(hybrid_hits[1][1])
        if second_score > 0 and top_score < second_score * _HYBRID_DOMINANCE:
            return False
    if legacy_hits:
        legacy_top = float(legacy_hits[0][1])
        if top_score < legacy_top * _HYBRID_LEGACY_MARGIN:
            return False
    return True


def _legacy_hits(
    raw_text: str,
    cards: list[dict[str, Any]],
    *,
    top_k: int,
    min_score: int,
    min_title: int,
) -> list[tuple[dict[str, Any], float]]:
    scored, q_clean, q_big = _rank_cards(raw_text, cards)
    return _hits_from_scored(
        scored, q_clean=q_clean, q_big=q_big,
        top_k=top_k, min_score=min_score, min_title=min_title,
    )


_TRIAL_HINTS = {
    "science-91": r"天气.{0,5}气候",
    "science-97": r"岩石.{0,6}矿物",
    "chinese-92": r"目录.{0,8}页码",
    "chinese-97": r"游览.{0,4}(?:路线|顺序)",
    "english-94": r"favorite season",
    "english-98": r"whose (?:hat|coat|book)",
    "science-89": r"跷跷板.{0,8}支点|杠杆.{0,8}支点",
    "science-90": r"定滑轮.{0,8}(?:省力|方向)",
    "chinese-88": r"提示语.{0,4}(?:后面|句末)",
    "chinese-89": r"提示语.{0,4}中间",
    "english-88": r"what are you doing",
    "english-89": r"i am reading|英语.{0,5}正在读书",
    "science-74": r"保温.{0,8}(?:效果|比较|哪)",
    "science-78": r"开关.{0,8}(?:作用|控制)",
    "chinese-74": r"续写.{0,8}(?:前文|线索)",
    "chinese-80": r"(?:约|通常).{0,6}(?:删掉|去掉|删去)",
    "english-73": r"next to",
    "english-78": r"on foot|步行.{0,6}英语",
    "science-63": r"去皮.{0,5}(?:称|秤|质量)|电子秤.{0,8}去皮",
    "science-65": r"量筒.{0,8}(?:读数|视线|刻度)",
    "chinese-61": r"故事.{0,8}(?:主要人物|主人公)",
    "chinese-69": r"(?:书信|写信).{0,8}(?:署名|落款)",
    "english-62": r"what day is it|英语.{0,8}星期几",
    "english-67": r"what time is it|英语.{0,8}现在几点",
    "science-52": r"月相.{0,8}(?:多久|多少天|几天|周期)",
    "science-54": r"月(?:球|亮).{0,8}(?:自己发光|自身发光|反射太阳光)",
    "chinese-52": r"观察日记.{0,8}(?:前后|变化)",
    "chinese-57": r"诗句.{0,10}(?:哪个季节|什么季节|判断季节)",
    "english-53": r"touch your (?:nose|head|ear|hand)",
    "english-55": r"i can hear|英语.{0,6}听见",
    "science-42": r"(?:同样远|相同路程|路程相同).{0,16}(?:谁快|快慢|谁更快)",
    "science-47": r"土块.{0,10}(?:冒泡|气泡)",
    "chinese-42": r"通知.{0,10}集合地点",
    "chinese-48": r"事实(?:还是|和|与|或)看法",
    "english-43": r"who is (?:he|she)",
    "english-48": r"(?:英语|英文).{0,6}口渴|口渴.{0,6}(?:英语|英文)",
    "science-31": r"(?:发声|声音).{0,4}振动|皮筋.{0,6}发声",
    "science-35": r"振动.{0,5}(?:音调|音高)",
    "chinese-31": r"部首查字",
    "chinese-40": r"留言条.{0,6}(?:格式|怎么写|署名)",
    "english-31": r"how.s the weather|how is the weather|英语.{0,6}问.{0,3}天气",
    "english-39": r"can i borrow|英语.{0,4}借.{0,4}(?:笔|尺)",
    "science-11": r"冰(?:块|雪)?(?:逐渐|慢慢|遇热|受热)?(?:化|融|变成).{0,5}水",
    "science-12": r"水.{0,5}冻成冰",
    "science-13": r"(?:衣服|水迹).{0,8}(?:晾干|变干|晒干)",
    "science-14": r"(?:冷饮|冰水|冰饮).{0,8}(?:水滴|水珠)",
    "science-28": r"(?:东|南|西|北).{0,3}吹.{0,6}风|风向.{0,4}(?:来自|判断|哪边)",
    "chinese-19": r"比喻(?:句|和拟人|与拟人)",
    "chinese-20": r"拟人(?:句|和比喻|与比喻)",
    "chinese-24": r"中心句|段落.{0,3}中心意思",
    "chinese-25": r"概括.{0,6}段意",
    "english-11": r"\bthis\b.{0,8}\bthese\b|\bthese\b.{0,8}\bthis\b",
    "english-12": r"\bthat\b.{0,8}\bthose\b|\bthose\b.{0,8}\bthat\b",
    "english-22": r"英语.{0,6}(?:年龄|几岁)|how old are you",
    "english-23": r"英语.{0,5}问数量|how many.{0,8}(?:复数|单数)",
}


def _pilot_hits(question, cards, subject=""):
    raw = question.casefold().rstrip("。？！?!. ")
    if not raw or len(raw) > 160:
        return []
    rows = {c["id"]: c for c in cards if str(c.get("id", "")).startswith("pilot61-")
            and (not subject or c.get("subject") == subject)}
    if not rows:
        return []
    exact = [c for c in rows.values() if c.get("title","").casefold() == raw or
             any(raw == ex["question"].casefold().rstrip("。？！?!. ")
                 for ex in c.get("example_problems", ()) if isinstance(ex,dict) and ex.get("question"))]
    if len(exact) == 1:
        return [(exact[0], 1.0)]
    names = [k for k,c in rows.items() if c.get("title") and c["title"].casefold() in raw]
    # A direct contrast or ownership question is more specific than subject
    # guessing from "气候" or incidental English demonstratives.
    if not names:
        for suffix, pattern in (
            ("science-91", r"(?:天气[与和跟、]气候|气候[与和跟、]天气).{0,8}(?:区别|不同|区分|差别)"),
            ("english-98", r"\bwhose\s+[a-z]+\s+(?:is|are)\s+(?:this|that|these|those)\b"),
        ):
            row = rows.get("pilot61-" + suffix)
            if row and re.search(pattern, raw):
                return [(row, 0.95)]
    if not names and detect_subject(raw) in {"math","physics","biology","chemistry","geography"}:
        return []
    ids = list(dict.fromkeys(names + ["pilot61-"+key for key,pat in _TRIAL_HINTS.items()
                         if "pilot61-"+key in rows and re.search(pat,raw)]))
    if len(ids) == 1 or set(ids) == {"pilot61-chinese-19","pilot61-chinese-20"}:
        return [(rows[k], 0.95) for k in ids]
    return []


def match_question(
    question_text: str,
    cards: list[dict[str, Any]] | None = None,
    top_k: int = 1,
    min_score: int | None = None,
    min_title: int = 0,
) -> list[tuple[dict[str, Any], float]]:
    """按 bigram 重叠给题目归类，返回 (卡, 得分) 列表（得分降序）。

    学科锁定后，化学命中主题词规则时用规范主题词在已校验标题的候选中重查。
    """
    raw_text = str(question_text or "").strip()
    text = _normalize_for_match(raw_text)
    if len(_NOISE.sub("", text)) < 4:
        return []
    if cards is None:
        cards = list_cards()
    if not cards:
        return []
    if min_score is None and top_k > 0:
        named = _pilot_hits(raw_text, cards)
        if named:
            return named[:top_k]
        # Generic English bigrams (is, he, it...) cannot identify a primary
        # grammar lesson. Keep explicit pilot title, example and rule hits above.
        if re.search(r"(?i)\b[A-Z]{2,}\b", raw_text):
            cards = [c for c in cards if not str(c.get("id", "")).startswith("pilot61-english-")]

    subject = detect_subject(raw_text)
    if subject:
        cards = [card for card in cards if str(card.get("subject") or "") == subject]
        if not cards:
            return []

    if subject == "chemistry":
        try:
            from deeptutor.services.knowledge_cards.retrieval import search_cards

            hybrid_hits = search_cards(
                raw_text, cards=cards, top_k=top_k, subject="chemistry"
            )
            if hybrid_hits:
                return hybrid_hits[: max(1, top_k)]
        except Exception:
            pass

    if min_score is None:
        min_score = max(4, min(_MIN_SCORE, len(_NOISE.sub("", text)) // 4))

    if subject == "chemistry":
        hint = _detect_chemistry_hint(raw_text)
        if hint is not None:
            verified = [
                card for card in cards
                if hint["verify"].search(str(card.get("title") or ""))
            ]
            if verified:
                scored, q_clean, q_big = _rank_cards(hint["hint"], verified)
                hits = _hits_from_scored(
                    scored, q_clean=q_clean, q_big=q_big,
                    top_k=top_k, min_score=1, min_title=0,
                )
                if hits:
                    return hits

    legacy_hits = _legacy_hits(
        raw_text, cards, top_k=top_k, min_score=min_score, min_title=min_title
    )
    if subject in _HYBRID_FALLBACK_SUBJECTS:
        try:
            from deeptutor.services.knowledge_cards.retrieval import search_cards

            hybrid_hits = search_cards(
                raw_text, cards=cards, top_k=max(3, top_k), subject=subject
            )
            if _accept_hybrid(hybrid_hits, legacy_hits, top_k):
                return hybrid_hits[: max(1, top_k)]
        except Exception:  # noqa: BLE001 — hybrid is an enhancement; keep legacy
            pass
    return legacy_hits


def match_question_detailed(
    question_text: str,
    cards: list[dict[str, Any]] | None = None,
    top_k: int = 5,
    subject: str = "",
) -> dict[str, Any]:
    """Retrieve matches plus per-option results for multi-concept questions.

    Chemistry uses the BM25-style hybrid retriever; other subjects keep the
    conservative legacy matcher until their own benchmarks are in place.
    """
    raw_text = str(question_text or "").strip()
    if not raw_text:
        return {"primary": None, "matches": [], "option_matches": {}, "related": []}
    if cards is None:
        cards = list_cards()
    explicit = str(subject or "").strip()
    if explicit:
        cards = [card for card in cards if card.get("subject") == explicit]
        if not cards:
            return {"primary": None, "matches": [], "option_matches": {}, "related": []}
    pilot = _pilot_hits(raw_text, cards, explicit)
    if pilot:
        limit = max(1, top_k)
        return {"primary": pilot[0][0], "matches": pilot[:limit], "option_matches": {},
                "related": [card for card, _ in pilot[limit:]]}
    subj = explicit or detect_subject(raw_text)
    if subj == "chemistry":
        try:
            from deeptutor.services.knowledge_cards.retrieval import search_cards_detailed

            detail = search_cards_detailed(
                raw_text, cards=cards, top_k=top_k, subject="chemistry"
            )
            detail["matches"] = detail.get("matches", [])[: max(1, top_k)]
            detail["primary"] = detail["matches"][0][0] if detail["matches"] else None
            return detail
        except Exception:
            pass
    if subj in _HYBRID_FALLBACK_SUBJECTS:
        try:
            from deeptutor.services.knowledge_cards.retrieval import search_cards_detailed

            detail = search_cards_detailed(
                raw_text, cards=cards, top_k=top_k, subject=subj
            )
            trimmed = detail.get("matches", [])[: max(1, top_k)]
            subject_cards = [
                card for card in cards if str(card.get("subject") or "") == subj
            ] or cards
            text = _normalize_for_match(raw_text)
            min_score = max(4, min(_MIN_SCORE, len(_NOISE.sub("", text)) // 4))
            legacy_hits = _legacy_hits(
                raw_text, subject_cards, top_k=top_k, min_score=min_score, min_title=0
            )
            if _accept_hybrid(trimmed, legacy_hits, top_k):
                detail["matches"] = trimmed
                detail["primary"] = trimmed[0][0] if trimmed else None
                if detail.get("option_matches"):
                    detail["option_matches"] = {
                        opt: rows[:3]
                        for opt, rows in detail["option_matches"].items()
                    }
                return detail
        except Exception:
            pass
    hits = match_question(raw_text, cards=cards, top_k=top_k)
    return {
        "primary": hits[0][0] if hits else None,
        "matches": hits[: max(1, top_k)],
        "option_matches": {},
        "related": [],
    }


__all__ = ["detect_subject", "match_question", "match_question_detailed"]
