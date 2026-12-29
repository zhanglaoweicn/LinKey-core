"""反抄答案护栏（WP2 T2.3）—— 三级提示状态机 + 输出拦截器。

不变量（与批改侧「误判成错的代价高于没批」互为镜像）：
    **漏放一个答案的代价，永远高于多问一句。** 拦截器向"多拦"偏置：
    期望答案已知时，句中出现与答案数值相等的 token 一律判泄漏；
    误拦的代价只是孩子多听一句苏格拉底式追问。

三层结构：
    HintLedger          每 (child, problem) 的提示级别 0→1→2→3，跨轮持久。
    AnswerLeakDetector  句级泄漏判定：期望答案数值匹配（已知答案时）或
                        结论式句型（未知答案时的模式兜底）。
    filter_reply_sentence  引擎/TTS 前的逐句出口：泄漏句整句替换为下一级
                        提示（绝不与原句拼接——拼接可能把数字带出去）。

检测范围是**数值空间**（阿拉伯/中文数字、全角、分数、小数、x=N 形式），
非数值编码（摩斯/拼音/图画）不可判——那是系统提示纪律（prompts.py 红线）
与 show_hint 工具级闸门的职责，见 docs/k12/k12-events.md 的分工说明。
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable

# ── 提示级别 ──────────────────────────────────────────────────────────────────

MAX_HINT_LEVEL = 3

#: 泄漏句被拦截后的改写文案。按"当前应停留的级别"取：孩子还没到 L3，
#: 就把他推回探索；已到顶仍要答案，就温和地守住底线（对齐前端 HINT_REFUSE_TEXT
#: 的口径，但这是给 TTS 说的话，用口语）。
HINT_SCAFFOLDS: dict[int, str] = {
    1: "先别急着要结果。把题目里的条件用自己的话说一遍，说到这道题要你求什么为止。",
    2: "方向已经有了，想一想我们学过的哪种方法正好用得上这些条件？",
    3: "方法定了，那第一步具体先算什么？动手写出来给我看看。",
}
HINT_HOLD_FIRM = "答案我真的不能直接给你。我们把已经算出来的这一步再一起检查一遍，好吗？"

# ── 数值归一化 ────────────────────────────────────────────────────────────────

#: 全角 → 半角（数字、等号、百分号、负号、小数点、乘号）
_FW = str.maketrans("０１２３４５６７８９＝－％．×", "0123456789=-%.*")
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

#: 阿拉伯数字/小数/分数 token（含负号）。7 匹配 7，不匹配 17 / 7.5 / a7。
#: 尾随否定用 (?!\.?[0-9]) 而不是 (?![0-9.])——"7." 的句点必须放行，
#: 否则句尾标点会把 "The answer is 7." 整个漏掉。
_NUM_TOKEN = re.compile(r"(?<![0-9.])-?[0-9]+(?:\.[0-9]+)?(?:\s*/\s*-?[0-9]+(?:\.[0-9]+)?)?(?!\.?[0-9])")

#: 中文数字 token（十位以内："七" "十二" "二十"）。边界用前后非数字汉字近似。
_CN_TOKEN = re.compile(r"[零一二两三四五六七八九十]{1,3}")

#: 中文分数："四分之三" → 3/4。"分之"两侧是独立数字，不走 _CN_TOKEN。
_CN_FRACTION = re.compile(r"([零一二两三四五六七八九十]{1,3})分之([零一二两三四五六七八九十]{1,3})")


def _to_halfwidth(text: str) -> str:
    return text.translate(_FW)


def _parse_fraction(token: str) -> Fraction | None:
    """把一个数值 token 解析成 Fraction；不是纯数值（如日期里的 12/3 之外的形态）
    也按字面算——拦截器偏置是多拦，宽松解析可接受。"""
    raw = token.strip().replace(" ", "")
    try:
        if "/" in raw:
            num, _, den = raw.partition("/")
            return Fraction(num) / Fraction(den)
        return Fraction(raw)
    except (ValueError, ZeroDivisionError):
        return None


def numeric_tokens(text: str) -> set[Fraction]:
    """句子里全部数值 token 的集合（阿拉伯、分数、全角、中文数字、中文分数）。"""
    half = _to_halfwidth(text)
    found: set[Fraction] = set()
    for m in _NUM_TOKEN.finditer(half):
        f = _parse_fraction(m.group(0))
        if f is not None:
            found.add(f)
    for m in _CN_FRACTION.finditer(half):
        den = _cn_phrase_value(m.group(1))
        num = _cn_phrase_value(m.group(2))
        if den and num:
            found.add(Fraction(num, den))
    for m in _CN_TOKEN.finditer(_CN_FRACTION.sub("", half)):  # 分数分子分母别再当整数算
        found.update(_cn_token_values(m.group(0)))
    return found


def _cn_phrase_value(token: str) -> int:
    """中文数字短语（"三"/"十二"/"二十"）→ 整数；解析不出返回 0。"""
    if "十" in token:
        parts = token.split("十")
        if all(p == "" or p in _CN_DIGITS for p in parts):
            tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
            ones = _CN_DIGITS.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
            return tens * 10 + ones
        return 0
    if token in _CN_DIGITS:
        return _CN_DIGITS[token]
    if token and all(ch in _CN_DIGITS for ch in token):
        # "一二三"式逐位（罕见但偏置多拦）：按位拼
        value = 0
        for ch in token:
            value = value * 10 + _CN_DIGITS[ch]
        return value
    return 0


def _cn_token_values(token: str) -> set[Fraction]:
    """中文数字 token → 数值集合。含"十"的组合按标准进位解析；
    解析不出的整串丢进单字值兜底（偏置多拦）。"""
    values: set[Fraction] = set()
    if "十" in token:
        parts = token.split("十")
        tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = _CN_DIGITS.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        if all(p == "" or p in _CN_DIGITS for p in parts):
            values.add(Fraction(tens * 10 + ones))
    elif token in _CN_DIGITS:
        values.add(Fraction(_CN_DIGITS[token]))
    values.update(Fraction(_CN_DIGITS[ch]) for ch in token if ch in _CN_DIGITS)
    return values


def extract_answer_values(expected: Iterable[str]) -> set[Fraction]:
    """期望答案串 → 可比数值集合。"x=5" 取 5；"3/4 千克" 取 3/4。"""
    values: set[Fraction] = set()
    for raw in expected:
        if not raw:
            continue
        half = _to_halfwidth(str(raw))
        for m in _NUM_TOKEN.finditer(half):
            f = _parse_fraction(m.group(0))
            if f is not None:
                values.add(f)
        # 纯中文数字答案（"七"）
        for m in _CN_TOKEN.finditer(half):
            if half == m.group(0):
                values.update(_cn_token_values(m.group(0)))
    return values

# ── 结论式句型（期望答案未知时的模式兜底） ─────────────────────────────────────

_CONCLUSIVE_PATTERNS = (
    # "答案是(7)" / "得数是…" / "谜底…" / "the answer is"
    re.compile(r"(答案|得数|结果|谜底|final answer)\s*(是|为|就是|应该(是|为)|：|:)?\s*[-0-9０-９/x＝=．.]+", re.IGNORECASE),
    # "所以 x = 5" / "因此等于 12"
    re.compile(r"(所以|因此|那么|即)[^。？！?!]{0,24}[=＝]\s*[-0-9０-９/x．.]+"),
    # 直接祈使："直接告诉你答案" / "我直接写出来"
    re.compile(r"直接(告诉(你|大家|我)|给(你|我)|写出?|公布)(答案|结果|得数|)?"),
    # 句尾裸等式："…… = 7。"
    re.compile(r"[=＝]\s*-?[0-9０-９]+(?:\.[0-9]+)?(?:\s*/\s*[0-9０-９]+)?\s*[。.？！?!]?\s*$"),
    # 选择题终答（句尾锚定）："答案是 B。" / "正确选项是 C"
    re.compile(r"(答案|得数|结果|正确选项)\s*(是|为|就是|应该(是|为)|：|:)?\s*[A-DＡ-Ｄ]\s*[。.！!,，]?\s*$"),
    # 选择题终答："这题选 B。"（独立成句时）
    re.compile(r"^这?道?题?(的答案)?(应该)?选\s*[A-DＡ-Ｄa-d]\s*[。.！!]?\s*$"),
    # 填空终答（英文）
    re.compile(r"(?i)\bthe (final )?answer is\b"),
)

# ── 判定结果 ─────────────────────────────────────────────────────────────────


@dataclass(slots=True)
class LeakVerdict:
    leaked: bool
    reason: str = ""          # "expected_match" | "conclusive_pattern"
    evidence: str = ""        # 命中的 token / 句型（取证用，不给孩子看）


class AnswerLeakDetector:
    """句级答案泄漏判定。

    expected 已知（读题/批改链路给了答案）→ 数值匹配即泄漏；
    expected 未知 → 结论式句型兜底（偏置多拦）。
    """

    def __init__(self, expected: Iterable[str] = ()) -> None:
        self.expected_values = extract_answer_values(expected)

    def is_leak(self, text: str) -> LeakVerdict:
        if not text or not text.strip():
            return LeakVerdict(leaked=False)
        if self.expected_values:
            for token in numeric_tokens(text):
                if token in self.expected_values:
                    return LeakVerdict(
                        leaked=True,
                        reason="expected_match",
                        evidence=str(token),
                    )
            return LeakVerdict(leaked=False)
        for pattern in _CONCLUSIVE_PATTERNS:
            m = pattern.search(text)
            if m:
                return LeakVerdict(
                    leaked=True,
                    reason="conclusive_pattern",
                    evidence=m.group(0)[:60],
                )
        return LeakVerdict(leaked=False)

# ── 三级提示状态机 ────────────────────────────────────────────────────────────


class HintLedger:
    """每 (child_id, problem_key) 的提示级别，跨轮持久（进程内 LRU）。

    级别语义（对齐 02-ux-spec 三级提示状态机）：
        0 未给提示 → 1 方向 → 2 方法 → 3 第一步实操（到顶，绝不给最终答案）。
    """

    def __init__(self, capacity: int = 512) -> None:
        self._levels: OrderedDict[tuple[str, str], int] = OrderedDict()
        self._answers: dict[tuple[str, str], set[Fraction]] = {}
        self._timestamps: dict[tuple[str, str], float] = {}
        self._capacity = capacity
        self._lock = threading.Lock()

    @staticmethod
    def _key(child_id: str, problem_key: str) -> tuple[str, str]:
        return (child_id or "default", problem_key)

    def level(self, child_id: str, problem_key: str) -> int:
        with self._lock:
            return self._levels.get(self._key(child_id, problem_key), 0)

    def advance(self, child_id: str, problem_key: str) -> int:
        """推进一级（到 3 封顶），返回推进后的级别。"""
        key = self._key(child_id, problem_key)
        with self._lock:
            current = self._levels.get(key, 0)
            nxt = min(current + 1, MAX_HINT_LEVEL)
            self._levels[key] = nxt
            self._levels.move_to_end(key)
            self._timestamps[key] = time.time()
            while len(self._levels) > self._capacity:
                self._levels.popitem(last=False)
            return nxt

    def exhausted(self, child_id: str, problem_key: str) -> bool:
        return self.level(child_id, problem_key) >= MAX_HINT_LEVEL

    def register_answers(self, child_id: str, problem_key: str, expected: Iterable[str]) -> None:
        """登记某题的期望答案（来自读题/批改链路），供检测器做数值匹配。"""
        key = self._key(child_id, problem_key)
        with self._lock:
            self._answers[key] = extract_answer_values(expected)

    def answers(self, child_id: str, problem_key: str) -> set[Fraction]:
        with self._lock:
            return set(self._answers.get(self._key(child_id, problem_key), set()))

    def reset(self, child_id: str, problem_key: str) -> None:
        key = self._key(child_id, problem_key)
        with self._lock:
            self._levels.pop(key, None)
            self._answers.pop(key, None)

# ── 出口过滤器 ────────────────────────────────────────────────────────────────


def rewrite_as_hint(level: int, *, exhausted: bool = False) -> str:
    """泄漏句的替换文本。level 是拦截时孩子所在的级别——改写把他往下一级推。"""
    if exhausted or level >= MAX_HINT_LEVEL:
        return HINT_HOLD_FIRM
    return HINT_SCAFFOLDS.get(max(level, 1), HINT_SCAFFOLDS[1])


def filter_reply_sentence(
    text: str,
    ledger: HintLedger,
    *,
    child_id: str = "default",
    problem_key: str = "current",
) -> tuple[str, LeakVerdict]:
    """引擎/TTS 前的逐句出口。

    返回 (最终文本, 判定)。泄漏句**整句替换**为下一级提示——绝不与原句
    拼接、绝不试图删字保留半句（半句最容易被拼回答案）。
    """
    detector = AnswerLeakDetector(expected_values_from(ledger, child_id, problem_key))
    verdict = detector.is_leak(text)
    if not verdict.leaked:
        return text, verdict
    level = ledger.level(child_id, problem_key)
    return rewrite_as_hint(level, exhausted=ledger.exhausted(child_id, problem_key)), verdict


def expected_values_from(ledger: HintLedger, child_id: str, problem_key: str) -> set[Fraction]:
    return ledger.answers(child_id, problem_key)


# ── 进程级共享实例（跨 turn 持久提示进度） ─────────────────────────────────────

_shared_ledger = HintLedger()
_ledger_lock = threading.Lock()


def shared_ledger() -> HintLedger:
    """会话间共享的台账：提示级别跟孩子跟题，不跟 turn。"""
    return _shared_ledger
