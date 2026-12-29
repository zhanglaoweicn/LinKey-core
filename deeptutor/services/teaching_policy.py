"""Unified teaching policy: subject + question type + textbook edition → visual strategy.

画图解题和视频课件不应该用一套通用提示词走到底：

* 数学几何/函数/证明、物理受力/电路/光路、化学方程式/微观粒子、生物系谱/
  细胞结构、地理地图/气候图，各自需要不同的图形语言和动画生成逻辑；
* 图片模型不是越多越好：精确关系图（几何/电路/光路/系谱/函数曲线/地图）
  必须由确定性矢量图元承担；只有结构形态、实验装置、实景/情境插图才允许
  图片模型介入，并且要限制类型与张数；
* 教材版本（人教版/苏教版/北师大版…）会影响章节顺序、术语和呈现口径，
  但版本差异只能来自知识卡、用户上传教材或题面，模型不得凭记忆编造差异。

本模块是纯确定性逻辑（零 token、无 IO 依赖；档案/知识卡查询失败全部失败开放），
返回 ``TeachingPolicy`` 供画图与视频课件两条链路复用。
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

# ── 教材版本 ────────────────────────────────────────────────────────────────

EDITION_LABELS: dict[str, str] = {
    "renjiao": "人教版",
    "sujiao": "苏教版",
    "beishida": "北师大版",
    "hujiao": "沪教版",
    "waiyan": "外研版",
    "zhejiao": "浙教版",
    "qingdao": "青岛版",
    "xiangjiao": "湘教版",
    "yuelu": "岳麓版",
    "tongbian": "统编版（部编版）",
}

#: 长别名优先匹配；值统一为 edition key。
_EDITION_ALIASES: tuple[tuple[str, str], ...] = (
    ("人教版", "renjiao"),
    ("人教", "renjiao"),
    ("pep", "renjiao"),
    ("苏教版", "sujiao"),
    ("苏教", "sujiao"),
    ("北师大版", "beishida"),
    ("北师大", "beishida"),
    ("北师版", "beishida"),
    ("沪教版", "hujiao"),
    ("沪教", "hujiao"),
    ("外研版", "waiyan"),
    ("外研", "waiyan"),
    ("浙教版", "zhejiao"),
    ("浙教", "zhejiao"),
    ("青岛版", "qingdao"),
    ("青岛", "qingdao"),
    ("湘教版", "xiangjiao"),
    ("湘教", "xiangjiao"),
    ("岳麓版", "yuelu"),
    ("岳麓", "yuelu"),
    ("统编版", "tongbian"),
    ("部编版", "tongbian"),
    ("统编", "tongbian"),
    ("部编", "tongbian"),
)

_SUBJECT_ALIASES: dict[str, str] = {
    "math": "math", "mathematics": "math", "数学": "math",
    "physics": "physics", "物理": "physics",
    "chemistry": "chemistry", "chem": "chemistry", "化学": "chemistry",
    "biology": "biology", "bio": "biology", "生物": "biology",
    "geography": "geography", "geo": "geography", "地理": "geography",
    "history": "history", "历史": "history",
    "chinese": "chinese", "语文": "chinese",
    "english": "english", "英语": "english",
    "politics": "politics", "politics_civics": "politics", "政治": "politics",
    "道德与法治": "politics",
    "other": "general", "general": "general", "": "general",
}

SUBJECT_LABELS: dict[str, str] = {
    "math": "数学",
    "physics": "物理",
    "chemistry": "化学",
    "biology": "生物",
    "geography": "地理",
    "history": "历史",
    "chinese": "语文",
    "english": "英语",
    "politics": "道德与法治/政治",
    "general": "通用",
}

_BAND_LABELS = {
    "primary_low": "小学低年级",
    "primary_high": "小学中高年级",
    "junior": "初中",
    "senior_high": "高中",
}

_QUESTION_TYPE_LABELS = {
    "logic": "逻辑题",
    "map": "地图/区域题",
    "experiment": "实验探究题",
    "proof": "证明题",
    "choice": "选择题",
    "graph": "图像/识图题",
    "fill": "填空题",
    "word": "应用题",
    "calculation": "计算题",
    "concept": "概念辨析题",
    "general": "一般题",
}


def normalize_edition(value: Any) -> str:
    """Map a user/card/edition string to a canonical edition key, or ''."""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if raw in EDITION_LABELS:
        return raw
    for alias, key in _EDITION_ALIASES:
        if alias in raw:
            return key
    return ""


def detect_edition(*texts: Any) -> str:
    """Find the earliest explicit textbook-edition mention across texts."""
    for value in texts:
        text = str(value or "")
        if not text:
            continue
        lowered = text.lower()
        best_pos: int | None = None
        best_key = ""
        for alias, key in _EDITION_ALIASES:
            pos = lowered.find(alias)
            if pos >= 0 and (best_pos is None or pos < best_pos):
                best_pos = pos
                best_key = key
        if best_key:
            return best_key
    return ""


def normalize_subject(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return _SUBJECT_ALIASES.get(raw, "general")


_EXTRA_SUBJECT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "chemistry",
        (
            "制取", "氧气", "氢气", "二氧化碳", "试管", "烧杯", "酒精灯", "集气瓶",
            "试剂", "溶质", "溶剂", "酸碱", "化学", "反应",
        ),
    ),
    (
        "physics",
        (
            "受力", "电路", "电压", "电流", "电阻", "透镜", "光路", "磁场",
            "浮力", "压强", "做功", "机械功", "功率", "机械效率", "物理",
        ),
    ),
    (
        "geography",
        ("等高线", "经纬网", "地形", "气候", "洋流", "季风", "地图", "区域", "地理"),
    ),
    ("history", ("朝代", "历史", "革命", "战争", "条约", "公元前", "世纪", "史实")),
    ("biology", ("细胞", "遗传", "光合", "呼吸作用", "生态", "基因", "生物")),
    (
        "chinese",
        ("语文", "古诗", "诗歌", "文言", "散文", "作文", "修辞", "意象", "病句", "字音", "赏析"),
    ),
    ("english", ("英语", "grammar", "sentence", "tense", "clause", "完形", "单词")),
    ("politics", ("政治", "道德与法治", "时政", "法治", "民主", "政策", "宪法")),
)


def _infer_subject(question_text: str, subject_hint: str = "", card: dict[str, Any] | None = None) -> str:
    explicit = normalize_subject(subject_hint)
    if explicit != "general":
        return explicit
    # 题面本身的学科信号优先于知识卡：知识库目前没有地理/历史卡，
    # 一道地理题可能因 bigram 擦边命中生物卡，不能因此改判成生物。
    try:
        from deeptutor.agents.video_lesson.meta import infer_subject

        inferred = normalize_subject(infer_subject(question_text))
        if inferred != "general":
            return inferred
    except Exception:  # noqa: BLE001 — inference failure stays general
        pass
    text = str(question_text or "").lower()
    # Avoid matching pH inside English words like photograph, or 功 in 成功.
    if re.search(r"(?<![a-z])ph(?![a-z])", text):
        return "chemistry"
    best = "general"
    best_score = 0
    for subject, words in _EXTRA_SUBJECT_KEYWORDS:
        score = sum(1 for word in words if word.lower() in text)
        if score > best_score:
            best, best_score = subject, score
    if best_score > 0:
        return best
    if isinstance(card, dict):
        from_card = normalize_subject(card.get("subject"))
        if from_card != "general":
            return from_card
    return "general"


def resolve_subject(
    question_text: str, subject_hint: str = "", card: dict[str, Any] | None = None
) -> str:
    """Public subject resolver: explicit hint → question signals → knowledge card.

    Returns a canonical subject id (``math``/``physics``/…) or ``"general"``.
    """
    return _infer_subject(question_text, subject_hint=subject_hint, card=card)


#: 学段语域（英文侧；中文侧复用 capabilities/k12_tutor/prompts.py 的 BAND_REGISTER，
#: 保证 deep_solve 与普通聊天对同一学段给出同一套句长/词汇/比喻约束）。
_BAND_REGISTER_EN: dict[str, tuple[str, ...]] = {
    "primary_low": (
        "Short sentences (about 15 words or fewer); one idea at a time.",
        "Use everyday objects as analogies (candies, toys, small animals).",
        "Use a warm togetherness tone; avoid technical terms.",
    ),
    "primary_high": (
        "Sentences under about 25 words; at most 3 sentences per paragraph.",
        "Textbook words are fine, but explain them once the first time.",
        "Say the idea of the picture out loud (e.g. draw candies in a row).",
    ),
    "junior": (
        "Sentences under about 35 words; technical terms are allowed but add a plain-language gloss.",
        "Guide the student to set up the relationship instead of doing it for them.",
        "Label each solving step with the rule or theorem it uses.",
    ),
    "senior_high": (
        "Sentences under about 40 words; full subject notation and terminology are allowed.",
        "Guide the student to build the model (function/equation/geometry relation) first.",
        "Give a reason for every step and encourage checking the result.",
    ),
}

_BAND_LABELS_EN = {
    "primary_low": "primary grades 1-2",
    "primary_high": "primary grades 3-6",
    "junior": "junior high",
    "senior_high": "senior high",
}


def band_register_guidance(band: str, *, language: str = "zh") -> str:
    """Return the grade-band register block (empty when the band is unknown)."""
    key = str(band or "").strip().lower()
    if key not in _BAND_REGISTER_EN:
        return ""
    zh = not str(language or "").strip().lower().startswith("en")
    if zh:
        try:
            from deeptutor.capabilities.k12_tutor.prompts import BAND_REGISTER

            lines = BAND_REGISTER[key]
        except Exception:  # noqa: BLE001 — 学段语域缺失不能挡讲题
            return ""
        return "【学段语域】\n" + "\n".join(f"- {line}" for line in lines)
    lines_en = _BAND_REGISTER_EN[key]
    return "[Grade-band register]\n" + "\n".join(f"- {line}" for line in lines_en)


def band_label(band: str, *, language: str = "zh") -> str:
    key = str(band or "").strip().lower()
    if not key:
        return "unspecified" if str(language or "").lower().startswith("en") else "未指定"
    if str(language or "").strip().lower().startswith("en"):
        return _BAND_LABELS_EN.get(key, key)
    return _BAND_LABELS.get(key, key)


def _profile_edition(child_id: str) -> str:
    if not child_id:
        return ""
    try:
        from deeptutor.services import profiles

        profile = profiles.get(profiles.resolve(child_id)) or {}
        return normalize_edition(profile.get("textbook_edition"))
    except Exception:  # noqa: BLE001
        return ""


def _grade_band_from_hints(overrides: dict[str, Any] | None, grade_band: str) -> str:
    valid = ("primary_low", "primary_high", "junior", "senior_high")
    explicit = str(grade_band or "").strip().lower()
    if explicit in valid:
        return explicit
    try:
        from deeptutor.services.knowledge_cards.runtime_context import grade_band_from

        resolved = str(grade_band_from(overrides) or "").strip().lower()
        return resolved if resolved in valid else ""
    except Exception:  # noqa: BLE001
        return ""


# ── 策略数据结构 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TeachingPolicy:
    subject: str
    question_type: str
    grade_band: str
    textbook_edition: str
    edition_source: str
    strategy_key: str
    strategy_label: str
    strategy_guidance: str
    visual_primary: str | None
    visual_candidates: tuple[str, ...]
    image_mode: str  # "allowed" | "disabled"
    image_kinds: tuple[str, ...]  # subset of ("illustration", "labeled")
    image_max: int
    image_reason: str
    unit_guidance: str = ""

    @property
    def subject_label(self) -> str:
        return SUBJECT_LABELS.get(self.subject, self.subject)

    @property
    def question_type_label(self) -> str:
        return _QUESTION_TYPE_LABELS.get(self.question_type, "一般题")

    @property
    def edition_label(self) -> str:
        return EDITION_LABELS.get(self.textbook_edition, "未指定")

    @property
    def grade_band_label(self) -> str:
        return _BAND_LABELS.get(self.grade_band, self.grade_band or "未指定")

    @property
    def image_allowed(self) -> bool:
        return self.image_mode == "allowed" and bool(self.image_kinds) and self.image_max > 0


# ── 视频课件动画策略 ────────────────────────────────────────────────────────


def _video_strategy(
    subject: str,
    question_type: str,
    route_id: str | None,
    question: str,
    grade_band: str = "",
) -> tuple[str, str, str]:
    """Return (key, 中文标签, guidance) for video/visual teaching generation."""
    rid = route_id or ""
    band = str(grade_band or "").strip().lower()

    if subject == "math":
        # 小学算术的教法与中学完全不同：先按数位/竖式/凑整讲，不能用
        # 中学的“符号等价变形”套话，也不能把 56+78 做成整节代数推演。
        if rid == "fraction-bars":
            return ("fraction_comparison", "等长分数条",
                    "画两条等长线段表示同样大的整体，按原分母等分并涂色。再通分比较涂色长度，不能用竖式。视频用同刻度数轴或线段图。")
        if band in {"primary_low", "primary_high"} and rid == "column-arithmetic":
            if band == "primary_low":
                return (
                    "primary_column_low",
                    "小学低年级数位竖式",
                    "用 column-arithmetic 竖式按数位对齐逐步演示：先对齐个位十位，个位相加满十要进位（写几进一），"
                    "十位相加时把进上来的 1 算进去，最后读写结果；配 flow/card 用短句说出每一步，"
                    "不用字母、方程或“等价变形”等术语；最多再配数轴/数位表辅助。",
                )
            return (
                "primary_column_high",
                "小学中高年级竖式与估算",
                "用 column-arithmetic 竖式展示数位与进位/退位，再用 flow 补充凑整或估算（如先估再算、"
                "把加数看成整十数再调回）；每幕只推进一步，不用代数符号。",
            )
        if band in {"primary_low", "primary_high"} and question_type in {"calculation", "word", "fill", "choice", "general"} and rid in {None, "", "formula", "number-line", "table", "bar"}:
            if question_type == "word" or rid == "bar":
                return (
                    "primary_word_bar",
                    "小学应用题线段图",
                    "先用 bar 线段图标出已知量与所求量的关系，再列算式；每拍只动一处标注，"
                    "讲解用短句，不用方程和字母；计算可用竖式分步。",
                )
            return (
                "primary_arithmetic",
                "小学算术分步",
                "先对齐数位（个位对个位、十位对十位），按“个位→进位→十位”的顺序分步算；"
                "每步用一句短话说清满十进一/不够减借一，最后用估算或逆运算检查；不用方程和字母。",
            )
        if rid == "geometry":
            return (
                "geometry_construction",
                "几何作图推理",
                "每幕围绕一个几何图锚点：先用 geometry 画已知条件，再按分镜逐步加辅助线、角/等长/垂直标记；关键证明步用 formula 与 geometry 配合，focus 指到具体点/线段/角；不要让整幕只剩文字公式。",
            )
        if rid in {"scene3d", "views3d"}:
            return (
                "spatial_3d",
                "立体/三视图空间演示",
                "用 solid（或三视图专用表达）展示空间结构，逐步点亮棱、面、目标线段；坐标与折叠关系要能从同一视角验证；空间向量题可在图上标注向量方向。",
            )
        if rid == "function-lab":
            return (
                "function_parameter_lab",
                "函数参数实验室",
                "用 function-lab 让学生拖动参数观察图像变化：先固定其他参数，再每次只改一个参数，对照公式、图像特征（振幅/周期/相位/交点）和数值读数，最后归纳规律；不要用静态截图代替。",
            )
        if rid == "plot":
            return (
                "function_graph",
                "函数图像变换",
                "用 plot 的采样点画曲线，先给坐标轴和关键点，再逐拍添加第二条曲线/平移/交点/单调性标注；公式只作为图像结论的注释。",
            )
        if rid == "bar":
            return (
                "bar_model",
                "线段图建模",
                "用 bar 线段图表示数量关系：先画基准量，再按拍标出倍数/差量/未知段，最后把算式对应回线段；不要用文字卡片复述题意。",
            )
        if rid == "number-line":
            return (
                "number_line",
                "数轴直观",
                "用 numberline 展示点的位置/移动/区间，逐拍标出方向、距离和解集；绝对值/不等式题必须把范围画出来。",
            )
        if rid == "tree":
            return (
                "probability_tree",
                "概率树分步",
                "用 tree 逐层展开试验阶段和分支概率，最后只在叶节点写结果；讲到每一步时展开对应分支。",
            )
        if rid in {"venn", "table"}:
            return (
                "set_logic",
                "集合/逻辑矩阵",
                "用 venn 或 table 组织条件与分类；逐拍填入元素/区域/真值，最后归纳关系，不要用文字堆叠。",
            )
        if question_type == "word":
            return (
                "concrete_word_problem",
                "应用题情境建模",
                "先用一个具体生活情境/线段图或示意图建立数量关系，再回到算式；解题步骤要与图中的量一一对应。",
            )
        if rid == "formula" or question_type in {"proof", "logic", "calculation"}:
            return (
                "stepwise_symbolic",
                "分步推演",
                "以公式步骤/条件表为主，每拍只推进一个等价变形或推理，配合表格/数轴/几何图解释关键依据；结论最后出现。",
            )
        return (
            "math_visual_steps",
            "数学可视化步骤",
            "每幕至少一个图形锚点（数轴/函数图像/几何/表格/线段图），先具体后符号；关键变化用 focus 指向图元。",
        )

    if subject == "physics":
        if rid == "mechanics":
            return (
                "projectile_motion",
                "抛体运动实验",
                "用 mechanics 抛体实验室呈现：先给 v0/角度/高度/重力，再按时间播放轨迹并标出 vx、vy、最高点和落点；抛体轨迹必须由同一组运动学参数计算，不手绘轨迹。",
            )
        if rid == "force":
            return (
                "force_analysis",
                "受力图分析",
                "用 force 画受力图：先画物体与接触面，再按拍逐根加力箭头（方向用语义方向，长度按同一物理单位）；平衡/斜面题突出分解与对应方程。",
            )
        if rid == "circuit":
            return (
                "circuit_analysis",
                "电路图分析",
                "用 circuit 画完整回路：逐拍点亮电源、开关、电阻/电表，标出串并联与所求量；电流/电压关系用图上位置解释，再给计算。",
            )
        if rid == "magnetism":
            return (
                "magnetism_model",
                "磁场与电磁感应",
                "用磁场/磁感线/切割磁感线图景讲清方向与因果：先标磁场方向或磁极，再按右手定则/楞次定律判断电流方向，最后用 E=BLv 或 E=N·ΔΦ/Δt 计算；每拍只改变一个物理量。",
            )
        if rid == "optics":
            return (
                "optics_rays",
                "光路作图",
                "用 optics 只给物理量，让渲染器画入射/反射/折射/成像光线；按拍先给已知物距焦距，再显示光线与像，最终回扣规律。",
            )
        if rid == "plot" or question_type == "graph":
            return (
                "motion_graph",
                "运动图像分析",
                "用 plot 画 v-t/x-t 等图像，逐拍标出斜率/面积/交点对应的物理量；图与运动过程一一对应。",
            )
        if question_type == "experiment" or rid == "labeled":
            return (
                "experiment_setup",
                "实验装置与探究",
                "用 labeled 画实验装置与测量点，配合 chart/plot 呈现数据；按实验顺序逐拍推进，并明确控制变量。",
            )
        return (
            "physics_model",
            "物理过程建模",
            "每幕一个物理图景（受力/电路/光路/图像/装置），先画条件再列式；公式、单位和图中的量必须同名一致。",
        )

    if subject == "chemistry":
        if rid == "molecule":
            return (
                "molecule_structure",
                "分子空间结构",
                "用 molecule 3Dmol 展示分子/晶体空间结构，先整体旋转看构型，再逐拍突出键角/键长/成键原子；不编造键长键角，不把方程式题画成分解模型。",
            )
        if rid == "chem-eq":
            return (
                "equation_balance",
                "化学方程式与配平",
                "用 chemEq 展示反应物/生成物/条件，按拍配平系数并用粒子图解释原子守恒；不要只把方程式印在文字卡上。",
            )
        if rid == "particle":
            return (
                "particle_model",
                "微观粒子模型",
                "用 particle 画原子/离子/分子或键的断裂与形成，逐拍说明电子/电荷/旧键新键变化；粒子图是主角，文字只做注释。",
            )
        if rid == "table":
            return (
                "periodic_data",
                "周期表/电子排布数据",
                "用 table 组织元素位置、价层电子排布、周期/族信息，按拍对比与归纳；不要把周期表题画成分子结构图。",
            )
        if question_type == "experiment" or rid == "labeled":
            return (
                "apparatus_flow",
                "实验装置与流程",
                "装置结构用 labeled（可用底图+矢量标注），操作步骤用 flow/mermaid；逐拍说明装置作用、试剂与现象。",
            )
        return (
            "reaction_process",
            "化学反应过程",
            "按反应物→条件→生成物→现象的顺序推进，优先用 chemEq/particle/labeled；宏观现象与微观解释分开呈现。",
        )

    if subject == "biology":
        if rid == "molecule":
            return (
                "biomolecule_structure",
                "生物大分子结构",
                "用 molecule 3Dmol 展示 DNA/蛋白质等大分子结构，先整体观察再聚焦功能区域或碱基配对；结构数据必须来自可靠来源。",
            )
        if rid == "pedigree":
            return (
                "pedigree_reasoning",
                "遗传系谱推理",
                "用 pedigree 逐步标注个体表型/基因型；按拍圈出关键个体和亲子关系，推导遗传方式时用 focus 指人，不用文字替代系谱。",
            )
        if rid in {"plot", "chartjs"}:
            return (
                "biology_curve",
                "生物曲线/数据分析",
                "用 plot/chart 画实验曲线或数据图，逐拍标出关键点（光补偿点、最适温度等）与对应生物学含义。",
            )
        if question_type == "experiment" or rid == "labeled":
            return (
                "structure_anatomy",
                "结构标注与实验",
                "用 labeled（base 底图 + 矢量引线标签）展示细胞/器官/实验装置，逐拍指向结构并说明功能；关系必须精确的系谱/曲线另用对应图元。",
            )
        return (
            "biology_process",
            "生物过程/结构",
            "每幕用图形锚点（labeled 结构、flow 过程、plot 曲线、pedigree 系谱）；先看结构/现象，再讲机制和结论。",
        )

    if subject == "geography":
        if question_type == "map" or rid == "geo-map":
            return (
                "map_region",
                "地图/区域定位",
                "地图题必须用真实轮廓/经纬网资料（chinaMap、坐标示意图或数据图），不手编地理轮廓；按题面条件逐步定位、比较、归纳。",
            )
        if rid in {"plot", "chartjs"} or question_type == "graph":
            return (
                "climate_chart",
                "气候/统计图表",
                "用 plot/chart 画气温降水、人口产业等数据图，逐拍读图—比较—归纳成因；结论必须由数据支撑。",
            )
        return (
            "landform_process",
            "地理过程示意",
            "用示意图/流程表达地理要素关系与形成过程；地图与数据图必须用确定性图元或真实数据，图片只作非精确景观辅助。",
        )

    if subject == "history":
        if rid == "timeline":
            return (
                "timeline_narrative",
                "历史时间轴讲解",
                "用 timeline 按年代顺序呈现事件/朝代/阶段，逐拍高亮当前事件，仅在有证据时解释因果；年份必须来自可靠资料，不编造事件或时间。",
            )
        return (
            "history_timeline",
            "时间线与因果链",
            "用 timeline/chinaMap/flow 组织年代、地点与因果链；按时间顺序逐拍推进，史实与结论分开，不编造事件。",
        )

    if subject == "chinese":
        return (
            "language_analysis",
            "文本结构分析",
            "用 table/tree/flow 梳理论证、结构、手法与文言对照；逐拍引用原文片段，不做与文本无关的装饰图。",
        )

    if subject == "english":
        if rid in {"tree", "table"} or question_type in {"fill", "logic"}:
            return (
                "language_structure",
                "语言结构/对照",
                "用 tree 表示句法层级、用 table 做词形/时态/搭配对照；学习材料保留英文原文，讲解用当前教学语言。",
            )
        return (
            "language_context",
            "语境理解",
            "用短对话/情境图或表格呈现语境，再逐拍分析语法/语义；不要把语法规则写成孤立口号。",
        )

    if subject == "politics":
        return (
            "concept_relations",
            "概念关系与传导",
            "用 venn/tree/flow 表达概念包含、制度层级与政策传导，用 chart 呈现时政数据；逐拍建立关系而非堆定义。",
        )

    return (
        "general_visual_steps",
        "通用可视化步骤",
        "每幕至少一个图形锚点；先理解—再展开—最后总结，关键步骤用 figure + focus 指到具体元素。",
    )


# ── 图片模型策略 ────────────────────────────────────────────────────────────


def _image_policy(
    subject: str,
    question_type: str,
    route_id: str | None,
    question: str,
    grade_band: str = "",
) -> tuple[str, tuple[str, ...], int, str]:
    """Return (mode, allowed_block_kinds, max_images, reason)."""
    _ = grade_band
    rid = route_id or ""
    text = str(question or "")
    exact_routes = {
        "geometry", "scene3d", "views3d", "force", "circuit", "optics",
        "plot", "chem-eq", "particle", "pedigree", "venn", "table",
        "number-line", "tree", "bar", "chartjs", "formula", "geogebra",
        "column-arithmetic", "geo-map", "magnetism", "mechanics",
        "molecule", "timeline", "function-lab",
    }
    if subject == "math":
        if question_type == "word" or any(word in text for word in ("情境", "生活", "故事", "实际")):
            return (
                "allowed", ("illustration",), 1,
                "数学应用题/情境题允许 1 张无文字情境插图辅助建立直觉；线段图/函数图/几何仍用矢量图元。",
            )
        if rid in exact_routes or question_type in {"proof", "logic", "calculation", "graph", "choice", "fill", "general"}:
            return ("disabled", (), 0, "数学精确关系（几何/函数/公式/逻辑）必须由确定性矢量图元承担，图片模型不介入。")
        return ("disabled", (), 0, "数学课以确定性矢量图元为主，图片模型不介入。")

    if subject == "physics":
        if question_type == "experiment" or rid == "labeled":
            return (
                "allowed", ("labeled", "illustration"), 1,
                "物理实验装置/实物结构允许 1 张底图（优先 labeled + 矢量标注）；受力/电路/光路/图像题禁止图片模型。",
            )
        if question_type == "word":
            return ("allowed", ("illustration",), 1, "物理情境题可 1 张无文字插图；受力与过程示意仍用 force/plot/flow 矢量图元。")
        if rid in exact_routes:
            return ("disabled", (), 0, "物理受力图、电路图、光路图、运动图像必须用确定性图元，禁止图片模型替代。")
        return ("disabled", (), 0, "物理课以确定性示意图为主；如题面确需实验装置改用 labeled 底图策略。")

    if subject == "chemistry":
        if question_type == "experiment" or rid == "labeled":
            return (
                "allowed", ("labeled", "illustration"), 1,
                "化学实验装置/实物结构允许 1 张底图（优先 labeled + 矢量标注）；方程式/粒子/周期表题禁止图片模型。",
            )
        if rid in {"chem-eq", "particle", "molecule", "table", "venn", "plot", "chartjs"}:
            return ("disabled", (), 0, "化学方程式、微观粒子、周期表数据必须用 chemEq/particle/table，图片模型不介入。")
        if question_type == "word":
            return ("allowed", ("illustration",), 1, "化学情境题最多 1 张无文字插图；反应与粒子仍用矢量图元。")
        return ("allowed", ("labeled",), 1, "化学结构/装置题最多 1 张 labeled 底图；方程式与粒子仍用确定性图元。")

    if subject == "biology":
        if rid in {"pedigree", "plot", "chartjs", "tree", "venn"}:
            return ("disabled", (), 0, "遗传系谱、实验曲线、集合分类必须用确定性图元，图片模型不介入。")
        if question_type == "experiment" or rid == "labeled" or question_type in {"concept", "general", "word", "choice"}:
            return (
                "allowed", ("labeled", "illustration"), 2,
                "生物细胞/器官/组织/实验装置允许最多 2 张图片底图；优先 labeled + 矢量引线标注，系谱/曲线仍用矢量图元。",
            )
        return ("allowed", ("labeled",), 1, "生物结构题允许 1 张 labeled 底图；精确关系图不用图片模型。")

    if subject == "geography":
        if question_type == "map" or rid in {"chartjs", "plot", "venn"} or any(
            word in text for word in ("地图", "经纬网", "等高线", "地形剖面", "行政区", "政区")
        ):
            return ("disabled", (), 0, "地理地图/经纬网/等高线必须使用真实轮廓或确定性数据图，禁止图片模型编造地图与边界。")
        return ("allowed", ("illustration",), 1, "地貌景观/地理过程可最多 1 张无文字插图；地图与数据图禁止图片模型。")

    if subject == "history":
        if any(word in text for word in ("地图", "疆域", "政区", "边界")):
            return ("disabled", (), 0, "历史地图/疆域/边界必须用真实资料或确定性示意，不用图片模型生成。")
        return ("allowed", ("illustration",), 1, "历史场景/文物/服饰可最多 1 张无文字插图；时间轴/路线/因果链仍用 timeline/chinaMap/flow。")

    if subject == "chinese":
        if any(word in text for word in ("病句", "错别字", "字音", "字形", "成语", "语法", "标点")):
            return ("disabled", (), 0, "语文语言文字运用/语法题以文本分析为主，不需要图片模型。")
        return ("allowed", ("illustration",), 1, "语文诗歌意象/散文场景可最多 1 张无文字插图；文本分析仍用 table/tree/flow。")

    if subject == "english":
        if rid in {"tree", "table"} or question_type in {"fill", "logic"} or any(
            word in text.lower() for word in ("grammar", "tense", "sentence", "语法", "时态", "从句", "词形", "搭配", "完形")
        ):
            return ("disabled", (), 0, "英语语法/句法/词形题以 tree/table 文本对照为主，图片模型不介入。")
        return ("allowed", ("illustration",), 1, "英语语境/词汇题可最多 1 张无文字情境插图；句法结构仍用 tree/table。")

    if subject == "politics":
        if rid in {"chartjs", "plot", "venn", "tree"} or question_type == "map":
            return ("disabled", (), 0, "政治数据图/概念关系用 chart/venn/tree 确定性图元，图片模型不介入。")
        return ("allowed", ("illustration",), 1, "政治/时事情境可最多 1 张无文字插图；概念关系与数据仍用矢量图元。")

    return ("allowed", ("illustration",), 1, "非精确场景最多 1 张无文字插图；精确关系图优先确定性矢量图元。")


# ── 构建与提示 ──────────────────────────────────────────────────────────────


def build_teaching_policy(
    question_text: str,
    *,
    subject_hint: str = "",
    grade_band: str = "",
    edition_hint: str = "",
    card: dict[str, Any] | None = None,
    overrides: dict[str, Any] | None = None,
    language: str = "zh",
) -> TeachingPolicy:
    """Build the complete policy from question + optional profile/card context."""
    text = str(question_text or "").strip()
    overrides = overrides if isinstance(overrides, dict) else {}
    if not grade_band:
        grade_band = _grade_band_from_hints(overrides, grade_band)
    card = card if isinstance(card, dict) else None
    if card is None and text:
        try:
            from deeptutor.services.knowledge_cards.runtime_context import card_for_question

            matched = card_for_question(text, grade_band=grade_band)
            if isinstance(matched, dict):
                card = matched
        except Exception:  # noqa: BLE001 — card lookup is optional
            card = None
    child_id = str(overrides.get("child_id") or "")
    if not subject_hint and overrides.get("subject"):
        subject_hint = str(overrides.get("subject") or "")
    if not edition_hint and isinstance(overrides, dict):
        edition_hint = str(overrides.get("textbook_edition") or "")

    from .unit_conversion import unit_guidance
    from .rate_problems import rate_guidance
    conversion = unit_guidance(text) or rate_guidance(text)
    subject = _infer_subject(text, subject_hint=subject_hint, card=card)
    if conversion and subject == "general" and not subject_hint:
        subject = "math"

    edition = ""
    edition_source = ""
    if (found := detect_edition(text)):
        edition, edition_source = found, "question"
    elif (found := normalize_edition(edition_hint)):
        edition, edition_source = found, "overrides"
    elif (found := normalize_edition(_profile_edition(child_id))):
        edition, edition_source = found, "profile"
    elif card:
        found = detect_edition(
            card.get("textbook_edition"),
            card.get("edition"),
            card.get("source"),
        )
        if found:
            edition, edition_source = found, "knowledge_card"

    route = None
    try:
        from deeptutor.agents.visualize.auto_route import analyze_question_route

        route = analyze_question_route(
            text, subject=subject, grade_band=str(grade_band or "")
        )
        question_type = route.question_type
        visual_primary = route.visualizer
        visual_candidates = route.candidates
    except Exception:  # noqa: BLE001 — routing failure must not block policy
        question_type = "general"
        visual_primary = None
        visual_candidates = ()

    strategy_key, strategy_label, strategy_guidance = _video_strategy(
        subject, question_type, visual_primary, text, grade_band=str(grade_band or "")
    )
    image_mode, image_kinds, image_max, image_reason = _image_policy(
        subject, question_type, visual_primary, text, grade_band=str(grade_band or "")
    )
    return TeachingPolicy(
        unit_guidance=conversion,
        subject=subject,
        question_type=question_type,
        grade_band=str(grade_band or ""),
        textbook_edition=edition,
        edition_source=edition_source,
        strategy_key=strategy_key,
        strategy_label=strategy_label,
        strategy_guidance=strategy_guidance,
        visual_primary=visual_primary,
        visual_candidates=visual_candidates,
        image_mode=image_mode,
        image_kinds=image_kinds,
        image_max=image_max,
        image_reason=image_reason,
    )


def _edition_guidance(policy: TeachingPolicy, *, language: str = "zh") -> str:
    zh = not str(language or "").strip().lower().startswith("en")
    if zh:
        if policy.textbook_edition:
            source_label = {
                "question": "题面指定",
                "profile": "学习档案设置",
                "overrides": "本次请求指定",
                "knowledge_card": "内置知识卡来源",
            }.get(policy.edition_source, "上下文")
            return (
                f"教材口径：当前按「{policy.edition_label}」（来源：{source_label}）的章节顺序、"
                "术语与符号口径讲解。版本差异只能来自知识卡、用户教材库或题面；"
                "如果这些资料与指定版本不一致或无法确认差异，先说明按通用课标口径讲，"
                "不得凭记忆编造版本差异或教材原文。"
            )
        return (
            "教材口径：未指定具体教材版本；默认按国家课程标准与内置知识卡（以人教版目录为主）的通用口径，"
            "不臆造人教版/苏教版等版本差异；若题面或用户上传教材明确提到版本，以该版本为准。"
        )
    if policy.textbook_edition:
        return (
            f"Textbook edition: follow the chapter order, terminology and notation of "
            f"{policy.edition_label}. Only state edition differences supported by the knowledge card, "
            "the user's textbook library or the question; never invent differences or textbook quotes."
        )
    return (
        "Textbook edition: unspecified. Use the national curriculum and built-in knowledge cards "
        "(mainly PEP-aligned) as the default; do not invent edition differences unless the question "
        "or uploaded textbook establishes one."
    )


def edition_guidance(policy: TeachingPolicy, *, language: str = "zh") -> str:
    """Public alias for the textbook-edition line used by solve playbooks."""
    return _edition_guidance(policy, language=language)


def grade_visual_guidance(policy: TeachingPolicy, *, language: str = "zh") -> str:
    """Concrete visual vocabulary for the learner's grade band.

    Grade band already travels in TeachingPolicy, but without an explicit mapping
    the visual prompt defaults to high-school notation. This guidance tells both
    visualize and video generators what kind of pictures/symbols fit the band.
    """
    zh = not str(language or "").strip().lower().startswith("en")
    band = (policy.grade_band or "").strip().lower()
    subject = policy.subject
    if zh:
        by_band = {
            "primary_low": (
                "小学低年级：用实物图、小棒/数位表、竖式、数轴、线段图、简单形状、表格和少量大标签；"
                "加减法进位/退位一律用对齐数位的竖式（column-arithmetic）或数位表，"
                "一次只演示一个变化，不要引入向量、方程、复杂公式推导或高中符号。"
            ),
            "primary_high": (
                "小学中高年级：先用情境图/线段图/表格建立数量关系，再引入简单符号；"
                "计算题可用对齐数位的竖式（column-arithmetic），配合凑整/估算检查；"
                "每一步只让图中一处发生变化，避免整屏文字，不用代数方程。"
            ),
            "junior": (
                "初中：用平面几何、函数图像、受力图、电路图、实验装置图、流程图等"
                "课标内图形语言；符号与术语保持初中口径，突出读图—建模—求解。"
            ),
            "senior_high": (
                "高中：可使用空间几何/3D、坐标系、向量、导数图像、实验曲线、微观粒子图；"
                "强调条件标注、推导链、多情形对照和结果检验。"
            ),
        }
        band_text = by_band.get(
            band,
            "学段未指定：优先用通用直观图（数轴/表格/流程/示意图），不要默认跳到高中抽象符号。",
        )
        subject_text = {
            "math": "数学画面以精确图形/坐标系/公式步骤为主，文字只做短注释。",
            "physics": "物理画面优先受力图/电路图/光路图/运动图像/实验装置，单位与图中量名一致。",
            "chemistry": "化学画面优先实验装置、化学方程式、微观粒子与数据表，宏观现象与微观解释分层。",
            "biology": "生物画面优先结构标注、系谱、过程流程与实验曲线，结构与功能对应。结构特写单幕只放一个 labeled，每拍旁白只点名一个部件，沿用 label 原词并讲清功能。最后一拍可比较易混结构。",
            "geography": "地理画面优先真实轮廓/经纬网/数据图与过程示意，不手编地图边界。",
        }.get(subject, "按学科惯用图形表达关系；能画图就不堆文字。")
        return f"- 学段画面适配：{band_text} {subject_text}"
    by_band = {
        "primary_low": (
            "Primary lower grades: use concrete objects, place-value tables, aligned column arithmetic "
            "(column-arithmetic), number lines, bar models, simple shapes, tables and a few large labels; "
            "change one thing at a time and avoid vectors, equations, heavy algebra or high-school notation."
        ),
        "primary_high": (
            "Primary upper grades: start with a concrete situation, bar model or table, then introduce "
            "simple symbols; column arithmetic (column-arithmetic) with rounding/estimation checks is "
            "welcome for calculations; one visible change per step, not a wall of text."
        ),
        "junior": (
            "Junior high: use plane geometry, function graphs, force diagrams, circuits, apparatus "
            "and process flows at junior-high notation level; emphasize reading the figure, modeling "
            "and solving."
        ),
        "senior_high": (
            "Senior high: 3D/spatial geometry, coordinates, vectors, derivative curves, experiment "
            "graphs and particle diagrams are allowed; emphasize labels, derivation chains, case "
            "comparison and checking the result."
        ),
    }
    band_text = by_band.get(
        band,
        "Grade band unspecified: start from universal visual anchors (number line, table, flow, "
        "simple diagram) instead of defaulting to high-school abstraction.",
    )
    subject_text = {
        "math": "Math visuals rely on exact figures/coordinates/step formulas with short labels.",
        "physics": "Physics visuals prefer force/circuit/optics/motion graphs/apparatus with consistent units.",
        "chemistry": "Chemistry visuals prefer apparatus, equations, particles and data tables; separate macro and micro.",
        "biology": "Biology visuals prefer labeled structures, pedigrees, process flows and experiment curves.",
        "geography": "Geography visuals prefer real outlines/coordinates/data charts and process diagrams; never invent map borders.",
    }.get(subject, "Use the subject's conventional visual language; prefer a figure over text.")
    return f"- Grade-band visual adaptation: {band_text} {subject_text}"


def policy_prompt_block(
    policy: TeachingPolicy, *, mode: str = "video", language: str = "zh"
) -> str:
    """Compact prompt block injected into visualize / video_lesson generation."""
    zh = not str(language or "").strip().lower().startswith("en")
    if zh:
        lines = [
            "【教学方法与资源策略（系统自动判定，须遵守）】",
            f"- 学科：{policy.subject_label}；题型：{policy.question_type_label}；"
            f"学段：{policy.grade_band_label}；教材版本：{policy.edition_label}",
        ]
        register = band_register_guidance(policy.grade_band, language=language)
        if register:
            lines.append(register)
        lines.append(grade_visual_guidance(policy, language=language))
        lines.append("若附原题图，先核对转写的正负号、指数、对数底数及分母；以清晰原图为准。无法辨认时先请学生确认，不猜数值。")
        if policy.unit_guidance:
            lines.append(policy.unit_guidance)
        if policy.subject == "math" and mode == "video":
            lines.append('三角形变换独占一幕 geometry，三点三实边、无角标无边标。motion 示例 {"kind":"scale","vertices":["A","B","C"],"factor":2}。相似缩放 factor 必填 0.1 至 5，边长比 k，面积比 k²。rotate 用 degrees 指定逆时针正角、顺时针负角，范围 ±360，默认90。二者可指定 center:[x,y]，默认首点。translate 用 vector:[dx,dy]，默认从首点到第二点。reflect 沿前两点所在直线翻折。中心和向量须与图中数学坐标同尺度，y 向上，不得臆造条件。')
            lines.append("全等或相似三角形用 geometry 单图逐对对照。连接辅助线单独一拍，明确端点。每拍用大写字母点名一对已画出的边，如“AB 对应 DE”，顶点顺序遵循题设，先说明依据再得出等长或成比例结论。不要从示意图量取证明条件。")
            lines.append("比较两个一次函数时同幕使用一个 plot，两条 series 各写准确 expression，坐标范围覆盖题目允许的交点。先让学生预测，再读交点横纵坐标，代回两式验证并解释单位。平行或重合时不编造唯一交点。")
        if policy.subject == "history" and mode in ("visual", "video"):
            lines.append("先按材料逐项高亮事件，用无箭头时间轴表示先后。先后不能证明因果。若讨论因果，先暂停提问，再并列展示支持证据与其他可能解释。缺少机制证据时不画因果箭头，不补造日期。题面有两个以上明确年份时优先用 timeline，公元前年份填负数，不用公元0年。事件标签简短，逐句复用标签，密集年代拆幕。")
        if mode == "video":
            lines.append(
                f"- 动画生成逻辑：{policy.strategy_label} —— {policy.strategy_guidance}"
            )
            lines.append(
                "- 图表分镜：比较不同类别的数值用柱状图，连续变化用折线图，按年代梳理用时间轴，"
                "操作顺序用流程图，逐项对照属性用表格。单幕优先一个主图，旁白按图中顺序逐句点名"
                "类别、行首、事件或步骤，沿用原词。没有可靠数据时不要编造数值。"
            )
            lines.append(
                "- 分镜：对照实验先固定基准，再只改变一个变量，保持坐标、颜色和比例一致。"
                "若有易错点，先让学生预测，下一幕再用图形变化和数据验证，不要在提问幕提前给答案。"
            )
            lines.append("- 图表标签与每组数据逐项对齐，旁白读数要与同一幕的标签、数值和单位一致。每个结论指出画面中可以核对的证据。")
            if policy.image_allowed and policy.subject == "geography":
                lines.append("地貌演变先展示无字景观，再用独立流程图解释成因，不让图片模型绘制地图或精确数据。")
            if policy.image_allowed and policy.subject == "chemistry":
                lines.append("装置结构用无字底图与单独引线；实验现象和微观解释分幕呈现，粒子数量与化学式只用确定性图元。")
            if policy.image_allowed and "labeled" in policy.image_kinds and policy.subject == "biology":
                lines.append(
                    "- 结构识图优先用 labeled.base.prompt 描述单一主体、观察方向与剖面，"
                    "用 parts.where 指定部位。比较时明确相同视角，避免生成含文字的插图。"
                    "如果已有原题配图，优先沿用原图，不能生成替代题图。"
                )
            if policy.image_allowed:
                kinds = "/".join(policy.image_kinds)
                lines.append(
                    f"- 图片模型策略：允许（{policy.image_reason}）。仅允许 {kinds} 请求，"
                    f"整节最多 {policy.image_max} 张；文字标签必须用矢量层（labeled 引线），"
                    "图片 prompt 不得要求模型写字；其他精确图一律用矢量图元。"
                )
            else:
                lines.append(
                    f"- 图片模型策略：禁止（{policy.image_reason}）。不要输出 illustration 块，"
                    "也不要给 labeled 写 base.prompt；所有画面用内置矢量图元/"
                    "公式/文字完成，禁止请求图片生成。"
                )
        else:
            candidates = "、".join(policy.visual_candidates) or "svg、formula"
            primary = policy.visual_primary or "由题意在候选中选择"
            lines.append("- 先点名要观察的对象，再指出图中对应的标记与变化，最后邀请学生用图验证一个判断。静态图用编号引导阅读，不虚构可拖动控件。")
            lines.append(f"- 画图思路：{policy.strategy_label} —— {policy.strategy_guidance}")
            lines.append(f"- 推荐画图组件：{primary}；候选：{candidates}")
        lines.append("- " + _edition_guidance(policy, language=language))
        if policy.subject == "math" and policy.question_type == "logic":
            lines.append("- 补充：逻辑题按推理对象选 table/venn/mermaid/formula；不要把所有逻辑题画成流程图。")
        return "\n".join(lines)
    lines = [
        "[Teaching & resource policy (auto-determined; follow it)]",
        f"- Subject: {policy.subject}; question type: {policy.question_type}; "
        f"grade band: {policy.grade_band or 'unspecified'}; edition: {policy.edition_label}",
    ]
    register = band_register_guidance(policy.grade_band, language=language)
    if register:
        lines.append(register)
    lines.append(grade_visual_guidance(policy, language=language))
    if mode == "video":
        lines.append(f"- Animation logic: {policy.strategy_label} — {policy.strategy_guidance}")
        if policy.image_allowed:
            lines.append(
                f"- Image-model policy: allowed ({policy.image_reason}); kinds={', '.join(policy.image_kinds)}, "
                f"max {policy.image_max} per lesson; keep all labels in the vector layer."
            )
        else:
            lines.append(
                f"- Image-model policy: disabled ({policy.image_reason}); do not emit illustration blocks "
                "or labeled base.prompt; use deterministic vector blocks only."
            )
    else:
        lines.append(
            f"- Visual logic: {policy.strategy_label} — {policy.strategy_guidance}"
        )
        lines.append(
            f"- Suggested visualizer: {policy.visual_primary or 'choose from candidates'}; "
            f"candidates: {', '.join(policy.visual_candidates) or 'svg, formula'}"
        )
    lines.append("- " + _edition_guidance(policy, language=language))
    return "\n".join(lines)


def enforce_image_policy(
    spec: dict[str, Any], policy: TeachingPolicy
) -> list[dict[str, str]]:
    """Drop image-generation requests that violate the policy; return diagnostics.

    * ``illustration`` block: removed when illustration is not allowed or the
      per-lesson budget is exhausted.
    * ``labeled`` with ``base.prompt``: the generated base picture is stripped
      (the vector outline + leader labels remain); ``base.ref =
      question_figure`` is the student's own figure, not image generation, so
      it is left untouched.
    """
    if not isinstance(spec, dict) or not isinstance(spec.get("scenes"), list):
        return []
    allowed = set(policy.image_kinds) if policy.image_allowed else set()
    budget = policy.image_max if policy.image_allowed else 0
    # Reserve scarce slots for anchored science diagrams before decorative images.
    candidates = []
    for si, scene in enumerate(spec["scenes"]):
        if not isinstance(scene, dict) or not isinstance(scene.get("blocks"), list):
            continue
        for bi, block in enumerate(scene["blocks"]):
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            base = block.get("base")
            if kind == "labeled" and isinstance(base, dict) and base.get("ref") == "question_figure":
                base.pop("prompt", None)
                continue
            if kind not in allowed or kind not in ("illustration", "labeled"):
                continue
            if kind == "labeled" and not (isinstance(base, dict) and str(base.get("prompt") or "").strip()):
                continue
            priority = kind == "labeled" and policy.subject in ("biology", "geography", "chemistry") and bool(block.get("parts"))
            candidates.append((not priority, si, bi))
    selected = {(si, bi) for _, si, bi in sorted(candidates)[:budget]}
    diagnostics: list[dict[str, str]] = []
    for scene_index, scene in enumerate(spec.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        blocks = scene.get("blocks")
        if not isinstance(blocks, list):
            continue
        kept_blocks: list[Any] = []
        for block_index, block in enumerate(blocks):
            if not isinstance(block, dict):
                kept_blocks.append(block)
                continue
            kind = str(block.get("type") or "")
            path = f"scenes[{scene_index}].blocks[{block_index}]"
            if kind == "illustration":
                if "illustration" not in allowed or (scene_index, block_index) not in selected:
                    diagnostics.append(
                        {
                            "severity": "warn",
                            "code": "image-policy-blocked",
                            "path": path,
                            "message": (
                                "已按图片模型策略移除 illustration 块："
                                f"{policy.image_reason}"
                            ),
                        }
                    )
                    continue
                kept_blocks.append(block)
                continue
            if kind == "labeled":
                base = block.get("base")
                if isinstance(base, dict) and str(base.get("prompt") or "").strip():
                    if "labeled" not in allowed or (scene_index, block_index) not in selected:
                        block = dict(block)
                        block.pop("base", None)
                        diagnostics.append(
                            {
                                "severity": "warn",
                                "code": "image-policy-blocked",
                                "path": path,
                                "message": (
                                    "已按图片模型策略移除 labeled 的图片底图生成，"
                                    f"保留矢量轮廓和引线标注：{policy.image_reason}"
                                ),
                            }
                        )
                        kept_blocks.append(block)
                        continue
            kept_blocks.append(block)
        scene["blocks"] = kept_blocks
    return diagnostics


__all__ = [
    "EDITION_LABELS",
    "SUBJECT_LABELS",
    "TeachingPolicy",
    "build_teaching_policy",
    "detect_edition",
    "enforce_image_policy",
    "normalize_edition",
    "grade_visual_guidance",
    "normalize_subject",
    "policy_prompt_block",
]
