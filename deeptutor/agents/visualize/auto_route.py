"""题型 / 图形意图 → 可视化组件的自动路由。

三层判断：

1. 先识别**题型**（选择题、实验题、证明题、逻辑题、图像题、应用题、计算题…），
   题型本身不等于图形——选择题的选项可能是函数图、电路图或纯文字陈述；
2. 再识别题面里的**图形对象**（电路、受力、透镜、粒子、系谱、集合、函数图像…），
   命中强信号时直接钉死最具体的组件；
3. 没有强图形信号时保持 ``render_mode="auto"``，把题型、候选组件和选择原则
   作为路由提示交给模型，由模型在完整组件目录里按题意选择，而不是把所有未识别
   题都扔给默认 svg/mermaid。

所有规则都是确定性的、零 token；调用方也可直接使用 ``analyze_question_route``
拿到结构化路由结果用于提示注入和日志。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

# (visualizer_id, 中文标签, 关键词规则)
_AUTO_ROUTE_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    (
        # 三视图题的答案来自“三个投影之间的对应关系”，不是一个可以自由摆放的
        # 立体。手写 scene3d 没有和原图投影对齐的校验，俯视图常与原题不一致。
        "views3d",
        "三视图（单位正方体）",
        ("三视图", "俯视图", "左视图", "主视图", "正视图"),
    ),
    (
        "scene3d",
        "立体几何 3D",
        (
            "空间向量", "空间四边形", "立体几何", "空间几何", "四面体", "正方体",
            "长方体", "三棱锥", "棱锥", "棱柱", "棱台", "圆锥", "圆柱", "圆台",
            "二面角", "法向量", "外接球", "内切球", "空间直角坐标系", "异面直线",
            "共面向量", "共线向量", "三垂线", "旋转体", "空间中", "立体图形", "三维",
            "平行六面体", "球体", "球面", "球的半径", "球的体积", "球的表面积",
        ),
    ),
    (
        "geo-map",
        "地图/等高线/经纬网",
        (
            "等高线", "等高线地形图", "地形剖面", "三维地形", "立体地形",
            "地形块", "地形模型", "地形示意图", "经纬网", "经纬度",
            "等温线", "等压线", "中国地图", "中国政区", "中国疆域", "政区图",
        ),
    ),
    (
        "magnetism",
        "磁场/电磁感应",
        (
            "磁感线", "磁场", "条形磁铁", "磁铁", "通电直导线", "通电导线",
            "通电螺线管", "螺线管", "安培定则", "电磁感应", "切割磁感线",
            "楞次定律", "磁通量", "感应电动势", "自感", "互感", "磁生电",
            "电生磁", "电磁铁",
        ),
    ),
    (
        "mechanics",
        "抛体运动实验室",
        (
            "平抛运动", "平抛", "斜抛运动", "斜抛", "抛体运动", "抛体",
            "自由落体", "落地时间", "射程", "抛射",
        ),
    ),
    (
        # 力学受力分析：自建 force 渲染器用语义方向 + 物理量 + checks 校验。
        # 不用泛词“平衡”——化学平衡、生态平衡也含这两个字，会误入受力图。
        "force",
        "受力分析图",
        (
            "受力分析", "受力图", "受力", "斜面", "摩擦", "摩擦力", "静摩擦",
            "滑动摩擦", "重力", "支持力", "拉力", "推力", "浮力", "二力平衡",
            "受力平衡", "共点力平衡", "平衡力", "处于平衡", "匀速直线",
            "匀速下滑", "沿斜面", "正交分解", "弹力", "牛顿", "杠杆", "滑轮",
            "合力", "分力", "力的合成", "力的分解", "共点力",
        ),
    ),
    (
        "circuit",
        "电路图",
        (
            "电路", "串联", "并联", "电流", "电压", "电阻", "欧姆定律", "电源",
            "电池", "开关闭合", "开关断开", "小灯泡", "灯泡", "电流表", "电压表",
            "滑动变阻器", "变阻器", "电功率", "焦耳定律", "电能表", "千瓦时",
            "家庭电路", "火线", "零线", "保险丝", "短路", "伏安法", "测电阻",
        ),
    ),
    (
        "optics",
        "光路/透镜图",
        (
            "光路", "光的反射", "光的折射", "反射定律", "折射定律", "平面镜",
            "凸透镜", "凹透镜", "透镜", "焦距", "物距", "像距", "实像", "虚像",
            "成像规律", "光屏", "全反射", "折射率", "主光轴", "光心",
            "照相机", "投影仪", "放大镜",
        ),
    ),
    (
        # 原子结构/元素周期表类题目优先表格化数据 + 能层对比，不把“铬原子”
        # 误判成分子/离子结构图。
        "table",
        "表格/逻辑矩阵",
        (
            "元素周期表", "元素周期律", "周期表", "电子排布", "价层电子",
            "第一电离能", "电负性",
        ),
    ),
    (
        "molecule",
        "分子 3D 结构",
        (
            "分子结构", "分子空间结构", "空间构型", "球棍模型", "分子模型",
            "化学键", "键角", "键长", "晶体结构", "晶胞", "蛋白质结构",
            "DNA双螺旋", "DNA 双螺旋", "DNA结构", "DNA 结构", "大分子结构", "分子立体结构",
        ),
    ),
    (
        "particle",
        "微观粒子图",
        (
            "分子", "原子", "离子", "元素", "化学式", "化合价", "微观粒子",
            "粒子", "质子", "中子", "电子", "原子结构", "离子化合物",
        ),
    ),
    (
        "pedigree",
        "遗传系谱图",
        (
            "遗传系谱", "系谱图", "系谱", "家系图", "家族遗传", "遗传方式",
            "患病", "携带者", "显性遗传", "隐性遗传", "伴性遗传", "常染色体",
        ),
    ),
    (
        "labeled",
        "结构标注图",
        (
            "细胞结构", "细胞器", "植物细胞", "动物细胞", "细胞壁", "细胞膜",
            "叶绿体", "液泡", "线粒体", "显微镜", "结构示意图", "实验装置",
            "装置图", "装置", "器官结构", "组织切片", "叶片结构", "根尖",
            "气孔", "花的结构", "心脏结构", "消化系统",
        ),
    ),
    (
        "chem-eq",
        "化学方程式",
        (
            "化学方程式", "离子方程式", "电离方程式", "水解方程式",
            "电极反应式", "热化学方程式", "离子反应", "配平", "反应物",
            "生成物", "燃烧的化学方程式", "实验室制取", "反应原理",
        ),
    ),
    (
        "venn",
        "韦恩图",
        (
            "韦恩图", "文氏图", "集合", "交集", "并集", "补集", "子集",
            "真子集", "元素个数",
        ),
    ),
    (
        # 逻辑题不等于流程图：真假表/条件匹配/排列网格用表格确定性渲染。
        "table",
        "表格/逻辑矩阵",
        (
            "真值表", "逻辑网格", "逻辑矩阵", "逻辑推理", "条件推理", "真假话",
            "排列推理", "位置推理", "逻辑题", "推理题", "匹配题", "对应关系",
            "推理正确", "下列推理", "以下推理", "truth table", "logic grid",
        ),
    ),
    (
        "number-line",
        "数轴",
        (
            "数轴", "不等式", "解集", "相反数", "绝对值", "整数解", "取值范围",
        ),
    ),
    (
        "tree",
        "树状图",
        (
            "树状图", "树形图", "列举法", "放回", "不放回", "摸球",
            "掷骰子", "硬币", "转盘", "等可能", "所有可能结果",
        ),
    ),
    (
        "chartjs",
        "统计图表",
        (
            "统计", "频率分布", "直方图", "饼图", "扇形统计", "折线统计",
            "折线图", "条形图", "柱状图", "扇形图", "散点图", "频数分布", "平均数",
            "中位数", "众数", "方差", "标准差", "数据表", "回归分析", "样本数据",
        ),
    ),
    (
        # 线段图（自建 bar 渲染器）：和倍/差倍/和差/行程等应用题的结构图；
        # 必须排在 formula 前面，否则含“计算/求”的题会被公式推导抢走。
        "bar",
        "线段图",
        (
            "线段图", "和倍问题", "差倍问题", "和差问题", "和倍", "差倍",
            "行程问题", "相遇问题", "追及问题", "工程问题", "分数应用题",
        ),
    ),
    (
        "function-lab",
        "函数图像参数实验室",
        (
            "函数图像实验室", "函数实验室", "函数参数实验室", "参数实验室",
            "调节参数", "拖动参数", "参数滑块", "观察图像变化", "参数变化对图像",
            "函数图像变化", "参数探究", "函数探究",
        ),
    ),
    (
        # 函数/关系图像：自建 plot 用采样点确定性绘图，离线可用。
        "plot",
        "函数图像",
        (
            "函数图像", "函数图象", "一次函数", "正比例函数", "反比例函数",
            "二次函数", "抛物线", "指数函数", "对数函数", "幂函数",
            "三角函数图像", "正弦函数", "余弦函数", "正切函数",
            "导数图象", "导数图像", "路程和时间", "路程与时间",
            "速度和时间", "速度与时间", "时间图像", "变化图像", "变化图象",
            "变化曲线", "关系曲线", "曲线图", "坐标曲线", "溶解度曲线",
            "滴定曲线", "变化趋势图",
        ),
    ),
    (
        # 平面几何：自建 geometry 做精确坐标 + checks 校验，取代 GeoGebra CDN。
        # 不把裸“证明/求证”算几何——代数证明题应该走公式推导。
        "geometry",
        "平面几何图",
        (
            "全等三角形", "相似三角形", "全等", "相似", "平行四边形", "矩形",
            "菱形", "正方形", "梯形", "等腰三角形", "等边三角形", "直角三角形",
            "勾股", "三角形", "四边形", "圆心角", "圆周角", "切线", "弦长",
            "圆弧", "内接圆", "外接圆", "角平分线", "平面几何", "几何图形",
            "折叠问题", "圆O", "⊙", "Rt△", "半径", "直径", "几何证明",
        ),
    ),
    (
        # GeoGebra 只留给真正需要“可拖动/动态构造/坐标交互”的题。
        "geogebra",
        "动态几何画板",
        (
            "动态几何", "动点", "轨迹", "轨迹方程", "参数变化", "滑动条",
            "拖动", "几何画板", "参数方程", "椭圆", "双曲线", "渐近线",
            "离心率", "圆锥曲线", "焦距",
        ),
    ),
    (
        "timeline",
        "历史时间轴",
        (
            "时间轴", "时间线", "年代尺", "朝代更替", "朝代顺序", "朝代演变",
            "大事年表", "历史沿革", "历史事件轴", "历史时间轴",
        ),
    ),
    (
        "mermaid",
        "流程图",
        (
            "流程图", "程序框图", "算法流程", "算法步骤", "结构图", "推理流程",
            "实验步骤", "操作步骤", "实验流程", "工艺流程", "反应流程", "传导路径",
            "时间轴", "时间线", "年代尺",
        ),
    ),
    (
        "mindmap",
        "思维导图",
        ("思维导图", "知识框架", "概念图", "章节总结", "知识结构梳理", "单元梳理"),
    ),
    # 代数推导：化简/求值/解方程这类题的正确答案是“步骤”，不是图；
    # 放在所有具体图形规则之后，避免“计算三角形面积”被抢到 formula。
    (
        "formula",
        "公式推导",
        (
            "化简", "求值", "解方程", "解方程组", "方程组", "因式分解",
            "整式", "分式", "根式", "配方", "通分", "约分", "计算",
            "一元二次方程", "二元一次方程组", "方程的解", "求根", "不等式",
            "直线方程", "圆的方程", "导数", "求导", "极值", "单调区间",
            "切线方程", "切线斜率", "离心率", "渐近线",
        ),
    ),
]

#: 电与磁的题面：虽然有“电流/通电”，要画的是磁场/磁感线/螺线管。
_MAGNETISM_WORDS = (
    "磁感线", "磁场", "电磁铁", "通电螺线管", "安培定则", "电动机", "发电机",
    "电磁感应", "磁生电", "电生磁", "磁极", "地磁场",
)

#: 物理/其他学科里虽然含几何词但不应走平面几何的干扰词。
_GEOMETRY_FALSE_FRIENDS = (
    "电容器", "平行板", "磁场", "电磁感应", "透镜", "光路", "受力", "电路",
    "圆周运动", "圆轨道", "导数", "切线方程", "切线斜率", "曲线在点",
    "椭圆", "双曲线", "抛物线", "圆锥曲线", "渐近线", "离心率",
)

#: 每个组件自己的干扰词：命中时跳过该规则，继续尝试下一条。
_ROUTE_EXCLUSIONS: dict[str, tuple[str, ...]] = {
    "scene3d": (
        "圆锥曲线", "椭圆曲线", "双曲线", "抛物线",
        "地形", "等高线", "等高距", "经纬网", "经纬度", "鞍部", "山脊", "山谷",
    ),
    "force": (
        "化学平衡", "平衡移动", "电离平衡", "溶解平衡", "沉淀溶解平衡",
        "水解平衡", "生态平衡", "生态系统", "市场平衡", "供需平衡",
    ),
    "circuit": _MAGNETISM_WORDS,
    "particle": (
        "离子方程式", "化学方程式", "配平", "电离方程式", "水解方程式",
        "电极反应式", "热化学方程式", "离子反应",
    ),
    "optics": ("椭圆", "双曲线", "抛物线", "圆锥曲线", "离心率", "渐近线"),
    "geometry": _GEOMETRY_FALSE_FRIENDS,
}

#: 题型识别：先识别答题形式和任务类型，供路由提示和日志使用。
#: 题型只是上下文，真正的组件仍由上面的图形对象规则决定。
_QUESTION_TYPE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "logic",
        re.compile(
            r"真值表|真假话|逻辑推理|逻辑题|推理题|条件推理|排列推理|位置推理|"
            r"匹配题|充分必要|命题推理|逻辑判断|交集|并集|补集|子集|韦恩图|"
            r"推理正确|下列推理|以下推理"
        ),
    ),
    (
        "map",
        re.compile(
            r"地图|经纬网|等高线|地形剖面|三维地形|立体地形|地形块|气压带|风带|洋流|气候类型分布|"
            r"时区|晨昏线|区域定位|等高线地形图"
        ),
    ),
    (
        "experiment",
        re.compile(r"实验|探究|测量|验证|观察|装置图|操作步骤|实验步骤|实验现象"),
    ),
    ("proof", re.compile(r"证明|求证|判断.{0,8}并.{0,6}理由")),
    (
        "choice",
        re.compile(r"(?:^|\n)\s*[\(（]?[A-DＡ-Ｄ][\.、．:：\)）]|选择题|单选题|多选题|下列.*正确|下列说法"),
    ),
    (
        "graph",
        re.compile(
            r"函数图[象像]|图像如图所示|图象如图所示|如图所示的?(?:函数|曲线)|"
            r"曲线图|速度.{0,4}时间图|路程.{0,4}时间图|识图"
        ),
    ),
    ("fill", re.compile(r"填空|_{2,}|横线")),
    (
        "word",
        re.compile(r"应用题|多少|几倍|相遇|追及|和倍|差倍|行程问题|工程问题|利润|浓度"),
    ),
    (
        "calculation",
        re.compile(
            r"计算|求值|解方程|解不等式|化简|等于多少|是多少|"
            r"方程|不等式|求.{0,6}(?:值|面积|周长|长度)"
        ),
    ),
    ("concept", re.compile(r"概念|理解|辨析|认识|说法|判断|区别|联系")),
    ("general", re.compile(r".*")),
)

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

#: 没有命中强图形对象时，按题型给模型的候选组件（只作提示，不限制目录）。
_TYPE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "logic": ("table", "venn", "mermaid", "formula"),
    "map": ("geo-map", "svg", "html", "plot", "chartjs"),
    "experiment": ("labeled", "chartjs", "plot", "mermaid", "svg"),
    "proof": ("geometry", "scene3d", "formula"),
    "choice": ("table", "formula", "svg"),
    "graph": ("plot", "chartjs", "geometry"),
    "fill": ("formula", "number-line", "geometry", "svg"),
    "word": ("bar", "plot", "geometry", "formula"),
    "calculation": ("formula", "geometry", "force", "circuit"),
    "concept": ("mindmap", "venn", "table", "svg", "formula"),
    "general": ("svg", "formula"),
}

_QUESTION_TYPE_ADVICE = {
    "choice": "选择题只决定答题形式；按题干与选项实际要表达的对象选组件，选项只有文字且无图形关系时用 formula 或极简 svg。",
    "logic": "逻辑题按推理对象选：真值表/真假话/排列网格→table；集合→venn；推理链→mermaid；形式化推导→formula；数字逻辑→svg/html。",
    "experiment": "实验题按内容选：装置/仪器→labeled/svg；实验数据→chartjs/plot；操作步骤→mermaid。",
    "proof": "证明题：平面几何→geometry；立体→scene3d；代数/恒等证明→formula。",
    "graph": "图像题：函数/物理量关系曲线→plot；统计图→chartjs；电路/光路图→circuit/optics。",
    "word": "应用题：线段/倍数/行程→bar；函数关系→plot；平面图形→geometry；无图关系→formula。",
    "calculation": "计算题只有在题面带明确图形对象时才画图，否则用 formula。",
    "concept": "概念辨析题用 venn/table/mindmap/svg 表达关系，不要硬套流程图。",
    "map": "地理地图/区域题需要精确空间关系：不要编造地理轮廓，优先用 svg/html（结合真实坐标/经纬网）或 plot/chartjs 表达数据。",
    "fill": "填空题按内容选图；没有图形关系时用 formula。",
    "general": "没有强图形信号时优先选最轻量、最能表达关系的组件，不要硬画。",
}


@dataclass(frozen=True)
class QuestionRoute:
    """Structured routing decision for one question."""

    visualizer: str | None
    label: str
    question_type: str
    confidence: str  # high | medium | none
    candidates: tuple[str, ...] = ()
    reason: str = ""

    @property
    def question_type_label(self) -> str:
        return _QUESTION_TYPE_LABELS.get(self.question_type, "一般题")


def _classify_question_type(text: str) -> str:
    for code, pattern in _QUESTION_TYPE_RULES:
        if pattern.search(text):
            return code
    return "general"


def _rule_matches(text: str, viz_id: str, keywords: tuple[str, ...]) -> list[str]:
    excluded = _ROUTE_EXCLUSIONS.get(viz_id)
    if excluded and any(word in text for word in excluded):
        return []
    return [kw for kw in keywords if kw in text]


#: 小学算术（竖式/进位/退位/凑十）信号：仅当学段为小学且学科为数学时启用。
_PRIMARY_ARITH_EXPR_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:[+\-−×xX*÷/]|加|减|乘|除以)\s*\d+(?:\.\d+)?"
)
_PRIMARY_ARITH_WORDS = ("竖式", "笔算", "口算", "进位", "退位", "借位", "凑十", "列竖式")
_PRIMARY_MATH_SUBJECTS = {"math", "mathematics", "数学"}
_PRIMARY_ARITH_BANDS = {"primary_low", "primary_high"}
_PRIMARY_ARITH_QUESTION_TYPES = {"calculation", "fill", "choice", "general"}


def _primary_arithmetic_route(
    text: str, question_type: str, *, subject: str, grade_band: str
) -> QuestionRoute | None:
    """Primary-school arithmetic → deterministic column/place-value visualizer.

    Only fires for math + primary bands + a pure arithmetic task. Word problems
    keep their bar-model route; secondary bands never get the primary method
    forced onto them.
    """
    subj = str(subject or "").strip().lower()
    band = str(grade_band or "").strip().lower()
    if subj not in _PRIMARY_MATH_SUBJECTS or band not in _PRIMARY_ARITH_BANDS:
        return None
    if question_type not in _PRIMARY_ARITH_QUESTION_TYPES:
        return None
    # The column renderer only accepts integer addition, subtraction and multiplication.
    if re.search(r"[/／÷]|除以|除法|分之|\\d?frac|\d[.．]\d", text):
        return None
    has_expr = bool(_PRIMARY_ARITH_EXPR_RE.search(text))
    has_word = any(word in text for word in _PRIMARY_ARITH_WORDS)
    if not (has_expr or has_word):
        return None
    candidates = tuple(
        dict.fromkeys(
            ["column-arithmetic"] + list(_TYPE_CANDIDATES.get(question_type, ()))
        )
    )
    return QuestionRoute(
        "column-arithmetic",
        "小学竖式/数位表",
        question_type,
        "high",
        candidates,
        "小学算术：数位对齐、进位/退位竖式",
    )


def analyze_question_route(
    question_text: str, *, subject: str = "", grade_band: str = ""
) -> QuestionRoute:
    """Return structured question-type + visual-object routing decision."""
    text = str(question_text or "").strip()
    question_type = _classify_question_type(text) if text else "general"
    if not text:
        return QuestionRoute(
            None,
            "",
            question_type,
            "none",
            _TYPE_CANDIDATES.get(question_type, _TYPE_CANDIDATES["general"]),
            "空题面",
        )
    from deeptutor.services.fraction_bars import comparison
    if (str(subject or "").strip().lower() in _PRIMARY_MATH_SUBJECTS | {""}
            and comparison(text)):
        return QuestionRoute("fraction-bars", "等长分数条", question_type, "high",
                             ("fraction-bars", "number-line"), "同一整体分成不同份，比较涂色长度")
    if ("垂直平分线" in text or "中垂线" in text) and re.search(r"[(（]\s*[+−-]?\d+\s*[,，]", text):
        return QuestionRoute("geometry", "平面几何", question_type, "high",
                             ("geometry", "geogebra", "formula"), "坐标点与垂直平分线")
    matched: list[tuple[int, str, str, list[str]]] = []
    for priority, (viz_id, label, keywords) in enumerate(_AUTO_ROUTE_RULES):
        hits = _rule_matches(text, viz_id, keywords)
        if hits:
            matched.append((priority, viz_id, label, hits))
    # 小学算术优先于通用的 formula 规则（formula 的“计算/求值”会抢走竖式题），
    # 但让位给更具体的图形对象规则（几何/线段图/电路…）。
    primary_route = _primary_arithmetic_route(
        text, question_type, subject=subject, grade_band=grade_band
    )
    if primary_route is not None and (not matched or matched[0][1] == "formula"):
        return primary_route
    if matched:
        _priority, viz_id, label, hits = matched[0]
        candidates = tuple(
            dict.fromkeys(
                [item[1] for item in matched[:3]]
                + list(_TYPE_CANDIDATES.get(question_type, ()))
            )
        )
        return QuestionRoute(
            viz_id,
            label,
            question_type,
            "high",
            candidates,
            f"命中关键词：{'、'.join(hits[:3])}",
        )
    candidates = _TYPE_CANDIDATES.get(question_type, _TYPE_CANDIDATES["general"])
    return QuestionRoute(
        None,
        "",
        question_type,
        "none",
        candidates,
        f"未命中强图形关键词，按{_QUESTION_TYPE_LABELS.get(question_type, '一般题')}给候选组件",
    )


def route_hint_text(route: QuestionRoute, *, language: str = "zh") -> str:
    """Prompt block for the auto model when no deterministic component was pinned."""
    advice = _QUESTION_TYPE_ADVICE.get(
        route.question_type, _QUESTION_TYPE_ADVICE["general"]
    )
    candidates = "、".join(route.candidates) or "svg、formula"
    if str(language or "").strip().lower().startswith("zh"):
        return "\n".join(
            [
                "【本题题型路由提示】",
                f"- 题型判断：{route.question_type_label}",
                f"- 路由依据：{route.reason}",
                f"- 建议候选组件：{candidates}",
                f"- 选择原则：{advice}",
                "- 仍以题面图形对象为准：命中具体图形对象时必须选对应组件；"
                "不要把所有题都画成 mermaid 概念卡或默认 svg。",
            ]
        )
    return "\n".join(
        [
            "[Question-type routing hint]",
            f"- Question type: {route.question_type}",
            f"- Routing reason: {route.reason}",
            f"- Suggested candidate visualizers: {', '.join(route.candidates) or 'svg, formula'}",
            "- Choose by the actual visual object in the question, not by the answer format alone; "
            "do not turn every question into a mermaid concept card or a default svg.",
        ]
    )


ROUTING_GUIDE = """## 画图组件选择指南（render_mode=auto 时）

1. 先看题面里的**图形对象**（最具体者优先）：
- 立体几何/空间向量 → scene3d；单位正方体三视图 → views3d。
- 地理等高线/地形剖面/三维地形/经纬网/中国政区 → geo-map（三维地形用 terrain 模式）；物理磁场/磁感线/电磁感应 → magnetism。
- 抛体/平抛/斜抛/自由落体轨迹 → mechanics；力学受力/斜面/平衡/杠杆/滑轮 → force；电路 → circuit；透镜/光路 → optics。
- 分子空间结构/球棍模型/化学键/蛋白质/DNA 结构 → molecule（3Dmol.js）；微观粒子/原子结构/离子 → particle；遗传系谱 → pedigree；生物/实验结构标注 → labeled。
- 化学方程式/配平 → chem-eq；元素周期表/电子排布 → table。
- 概率/两步试验/树状图 → tree；统计图表/数据对比 → chartjs；集合/交并补 → venn。
- 历史时间轴/年代尺/朝代更替/大事年表 → timeline；真值表/条件匹配/排列网格/多条件对照 → table；流程/步骤 → mermaid。
- 和倍/差倍/和差/行程/线段关系 → bar；函数/物理量随时间变化图像 → plot；函数参数滑块探究 → function-lab。
- 同一整体两个真分数的大小、等值和通分演示 → fraction-bars；除法、分数、小数不能使用竖式组件。
- 小学算术（个位/十位对齐、进位、退位、竖式、笔算）→ column-arithmetic（竖式/数位表）；只在小学学段使用，中学计算用 formula。
- 平面几何（三角形/四边形/圆/全等相似/几何证明）→ geometry。
- 解析几何圆锥曲线（椭圆/双曲线/渐近线/离心率/圆锥曲线）→ geogebra（隐式曲线/坐标图）；抛物线函数图像和弦 → plot，曲线和直线分别用 expression，图例注明方程，交点由程序计算。禁止用自由 SVG 代替解析几何曲线。
- 真正需要拖动/动态构造/坐标交互 → geogebra；代数化简/求值/解方程/求导/直线与圆的方程 → formula。
- 知识框架/概念图 → mindmap；交互式演示/模拟 → html。
- 只画题目明确给出的结构与关系；以上都不匹配时才用 svg。

2. 按题型选择（题型只提供上下文，最终仍看图形对象）：
- **选择题**：选项是函数图像 → plot；电路图 → circuit；受力图 → force；
  几何图 → geometry；微观粒子 → particle；实验装置 → labeled/svg；数据比较 → chartjs/table。
  选项只有文字陈述时，按文字里的关系选图；没有可视关系就用 formula 或极简 svg，
  不要为了“画图”硬造概念卡。
- **逻辑题**：真值表/真假话/排列匹配/条件网格 → table；集合包含/交补 → venn；
  推理链/流程 → mermaid；命题形式化推导 → formula；数字逻辑/逻辑门 → svg/html
  （不是物理电路 circuit）。
- **实验题**：装置/仪器 → labeled/svg；实验数据 → chartjs/plot；操作步骤 → mermaid。
- **证明题**：平面几何 → geometry；立体 → scene3d；代数证明 → formula。
- **图像/识图题**：函数/物理量关系 → plot；统计图 → chartjs；电路/光路 → circuit/optics。
- **地图/区域题**：等高线/经纬网/中国政区 → geo-map；其他区域地图用 geo-map 经纬网或真实数据图（svg/plot/chartjs），不编造边界。
- **磁学题**：磁感线/通电导线/螺线管/电磁感应 → magnetism；不要塞进 circuit。
- **抛体题**：平抛/斜抛/抛体/自由落体轨迹 → mechanics；受力图仍用 force。
- **分子结构题**：球棍模型/空间构型/键角/DNA/蛋白质 → molecule；化学方程式/离子反应 → chem-eq。
- **历史时间题**：时间轴/年代尺/朝代更替/大事年表 → timeline；不要退化成 mermaid 文本流程。
- **应用题**：线段/倍数/行程 → bar；函数关系 → plot；图形 → geometry；无图关系 → formula。
- **计算题**：题面带明确图形对象才画图，否则用 formula。
- **概念辨析/材料题**：用 venn/table/mindmap/svg 表达关系；不要把所有题画成流程图。
- **地图/区域题**：不要编造地图轮廓；优先 svg/html（真实坐标/经纬网）或 plot/chartjs 表达数据。
- 同一道题只有一个主图形；如果选项需要比较多个图，优先用 plot 多系列或 svg 分面。
- 题型路由建议只用于缩小候选范围；所有组件都必须严格按对应类型规则输出 payload。
""".strip()


def auto_route_visualizer(question_text: str) -> tuple[str, str] | None:
    """Back-compat wrapper: return (visualizer_id, 中文标签) or None."""
    route = analyze_question_route(question_text)
    if route.visualizer is None:
        return None
    return route.visualizer, route.label


__all__ = [
    "QuestionRoute",
    "ROUTING_GUIDE",
    "analyze_question_route",
    "auto_route_visualizer",
    "route_hint_text",
]
