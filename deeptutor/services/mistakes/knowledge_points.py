"""最小知识点归组表（2026-11-20，2026-11-25 扩展学科识别）。

不引入完整课标图谱：只把常见的题干说法映射到稳定的中文知识点名，
避免同一道“两根之和”的题有时叫“一元二次方程”、有时叫“根与系数关系”，
导致错题本按知识点分组时被拆成两堆。

规则：
- 先看显式标签（读题/老师/调用方给的），能命中别名就用规范名；
- 再看题干关键词；
- 学科为空/other 时，按命中的规则反推学科（math/physics/chemistry/biology）；
- 都没有就保留原标签；原标签为空则返回空，展示“待归因”，不硬造。

这里只做**可解释的规则匹配**，不调用模型。规则覆盖不到的题宁可留在
“待归因/未分类”，也不为了好看硬塞一个知识点。
"""

from __future__ import annotations

import re

# 规范名 -> 命中别名（全部小写；匹配前会去掉空白）
_RULES: dict[str, dict[str, tuple[str, ...]]] = {
    "math": {
        "一元二次方程": (
            "一元二次", "二次方程", "x²=", "x^2=", "x^{2}=",
            "方程x²", "方程x^2", "方程x^{2}",
            "两根之和", "两根之积", "判别式", "配方法", "因式分解",
        ),
        "一次函数": ("一次函数", "y=2x", "y = 2x", "y=kx+b", "图象不经过", "斜率"),
        "反比例函数": ("反比例", "y=k/x", "y = k/x"),
        "二次函数": (
            "二次函数", "抛物线", "对称轴", "顶点坐标", "开口方向",
            "ax^2", "ax^{2}+bx+c",
        ),
        "函数": ("函数", "f(x)", "定义域", "值域", "奇偶性", "单调性", "零点"),
        "三角形内角和": ("三角形内角和", "内角和", "∠a", "∠b", "∠c", "∠A", "∠B", "∠C"),
        "三角形": ("三角形", "△abc", "全等三角形", "相似三角形", "等腰三角形"),
        "勾股定理": ("勾股", "斜边", "直角三角形"),
        "四边形": ("梯形", "平行四边形", "菱形", "矩形", "正方形", "四边形", "翻折", "折叠"),
        "立体几何": ("正方体", "长方体", "体对角线", "棱长", "三视图", "圆锥", "圆柱"),
        "整式运算": (
            "整式", "单项式", "多项式", "合并同类项", "同类项", "去括号",
            "幂的运算", "同底数幂", "积的乘方", "代数式", "系数", "次数",
            "a^2", "a^{2}",
        ),
        "分式": ("分式", "通分", "分母", "约分"),
        "实数运算": (
            "二次根式", "根号", "√", "绝对值", "负指数", "科学记数法",
        ),
        "列代数式": ("列代数式", "总面积", "陆地面积", "面积占", "表示为"),
        "方程与不等式": ("一元一次方程", "不等式", "解集", "数轴表示", "解方程", "方程的解"),
        "概率": ("概率", "骰子", "随机", "等可能"),
        "统计量": ("中位数", "平均数", "众数", "方差", "频数"),
    },
    "physics": {
        "速度": ("速度", "路程", "km/h", "m/s"),
        "密度": ("密度", "g/cm", "kg/m"),
        "重力": ("重力", "g=mg", "质量", "牛顿"),
        "浮力": ("浮力", "阿基米德", "排开"),
        "欧姆定律": ("欧姆定律", "电阻", "电流", "电压"),
        "电功率": ("电功率", "千瓦时", "焦耳"),
        "光学": ("凸透镜", "凹透镜", "焦距", "成像", "折射", "反射", "光屏"),
        "力学": ("摩擦力", "加速度", "受力分析", "压强", "杠杆", "滑轮", "机械能", "做功"),
        "声与热": ("声速", "声音", "温度", "热量", "比热容", "熔化", "凝固", "汽化", "液化"),
    },
    "chemistry": {
        "化学方程式配平": ("配平", "化学方程式", "h2+o2", "h2 + o2"),
        "质量守恒": ("质量守恒", "反应前后", "原子个数"),
        "化学计量": ("mol", "摩尔", "相对分子质量", "质量分数"),
        "酸碱盐": ("酸碱", "ph", "中和", "复分解"),
        "元素化合物": ("元素", "化合物", "氧化物", "盐"),
        "化学实验仪器": ("分液漏斗", "长颈漏斗"),
        "物质分离": ("分液漏斗分离", "蒸馏提纯", "萃取剂"),
        "气体制备": ("实验室制取", "实验室制备", "发生装置和收集装置", "高锰酸钾", "制取氧气", "试管", "集气瓶", "排水法", "向上排空气"),
    },
    "biology": {
        "细胞结构": ("细胞", "细胞膜", "细胞核", "细胞质", "线粒体", "叶绿体"),
        "光合作用": ("光合作用", "光反应", "暗反应"),
        "呼吸作用": ("呼吸作用", "有氧呼吸", "无氧呼吸"),
        "遗传": ("遗传", "基因", "染色体", "显性", "隐性"),
        "生态系统": ("生态系统", "食物链", "食物网", "生产者", "消费者"),
    },
}

_CN_NUM = re.compile(r"\s+")

# 学科级符号提示：题干可能没有知识点关键词，但符号已经能说明是数学。
# 这些提示只推断 subject，不生成 knowledge_point，避免把 sqrt 出现过的
# 几何题硬标成“实数运算”。
_SUBJECT_HINTS: dict[str, tuple[str, ...]] = {
    "math": ("√", "\\sqrt", "π", "∠", "△", "≤", "≥", "≠", "f(x)"),
}


def _norm(text: str) -> str:
    return _CN_NUM.sub("", str(text or "").lower())


def _haystack(question_text: str, existing: list[str] | None = None) -> str:
    parts = [_norm(question_text)]
    parts.extend(_norm(label) for label in (existing or []))
    return "".join(parts)


def _matches(subject: str, haystack: str) -> list[str]:
    """Return the canonical labels of *subject* whose aliases appear in text."""
    hits: list[str] = []
    for canonical, aliases in _RULES.get(subject, {}).items():
        if any(_norm(alias) in haystack for alias in aliases):
            hits.append(canonical)
    # Do not double-count the suffix of a specific function name.
    if subject == "math" and "函数" in hits:
        remaining = haystack
        for label in hits:
            if label != "函数" and label.endswith("函数"):
                remaining = remaining.replace(_norm(label), "")
        if not any(_norm(alias) in remaining for alias in _RULES["math"]["函数"]):
            hits.remove("函数")
    return hits


def infer_subject(
    question_text: str,
    existing: list[str] | None = None,
    *,
    fallback: str = "",
) -> str:
    """Infer a subject from question text/existing labels.

    Explicit non-``other`` subjects win. Only when the caller has no subject
    (or says ``other``) do we count rule hits and return the subject with the
    most matches. No match stays ``other`` — we never invent a subject.
    """
    base = str(fallback or "").strip().lower()
    if base and base not in {"other"}:
        return base

    haystack = _haystack(question_text, existing)
    best_subject = "other"
    best_hits = 0
    for subject in _RULES:
        hits = len(_matches(subject, haystack))
        if hits > best_hits:
            best_subject = subject
            best_hits = hits
    if best_hits == 0:
        for subject, hints in _SUBJECT_HINTS.items():
            if any(_norm(hint) in haystack for hint in hints):
                return subject
    return best_subject


def canonicalize(
    subject: str,
    question_text: str,
    existing: list[str] | None = None,
) -> list[str]:
    """返回稳定、去重的知识点名；没有命中时保留原标签。"""
    subj = str(subject or "").lower()
    if subj in {"", "other"}:
        subj = infer_subject(question_text, existing, fallback="other")
    # 只拿题干匹配规则。不要把 existing 标签拼进来：已有“列代数式”会因
    # 包含“代数式”再命中“整式运算”，把归组键带到更宽的知识点上。
    hits = _matches(subj, _norm(question_text))[:3]
    if hits:
        return hits

    cleaned: list[str] = []
    for raw in existing or []:
        value = str(raw or "").strip()
        if not value or value.lower().startswith(("kg_", "kg-", "kp_")):
            continue
        if value not in cleaned:
            cleaned.append(value[:40])
    return cleaned[:3]


def classify(
    subject: str,
    question_text: str,
    existing: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Normalize subject + knowledge points in one call.

    Used by every mistake-ingestion path and by the one-time backfill so new
    records and old records go through the same rules.
    """
    base = str(subject or "").strip().lower()
    if base in {"", "other"}:
        base = infer_subject(question_text, existing, fallback="")
    points = canonicalize(base, question_text, existing)
    return (base or "other"), points


__all__ = ["canonicalize", "classify", "infer_subject"]
