"""读题结果清洗与几何修复（2026-12-05）。

这些规则只处理“读题引擎已经给出的内容”，不重新调用模型：
- 剥离印刷的【答案】/【解析】与卷头标题，避免答案泄漏、把解析当题；
- 从题干里补拆 A–D 选项（OCR 常把选项并进题干）；
- 用题内元素的元素框收紧整题 bbox（Baidu qus_location 有时给整页框）；
- 对末题/异常大框做保守回填，避免“点任意位置都打开末题”。

全部 fail-open：任何不确定都保留原值，宁可不清洗，不制造新的错框。
"""

from __future__ import annotations

import re
from typing import Any

#: 题干里出现这些标记时，后面都是印刷答案/解析，不属于题干。
_PRINTED_ANSWER_RE = re.compile(
    r"【\s*答案\s*】|【\s*解析\s*】|(?<![\w])答案\s*[:：]|(?<![\w])解析\s*[:：]"
)

_OPTION_RE = re.compile(
    r"^\s{0,4}(?:[（(]\s*([A-H])\s*[）)]|([A-H])\s*[.、．])\s*(.*)$"
)
#: 选项头（点/括号形式）：``A.`` ``A．`` ``（A）``。
#: **顿号不在其中**（2026-12-11）：数学/物理题干里「点A、B」「F、F₂」「直线AB、CD」
#: 全是顿号列举，把 ``、`` 当选项分隔符会在列举处把题干切断——第 8 题（椭圆光学性质）
#: 就断在「左右焦点分别为」，后半段条件被当成"选项 F"丢弃，孩子拿到的是一道无解题。
_OPTION_HEAD_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?=(?:[（(]\s*[A-H]\s*[）)])|(?:[A-H]\s*[.．]\s*))"
)
#: 顿号形式的选项头（``A、1  B、2``）：中文卷常用，但与列举同形，
#: 只在**成组出现**（≥2 个有效正文）时才认，见 ``_split_heads``。
_OPTION_HEAD_CN_RE = re.compile(r"(?i)(?<![A-Za-z0-9])(?=[A-H]\s*、\s*)")
#: 列举痕迹：选项字母后紧跟「另一个同类字母 + 顿号/逗号」（F、F₂ / A、B 两点）
_ENUM_AFTER_LETTER_RE = re.compile(r"^[A-Ha-h]\s*[、,，]")
#: 正文只有标号自身（"C." "D."）——选项内容缺失，不是可用的选项正文
_LABEL_ONLY_RE = re.compile(r"^[A-H]\s*[.．、]?$", re.IGNORECASE)


def _option_parts(match: re.Match[str]) -> tuple[str, str]:
    """选项正则的字母/正文；兼容 ``A.`` 与 ``（A）`` 两种写法。"""
    return (match.group(1) or match.group(2) or "").upper(), (match.group(3) or "").strip()


def _is_option_segment(letter: str, body: str, *, strict: bool = False) -> bool:
    """切出来的一段到底是不是真选项？列举/空标号/整句题干一律不算。

    这是 2026-12-11「拆出来的题不完整」的直接防线：误判成选项的段会被
    下游当选项丢弃，题干就断在那里，所以宁可判成"不是选项"（回填题干）。

    ``strict``：顿号形式专用——顿号在题干里是列举（点A、B／F、F₂），
    只有正文**不以字母开头**才可能是选项（"A、1"、"A、√2"）。
    """
    body = (body or "").strip()
    if not body:
        return False
    if _ENUM_AFTER_LETTER_RE.match(body):
        return False  # "F、F₂…"：这是列举，不是选项 F
    if _LABEL_ONLY_RE.match(body):
        return False  # "C." "D."：只有标号，正文没读出来
    if strict and re.match(r"^[A-Za-z]", body):
        return False  # "A、B在圆上…"：顿号 + 字母起头 = 列举
    # 整句题干（够长且带中文题干关联词）当成选项，等于把题干切走。
    # 只认中文关联词，不认逗号——英语/语文选择题的长选项常带 ", "'，'
    # 用标点判会把正常选项一起丢掉。
    if len(body) >= 48 and re.search(r"且|则|若|分别为|所以|因此|求|解得", body):
        return False
    return True


def _split_heads(
    text: str, pattern: re.Pattern[str], *, strict: bool = False
) -> tuple[str, dict[str, str], bool]:
    """按选项头切分一行；返回 (题干, 选项, 是否命中真选项)。

    未匹配成选项的段**回填题干**（原实现静默丢弃，等于删字），
    这是"题干被拦腰截断"的另一半原因。
    """
    segs = pattern.split(text)
    if len(segs) <= 1:
        return text, {}, False
    head = segs[0].strip()
    options: dict[str, str] = {}
    leftovers: list[str] = []
    for seg in segs[1:]:
        m = _OPTION_RE.match(seg.strip())
        if m:
            letter, body = _option_parts(m)
            if _is_option_segment(letter, body, strict=strict):
                options.setdefault(letter, body)
                continue
        leftovers.append(seg.strip())
    stem = head
    if leftovers:
        stem = " ".join([head] + [s for s in leftovers if s]).strip()
    return stem, options, bool(options)

#: 题干末字落在这些词上 → 一句话没说完（"左右焦点分别为" "则" "求"）。
#: 2026-12-11 第二道防线：上游清洗/切题再出岔子时，用它把"残题"标出来，
#: 不让半道无解的题静默进到讲题环节。
_DANGLING_TAIL_RE = re.compile(
    r"(?:分别为|分别|如下|下列|则|求|且|若|设|其中|过|交于|中|为|是|的|和|与|及|或|、|，|,|；|;|：|:|（|\(|\[)$"
)
_TRUNCATE_HEAD_NOISE_RE = re.compile(r"^\s*(?:\d{1,2}\s*[.．、]\s*)?")
_TRUNCATE_MIN_CHARS = 18


def looks_truncated_stem(text: str) -> bool:
    """题干看起来是否被拦腰截断（确定性启发式，无模型调用）。

    判据（任一命中即认为可疑）：
    - 去掉题号后正文过短（< 18 字）——正常题目几乎不可能这么短；
    - 末字是"分别为/则/求/且…"这类悬空词，一句话没说完；
    - 括号开合不配对（``（`` 多于 ``）``）。
    判"可疑"不改数据，只用于告警与界面提示：宁可让家长知道"没框全"，
    也不要孩子对着一道缺条件的题发呆。
    """
    t = str(text or "").strip()
    if not t:
        return True
    body = _TRUNCATE_HEAD_NOISE_RE.sub("", t).strip()
    if re.search(r"[？?。]\s*$", body):
        return False  # 以问号/句号收尾 = 说完了（"求x的值。" 这种短题也算完整）
    if len(body) < _TRUNCATE_MIN_CHARS:
        return True
    if _DANGLING_TAIL_RE.search(body):
        return True
    if body.count("（") + body.count("(") > body.count("）") + body.count(")"):
        return True
    return False

#: 卷头/试卷标题：不含空题括号、设问词，且带试卷/考试类词。
_TITLE_WORDS_RE = re.compile(
    r"试卷|测试卷|期末|期中|月考|练习|复习|检测|模拟|章末|统一考试|质量检测|"
    r"考试|联考|统考|调研|诊断|适应性|质量监测"
)
_TITLE_QUESTION_RE = re.compile(r"[（(]\s*[)）]|[？?]|下列|已知|设|求|计算|证明|判断")
_TITLE_NUMBERED_RE = re.compile(r"^\s*\d{1,2}\s*[.．、]")
_TITLE_SECTION_RE = re.compile(r"^\s*[一二三四五六七八九十]+\s*[、.．]")

_SUBJECT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "math": (
        "数学", "方程", "函数", "数列", "导数", "向量", "几何", "三角形", "圆",
        "概率", "统计", "不等式", "解析", "坐标", "勾股", "相似", "全等", "积分",
        "分式", "根式", "二次根式", "轴对称", "无理数", "实数", "正方形",
        "等腰", "直角", "角平分线", "垂直平分线", "作图", "证明", "随机",
        "解析式", "因式分解", "整式", "多项式", "线段", "射线", "直线",
        "最小值", "最大值", "取值范围", "求证", "中点", "斜率", "椭圆", "双曲线",
        "抛物线", "空间向量", "立体几何", "平面向量",
    ),
    "physics": (
        "物理", "速度", "加速度", "力", "牛顿", "电路", "电流", "电压", "电阻",
        "电场", "磁场", "浮力", "压强", "机械能", "动量", "光学", "折射", "波长",
        "圆周运动", "向心加速度", "向心力", "角速度", "线速度", "速率", "质点",
        "摩擦因数", "弯道", "外轨", "内轨", "齿轮", "转盘", "受力", "支持力",
        "拉力", "重力", "磁感应强度", "磁场力", "安培力", "电荷", "电势能",
        "电容器", "电流传感器", "电磁波", "能量量子化", "简谐运动", "机械波",
        "交变电流", "光电效应", "楞次定律", "电磁感应", "洛伦兹力",
    ),
    "chemistry": (
        "化学", "元素", "分子", "原子", "离子", "溶液", "氧化还原", "氧化剂",
        "还原剂", "氧化反应", "还原反应", "酸碱", "化学反应", "分解反应",
        "化合反应", "置换反应", "复分解反应", "化合价", "电解质", "有机",
        "无机", "摩尔", "阿伏加德罗", "酯化", "水解", "电极", "物质", "电负性",
        "乙酸乙酯", "离子方程式", "电离能", "共价键", "顺反异构", "同分异构",
        "空气的组成", "空气成分", "氧气", "氮气", "二氧化碳", "稀有气体",
        "混合物", "纯净物", "化学用语", "结构式", "分子式", "电子式", "VSEPR",
        "空间结构", "烷烃", "同系物", "高分子", "晶体", "极性分子", "蔗糖",
        "冰糖", "质量守恒", "化学方程式", "酸碱盐", "溶液",
    ),
    "biology": (
        "生物", "细胞", "遗传", "基因", "DNA", "RNA", "蛋白质", "光合", "呼吸",
        "生态", "种群", "群落", "免疫", "抗原", "抗体", "真核", "原核", "细菌",
        "真菌", "病毒", "染色体", "酶", "甲状腺", "激素", "褪黑素", "下丘脑",
        "垂体", "内环境", "稳态", "神经元", "突触", "反射", "血糖", "体温",
        "组织液", "血浆", "淋巴", "减数分裂", "有丝分裂", "生态系统", "组织",
        "器官", "植物", "动物", "种子", "菜豆", "桃花", "草履虫", "甲状腺激素",
        "分生组织", "输导组织", "营养组织", "光合作用", "呼吸作用", "食物链",
        "食物网", "显微镜", "细胞分裂", "细胞分化",
    ),
    "chinese": (
        "语文", "注音", "错别字", "词语", "标点", "成语", "病句", "文言文",
        "古诗", "诗歌", "鉴赏", "修辞", "拼音", "字形", "阅读", "作文",
        "默写", "文学常识", "句式",
    ),
}

_BAND_SENIOR_RE = re.compile(r"高[一二三]|高中|高考|必修|选择性必修")
_BAND_JUNIOR_RE = re.compile(r"初[一二三]|初中|中考|[七八九]年级")
_BAND_PRIMARY_RE = re.compile(r"小学|[一二三四五六]年级")


def strip_printed_answer(text: str) -> str:
    """截断印刷答案/解析；只保留此前的题干。"""
    raw = str(text or "")
    m = _PRINTED_ANSWER_RE.search(raw)
    if m:
        raw = raw[: m.start()]
    # 行首单独的 "答案：D" 已在正则里处理；再清一遍尾部残留。
    raw = re.sub(r"(?m)^\s*(?:答案|解析)\s*[:：].*$", "", raw)
    return raw.strip()


_PAPER_INSTRUCTION_RE = re.compile(
    r"答题卡|考生|注意事项|铅笔|橡皮|准考证|考试时间|考试结束|本试卷|满分|"
    r"选出每小题|答非选择题|答选择题时|填涂|作答"
)


def looks_like_paper_instruction(text: str) -> bool:
    """卷首注意事项/答题说明，不是试卷标题。"""
    t = " ".join(str(text or "").split())
    if not t:
        return False
    if _PAPER_INSTRUCTION_RE.search(t):
        return True
    if _TITLE_NUMBERED_RE.match(t):
        return True
    return bool(re.match(r"^\s*(?:一|二|三)\s*[、.．]", t))


def looks_like_paper_title(text: str) -> bool:
    """卷头标题（不是题）：短、无空题括号/设问、含试卷类词。"""
    t = str(text or "").strip()
    if not (4 <= len(t) <= 100):
        return False
    if looks_like_paper_instruction(t):
        return False
    if _TITLE_QUESTION_RE.search(t):
        return False
    if _TITLE_SECTION_RE.match(t):
        return False
    return bool(_TITLE_WORDS_RE.search(t))


_HEADER_INSTRUCTION_RE = re.compile(
    r"^\s*\d{1,2}\s*[．.、]|答选择题时|选出每小题|答非选择题|用铅笔|写在答题卡上|考试结束后"
)


def looks_like_paper_header(text: str) -> bool:
    """卷头/考生须知块（比标题长，含满分/考试时间/答题卡等）。

    这类块不是题，但包含卷名和学科信息；读题接口会先拿它补 paper_title，
    再从题目列表里剔除。
    """
    t = str(text or "").strip()
    if not (8 <= len(t) <= 240):
        return False
    if _HEADER_INSTRUCTION_RE.search(t):
        return False
    if not re.search(r"试卷|试题|考试", t):
        return False
    if not re.search(r"满分|考试时间|考试时长|考生|答题卡|共\d+页", t):
        return False
    if re.search(r"[？?]|下列|如图|已知|求|计算|证明", t):
        return False
    return True


def split_inline_options(text: str) -> tuple[str, dict[str, str]]:
    """从题干中拆出 A–H 选项；返回 (剩余题干, 选项)。

    兼容一行多个选项（OCR 常把四个选项压成一段）与逐行选项。

    2026-12-11 修订（「拆出来的题不完整」）：两条纪律
    1. 顿号 ``、`` 只在**成组出现**时才算选项分隔符（``A、1 B、2``）；题干里的
       ``点A、B`` ``F、F₂`` 是列举，不是选项，按列举切会把题干拦腰截断。
    2. 切出来却不是选项的段**回填题干**，绝不静默丢弃——宁可多留一段文字，
       也不能让孩子拿到半道无解的题。
    """
    stem_lines: list[str] = []
    options: dict[str, str] = {}
    for ln in str(text or "").splitlines():
        stripped = ln.strip()
        if not stripped:
            continue
        stem, found, hit = _split_heads(stripped, _OPTION_HEAD_RE)
        if hit:
            if stem:
                stem_lines.append(stem)
            for letter, body in found.items():
                options.setdefault(letter, body)
        else:
            # 本行没有真选项：原样保留（含被顿号误切的列举）
            stem_lines.append(ln)
    if not options:
        # 单行 / 无换行 / 顿号成组：整段再切一次。
        whole = str(text or "")
        stem, found, hit = _split_heads(whole, _OPTION_HEAD_RE)
        if hit:
            return stem, found
        stem, found, hit = _split_heads(whole, _OPTION_HEAD_CN_RE, strict=True)
        # 顿号形式要求成组（≥2 项）且只认字母起头之外的正文，
        # 否则「点A、B在圆上，点C、D在圆外」会被拆成四个假选项。
        if hit and len(found) >= 2:
            return stem, found
    return "\n".join(stem_lines).strip(), options


#: OCR 把相邻选项压进同一个选项正文时，常见形态：
#:   D: "8 C -1"          → D=8, C=-1
#:   C: "第三象限 D第四象限" → C=第三象限, D=第四象限
#: 只切当前选项之后/之前“尚未出现”的 A–D 标号，并要求标号后接中文或空白 +
#: 非空内容；正常公式里的 A+B 或 x 里的字母不会被切。
_MERGED_OPTION_HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-D])(?=\s*[一-鿿]|\s+[^\s])"
)


def repair_merged_options(options: dict[str, str] | None) -> dict[str, str]:
    """Split OCR-merged option bodies into separate A–D choices.

    Conservative and fail-open: only labels A–D that are not already present
    and that appear at a token boundary are split. If a split would produce an
    empty piece (or an existing label would be overwritten), that body is left
    unchanged. The leading duplicate label ("A第一象限" in option A) is stripped.
    """
    if not isinstance(options, dict) or not options:
        return {}
    cleaned: dict[str, str] = {}
    for key, raw in options.items():
        letter = str(key or "").strip().upper()[:1]
        if letter not in "ABCD":
            continue
        body = str(raw or "").strip()
        if not body:
            continue
        # "A第一象限" / "A. 第一象限" inside option A: remove the repeated label.
        body = re.sub(rf"^{letter}\s*[.．、]?\s*(?=[一-鿿])", "", body).strip()
        cleaned[letter] = body

    taken = set(cleaned)
    for letter in sorted(list(cleaned)):
        body = cleaned.get(letter, "")
        if not body:
            continue
        matches = [
            m for m in _MERGED_OPTION_HEAD_RE.finditer(body)
            if m.group(1) != letter and m.group(1) not in taken
        ]
        if not matches:
            continue
        pieces: list[tuple[str, str]] = []
        cursor = 0
        current_letter = letter
        ok = True
        for match in matches:
            new_letter = match.group(1)
            if new_letter in taken or new_letter == current_letter:
                continue
            before = body[cursor:match.start()].strip()
            if not before:
                ok = False
                break
            pieces.append((current_letter, before))
            current_letter = new_letter
            cursor = match.end()
        if not ok:
            continue
        tail = body[cursor:].strip()
        if not tail:
            continue
        pieces.append((current_letter, tail))
        # Require at least one new option and every piece non-empty.
        new_letters = [l for l, _ in pieces if l not in taken]
        if not new_letters:
            continue
        # Don't overwrite an existing key from a previous pass.
        merged_piece = False
        for piece_letter, piece_body in pieces:
            if piece_letter in cleaned and piece_letter != letter:
                merged_piece = True
                break
        if merged_piece:
            continue
        for piece_letter, piece_body in pieces:
            cleaned[piece_letter] = piece_body
            taken.add(piece_letter)
    return {key: cleaned[key] for key in sorted(cleaned)}


def infer_subject(title: str = "", text: str = "") -> str:
    """确定性学科推断；不确定返回空串（调用方决定回退 other）。

    2026-12-23：按关键词长度加权。旧的“命中一个词得 1 分”会让
    “圆周运动”里的单字“圆”与“加速度”等长词同分，物理卷被数学/化学抢走；
    并且“二氧化碳/作出反应”会分别误命中化学的“氧化/反应”。改成长词权重更高，
    单字词只作弱信号，并要求至少 3 分才落学科。
    """
    hay = f"{title or ''} {text or ''}"[:2000]
    title_hay = str(title or "")[:200]
    scores: dict[str, int] = {}
    for subject, words in _SUBJECT_KEYWORDS.items():
        score = 0
        for w in words:
            if not w:
                continue
            weight = len(w) if len(w) > 1 else 1
            if w in hay:
                score += weight
            if w in title_hay:
                score += weight * 2
        if score:
            scores[subject] = score
    if not scores:
        return ""
    best = max(scores.items(), key=lambda kv: kv[1])
    if best[1] < 3:
        return ""
    return best[0]


def infer_band(title: str = "", text: str = "") -> str:
    """确定性学段推断；识别不到返回空串。"""
    hay = f"{title or ''} {text or ''}"[:1200]
    if _BAND_SENIOR_RE.search(hay):
        return "senior_high"
    if _BAND_JUNIOR_RE.search(hay):
        return "junior"
    if _BAND_PRIMARY_RE.search(hay):
        return "primary_high"
    # 标题缺失时用专属词兜底：高中词优先；初中词仅在没有高中信号时生效，
    # 避免把“高中物理/化学”因出现“氧气/电路”等共享词误判成初中。
    senior_hints = (
        "电负性", "电离能", "杂化", "共价键", "离子键", "顺反异构", "同分异构",
        "酯化", "水解", "阿伏加德罗", "物质的量", "氧化还原", "离子方程式",
        "化学平衡", "有机合成", "晶胞", "焓", "熵", "核素", "同位素",
        "乙酸乙酯", "取代反应", "加成反应", "消去反应", "基态", "价层电子",
        "轨道表示式", "电子排布", "配位键", "分子晶体", "离子晶体", "共价晶体",
        "甲状腺激素", "褪黑素", "下丘脑", "内环境", "稳态", "激素调节",
        "神经调节", "免疫调节", "减数分裂", "基因表达", "遗传定律",
        "弱电解质", "合成高分子", "电解", "冰晶石", "键角", "沸点",
        "相对原子质量", "分子晶体", "离子晶体", "共价晶体",
        "圆周运动", "向心加速度", "向心力", "角速度", "动能定理", "动量守恒",
        "电场强度", "电势能", "电容器", "电磁感应", "洛伦兹力", "安培力",
        "简谐运动", "机械波", "交变电流", "光电效应", "原子核", "万有引力",
    )
    junior_hints = (
        "生态系统", "细胞分裂", "细胞分化", "分生组织", "输导组织", "菜豆",
        "桃花", "草履虫", "显微镜", "光合作用", "呼吸作用", "食物链", "食物网",
        "空气的组成", "空气成分", "氧气", "氮气", "稀有气体", "化合反应",
        "分解反应", "质量守恒", "化学方程式", "酸碱盐", "声现象", "物态变化",
        "凸透镜", "凹透镜", "密度", "压强", "浮力", "杠杆", "滑轮", "欧姆定律",
        "电功率", "比热容", "串联", "并联", "电流表", "电压表", "滑动变阻器",
    )
    senior_hits = sum(1 for w in senior_hints if w in hay)
    junior_hits = sum(1 for w in junior_hints if w in hay)
    if senior_hits >= 2 or (senior_hits and senior_hits > junior_hits):
        return "senior_high"
    if junior_hits >= 2:
        return "junior"
    return ""


def repair_problem_bboxes(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """保守修复异常巨大的题框。

    只处理“面积 > 0.5 页 或 高度 > 0.45 页”的题，且优先处理靠后的题：
    把顶边压到前面所有正常题的底边之下，高度取正常题高度的中位数 1.8 倍。
    前面的题不动——避免把真正的整页阅读题裁坏。
    """
    if not problems:
        return problems
    heights: list[float] = []
    for p in problems:
        bb = p.get("bbox")
        if isinstance(bb, (list, tuple)) and len(bb) == 4:
            try:
                h = float(bb[3])
            except (TypeError, ValueError):
                continue
            if 0.01 < h < 0.3:
                heights.append(h)
    heights.sort()
    median_h = heights[len(heights) // 2] if heights else 0.1

    for idx, p in enumerate(problems):
        bb = p.get("bbox")
        if not isinstance(bb, (list, tuple)) or len(bb) != 4:
            continue
        try:
            x, y, w, h = (float(v) for v in bb)
        except (TypeError, ValueError):
            continue
        if not (h > 0.45 or w * h > 0.5):
            continue
        if idx == 0:
            # 第一题可能是整页阅读/材料题，保留原框。
            continue
        prev_any = 0.0
        prev_normal = 0.0
        for earlier in problems[:idx]:
            eb = earlier.get("bbox")
            if not isinstance(eb, (list, tuple)) or len(eb) != 4:
                continue
            try:
                ey, eh = float(eb[1]), float(eb[3])
            except (TypeError, ValueError):
                continue
            prev_any = max(prev_any, ey + eh)
            if eh < 0.45:
                prev_normal = max(prev_normal, ey + eh)
        # 当前题从上一题上方开始（典型全页坏框）时，上一题即使本身也是
        # 大材料题，也应该用它的底边来裁；否则 q22/q23 这类两题互套的
        # 页面永远修不到。
        prev_bottom = prev_any if y < prev_any - 0.01 else prev_normal
        if prev_bottom <= 0.02 or prev_bottom >= 0.985:
            continue
        if idx == 1 and y >= prev_bottom - 0.01:
            # 第二题从上一题下方开始：可能是长材料题/整页阅读题，保留。
            # 只有它“从上一题上方开始”（y 明显小于 prev_bottom）才是
            # 典型的全页坏框，需要压到上一题下方。
            continue
        top = min(0.985, prev_bottom + 0.008)
        bottom = min(1.0, y + h)
        if bottom - top < 0.025:
            continue
        new_h = min(bottom - top, max(0.03, median_h * 1.8))
        p["bbox"] = [round(x, 4), round(top, 4), round(w, 4), round(new_h, 4)]
    return problems


__all__ = [
    "strip_printed_answer",
    "looks_like_paper_instruction",
    "looks_like_paper_title",
    "looks_like_paper_header",
    "repair_merged_options",
    "split_inline_options",
    "infer_subject",
    "infer_band",
    "repair_problem_bboxes",
]
