"""错题数据模型（WP4 T4.1）。

对齐改造方案 6.1 错题数据结构 + 14.4 错因两维（建模失败/推理断链）。
复习调度不重写：RepetitionState 直接复用 learning.scheduler 的模型，
错题入库即由服务层（T4.3）写入调度状态。
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.models import RepetitionState


class ErrorTag(str, Enum):
    """错因标签。前三个是传统维度，后两个直接回应空间/推理能力痛点（14.4）。"""

    CONCEPT_CONFUSION = "concept_confusion"      # 概念不清 / 概念混淆
    CALCULATION = "calculation"                  # 计算不稳 / 计算失误
    MISREAD = "misread"                          # 审题偏差
    MODELING_FAILURE = "modeling_failure"        # 方法选择 / 建模失败：条件翻译成图就错
    REASONING_BREAK = "reasoning_break"          # 步骤断裂 / 推理断链：每步都对但不知下一步
    EXPRESSION_GAP = "expression_gap"            # 表达不清
    MEMORY_DECAY = "memory_decay"                # 记忆不牢 / 记忆消退
    TRANSFER_DIFFICULTY = "transfer_difficulty"  # 迁移困难
    ATTENTION_START = "attention_start"          # 注意力或启动困难
    PRETEND_UNDERSTAND = "pretend_understand"    # 假装会了
    HINT_DEPENDENCY = "hint_dependency"          # 提示依赖
    PREREQUISITE_GAP = "prerequisite_gap"        # 前置知识断层


class MistakeSource(str, Enum):
    GRADING = "grading"                # 批改模式自动入库（WP3）
    TUTOR_DIALOGUE = "tutor_dialogue"  # 辅导对话 mark_confusion 事件（T2.5）
    MANUAL = "manual"                  # 家长/孩子手动添加


class MistakeStatus(str, Enum):
    ACTIVE = "active"        # 待复习
    RESOLVED = "resolved"    # 已攻克（连续答对 N 次由服务层判定）
    ARCHIVED = "archived"


class Mistake(BaseModel):
    """一条错题的全生命周期记录。"""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid4().hex[:16])
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    child_id: str = "default"            # 孩子档案（T2.4 接入后为档案 id）
    # 学段缺省为空：由入库入口按档案/卷头补，不再把所有错题硬塞成小学。
    grade_band: str = ""
    subject: str = "math"

    # 题目快照：高拍仪原图/裁切文件名（文件在 mistakes/ 目录），题干文本
    snapshot_path: str | None = None
    question_text: str = ""
    question_latex: str = ""

    # 选择题结构化选项（2026-11-13 接住：此前选项只活在题干文本里，练习
    # 客观判分与组卷都拿不到）。键 = 选项字母（A/B/C/D…），值 = 选项正文；
    # 非选择题为空对象。option_diagnoses = 批改的逐选项错法诊断（grading 4b）。
    options: dict[str, str] = Field(default_factory=dict)
    option_diagnoses: list[dict[str, Any]] = Field(default_factory=list)

    # 老师批改痕迹语义（读题提取）：勾=correct / 叉=incorrect / 没判=unknown；
    # 评语逐字照抄。学生自报入库（dock-save）恒为 unknown——老师没判就是没判。
    teacher_verdict: str = "unknown"
    teacher_comment: str = ""

    # 溯源契约（ML-03 / 交接稿 §7.6 linked_problems）：错题可回溯到原卷位置。
    # source_bbox = 题干框 xywh（0-1000 归一化栅格，与读题图注契约同源）；
    # source_page_id = 服务端作业会话页引用（session_id，多页会话 = session:read_n）。
    # 拿不到就 None/空串——不造近似值；旧 JSON 无此字段自动取默认。
    source_bbox: list[int] | None = None
    source_page_id: str = ""

    wrong_answer: str = ""               # 孩子的原始作答
    correct_answer: str = ""             # 正确答案（批改判定后填充）

    error_tags: list[str] = Field(default_factory=list)   # ErrorTag 值
    knowledge_points: list[str] = Field(default_factory=list)  # 课标知识点（对齐教材图谱）
    # 知识卡对齐（2026-12-03 Phase 7 / L2）：入库时确定性归类到内置知识卡 id
    # （零 token 目录命中，宁缺毋滥）。对齐后错题归组/周报/讲题/课件共用同一套
    # 知识点口径；空串 = 未命中（不是"其他卡"），展示回退 knowledge_points。
    card_id: str = ""
    # 孩子/家长自己打的标签（2026-11-20）：搜索和复习筛选用，不是知识点结论。
    user_tags: list[str] = Field(default_factory=list)

    # 结构卡锚定（P0-6 错题按结构归并）：同一「方法」的题才合并成题组。
    # 空串 = 未归并（不是"其他结构"）——匹配器拿不准就不写，硬塞一个组
    # 会让家长看到一个不存在的薄弱点。旧 JSON 无此字段时自动取默认值。
    structure_id: str = ""
    structure_title: str = ""
    structure_confidence: float = 0.0

    source: MistakeSource = MistakeSource.MANUAL
    status: MistakeStatus = MistakeStatus.ACTIVE

    # 判分歧义标记（grading 双重验证分歧时置位）：等家长在"待确认判分"队列人工定夺，
    # 家长确认后清除。缺省 False，旧 JSON 加载自动兼容。
    needs_review: bool = False

    # 错因叙述（grading explanation，2026-11-08 接住：此前入库时被丢弃）。
    # 独立于题解——这段话说的是"你错在哪"，不是"这题怎么解"；
    # 展示在复习对照卡（孩子）与错题详情（家长）。批改 prompt 已禁 LaTeX。
    mistake_analysis: str = ""

    # 掌握度估算（2026-11-08，借鉴 wrong-notebook masteryProbability/Reason/Source
    # 并加错因两维权重）：rule 源由复习回写/入库时刷新（estimate_mastery），
    # ai 源为后置增量（mastery_source 保留双源扩展位）。None = 尚未估算。
    mastery_probability: float | None = None
    mastery_reason: str = ""
    mastery_source: str = "rule"

    # 复习连对计数（毕业进度）。内核 RepetitionState.consecutive_correct 是调度动量位
    # （同会话重复答题不累加、到 2 即清零），不能承载"连对 N 次毕业"的寿命语义，
    # 因此在这里自记：仅在题真正到期（now >= next_review_at）的复习中累加。
    master_streak: int = 0

    # 证据驱动的错题复练状态（2026-12-15，增量字段；旧数据自动取默认）：
    # independent_streak = 连续独立答对（提示后完成/答错都会清零）；
    # retell_passed = 本轮是否通过「合上讲一遍」复述；
    # 两次独立答对 + 复述通过 -> correction_status=corrected 并毕业。
    independent_streak: int = 0
    retell_passed: bool = False
    correction_status: str = ""
    last_review_mode: str = ""
    last_review_hint_level: int = 0
    last_review_at: float | None = None

    # 判分申诉 / 补充答案（2026-12-20，对标消费级讲题 App）：
    # 学生对批改结果有异议可申诉（重新带图复核，每道题次数有限），也可以补充
    # 更清晰的作答（文字或照片）重新判分；结果与历史都留在 verdict_history。
    disputes_left: int = 2
    supplements_left: int = 2
    verdict_history: list[dict[str, Any]] = Field(default_factory=list)

    # 复习调度：内核 RepetitionState 原样嵌入（不重写调度器）
    repetition: RepetitionState | None = None
    # 变式题（T4.4 生成后缓存）：[{text, answer, kind}]
    variants: list[dict[str, Any]] = Field(default_factory=list)

    # 错题进阶闭环（2026-12-21）：专项补录回到原错题，学生的追问/复述笔记
    # 作为后续 AI 辅导上下文；旧 JSON 无字段自动取默认值。
    parent_mistake_id: str = ""
    student_note: str = ""
    # AI 阅卷按步骤采分（2026-12-21）：逐步骤得分与总分/得分比。
    step_scores: list[dict[str, Any]] = Field(default_factory=list)
    partial_score: dict[str, Any] | None = None

    def touch(self) -> None:
        self.updated_at = time.time()

    def tag_values(self) -> set[str]:
        return set(self.error_tags)

    def is_due(self, now: float | None = None) -> bool:
        if self.status != MistakeStatus.ACTIVE or self.repetition is None:
            return False
        return (now or time.time()) >= self.repetition.next_review_at


class MistakeExport(BaseModel):
    """导出格式（JSON 文件，家长可核验）。"""

    exported_at: float = Field(default_factory=time.time)
    count: int
    mistakes: list[Mistake]
