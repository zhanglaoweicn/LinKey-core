"""结构卡匹配（P0-6 错题按结构归并）。

**为什么归并要按"结构"而不是"知识点"**：知识点回答"这题考什么"，结构回答
"这题的套路是什么"。孩子错同一道题的两种变式，知识点可能相同也可能不同，
但结构一定相同——只有结构相同才谈得上"你已经错过三次这个套路了"。
（粒度判据见 `docs/k12/product/2026-11-03-structure-cards-seed.md` §一。）

**为什么阈值取得很高**：归并错了比没归并坏得多。把两道不同的题算成
"同一结构已错 3 次"，家长看到的是一个不存在的薄弱点，孩子被推去做一堆
不相关的变式。所以宁可漏（返回空 → 不入组），不可错（进错组）。

实测口径（37 道样例题，2026-11-04）：

    | 阈值 | 正确卡召回 | 误召回 |
    | 0.15 | 41%       | 0.1%   |
    | 0.20 | 30%       | 0      |
    | 0.30 | 11%       | 0      |

取 0.18：召回约 35%、误召回 0。真实数据攒够以后再谈提高召回，
不靠调低阈值换召回率——那是拿家长的判断力付账。
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

#: 归并阈值：见模块 docstring 的实测表
MATCH_THRESHOLD = 0.18

#: 学科 → 结构卡 id 前缀。跨学科绝不互相比：一道物理题的 bigram 与
#: 数学卡共享大量"求""已知"，跨学科比较只会把数学卡吸到物理题上。
_SUBJECT_PREFIX = {
    "math": "math",
    "physics": "phys",
    "english": "eng",
    "chinese": "",
    "chemistry": "",
    "biology": "",
    "geography": "",
    "history": "",
    "politics": "",
    "other": "",
}

_CJK = re.compile(r"[\u4e00-\u9fff]")


def _bigrams(text: str) -> Counter:
    """字符 bigram 计数。中文不分词，bigram 做召回足够（与离线脚本同一算法）。"""
    t = re.sub(r"\s+", "", text.lower())
    grams = [t[i : i + 2] for i in range(len(t) - 1)]
    grams += [w for w in re.findall(r"[a-z]{3,}", text.lower())]
    # 真机复盘(2026-11-14 八上期末卷):纯符号表达的题干(√27+|1−√3|+(π−3)⁰)
    # 的 bigram 几乎全被旧过滤(仅 CJK/≥3 字母)丢弃,整题只剩 3 个特征,永远
    # 摸不到阈值——放行含数字/字母的 bigram,只滤纯标点噪声。
    return Counter(
        g for g in grams
        if _CJK.search(g) or len(g) >= 3 or re.search(r"[0-9a-z]", g)
    )


def _card_doc(card: dict) -> str:
    """一张卡的检索指纹：触发条件最像题目，加权两次。"""
    parts: list[str] = []
    triggers = card.get("triggers") or []
    parts += triggers
    parts += triggers
    sig = card.get("signature") or {}
    parts += sig.get("given") or []
    parts += [sig.get("ask") or ""]
    parts += [card.get("one_liner") or "", card.get("title") or ""]
    for trap in card.get("traps") or []:
        parts.append(trap.get("trap") or "")
    return "\n".join(str(p) for p in parts)


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[g] * b[g] for g in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return num / (na * nb)


def _candidates() -> list[Path]:
    """结构卡文件的查找顺序（单一真源在 docs，包内副本给打包后的生产环境用）。"""
    here = Path(__file__).resolve()
    out: list[Path] = []
    env = os.environ.get("DEEPTUTOR_STRUCTURE_CARDS")
    if env:
        out.append(Path(env))
    out.append(here.parent / "data" / "structure-cards.json")
    for parent in here.parents:
        cand = parent / "docs" / "k12" / "product" / "seed" / "structure-cards.v1.json"
        if cand.is_file():
            out.append(cand)
            break
    return out


@dataclass(frozen=True)
class StructureHit:
    structure_id: str
    title: str
    score: float


class StructureIndex:
    """带 IDF 的 bigram 索引（IDF 是必需的，理由见离线脚本的注释）。"""

    def __init__(self, cards: list[dict[str, Any]]) -> None:
        self.cards = [c for c in cards if c.get("structure_id")]
        raw = [_bigrams(_card_doc(c)) for c in self.cards]
        n = len(self.cards)
        df: Counter = Counter()
        for vec in raw:
            for gram in vec:
                df[gram] += 1
        self.idf = {g: math.log((n + 1) / (d + 0.5)) for g, d in df.items()}
        self.vecs = [self._weigh(v) for v in raw]

    def _weigh(self, counts: Counter) -> Counter:
        unseen = math.log(len(self.cards) + 1)
        return Counter({g: c * self.idf.get(g, unseen) for g, c in counts.items()})

    def rank(self, text: str, subject: str = "", extra: str = "") -> list[tuple[float, dict[str, Any]]]:
        if not text.strip() or not self.cards:
            return []
        prefix = _SUBJECT_PREFIX.get(subject, "")
        # 整题干 + 滑窗(60 字/步 20)取每卡最大相似度——真机复盘(2026-11-14,
        # 八上期末卷):整卷题干动辄百字,前缀题号、图形描述把余弦稀释到阈值下;
        # 题干中与触发词对齐的紧凑短语才是判型信号,滑窗取最大恢复区分度。
        texts = [text]
        t = "".join(str(text).split())
        if len(t) > 60:
            texts += [t[i:i + 60] for i in range(0, len(t) - 60, 20)]
            texts += [t[-60:]]  # 尾窗:kp 标签拼在题干末尾,必须单独成窗
        if extra.strip():
            texts += ["".join(extra.split())]  # kp 标签独立成窗:不被题干噪声稀释
        qs = [self._weigh(_bigrams(x)) for x in texts]
        scored = []
        for card, vec in zip(self.cards, self.vecs):
            sid = str(card["structure_id"])
            if prefix and not sid.startswith(prefix + "."):
                continue
            scored.append((max(_cosine(q, vec) for q in qs), card))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored


@lru_cache(maxsize=1)
def _load_index() -> StructureIndex | None:
    for path in _candidates():
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("结构卡读取失败 %s: %s", path, exc)
            continue
        cards = data.get("cards") or []
        if not cards:
            logger.warning("结构卡文件为空：%s", path)
            continue
        logger.info("结构卡已加载：%s（%d 张）", path, len(cards))
        return StructureIndex(cards)
    logger.info("未找到结构卡文件，错题归并功能停用（不影响入库）")
    return None


def cards_schema_version() -> str:
    """结构卡数据的 ``schema_version``（缓存键四版本号之一，FR-12 / 交接稿 §7.5）。

    单独读文件而非挂在索引缓存上：版本号要在**生成之前**就知道，
    不能等索引建好。找不到文件返回空串（调用方按缺省处理）。
    """
    for path in _candidates():
        if not path.is_file():
            continue
        try:
            return str(json.loads(path.read_text(encoding="utf-8")).get("schema_version") or "")
        except (OSError, ValueError):
            continue
    return ""


def structure_hint(text: str, subject: str = "", kp_label: str = "") -> dict | None:
    """讲解卡的「考点提示 + 易错警示」数据源（2026-11-06 WorkBuddy 格式采纳 P1）。

    锚定成功时返回该结构卡的渲染字段：考点一句话（one_liner）、
    出题人常埋的坑（traps：逐条 {trap, fix}）、步骤自检清单（coverage_check）。
    未锚定 / 语料缺失 → None，前端整块不渲染（诚实缺省）。
    """
    index = _load_index()
    if index is None or not str(text or "").strip():
        return None
    hit = match_structure(text, subject=subject, extra=kp_label)
    if hit is None:
        return None
    # kp 标签只是辅助信号（2026-11-18 学生流程真机：等比数列 → 「等差×等比
    # 型求和」）。去掉标签后题干本身必须仍锚到同一张卡；锚不到说明这张卡是
    # 被标签带偏的，返回 None 让调用方回落 LLM 批注——宁可不给，也不错给。
    if kp_label.strip():
        text_hit = match_structure(text, subject=subject)
        if text_hit is None or text_hit.structure_id != hit.structure_id:
            logger.info(
                "structure hint rejected (kp-only match): %s vs text=%s",
                hit.structure_id,
                text_hit.structure_id if text_hit is not None else "-",
            )
            return None
    for card in index.cards:
        if str(card.get("structure_id") or "") == hit.structure_id:
            traps = [
                {"trap": str(t.get("trap") or ""), "fix": str(t.get("fix") or "")}
                for t in (card.get("traps") or [])
                if isinstance(t, dict) and (t.get("trap") or t.get("fix"))
            ]
            return {
                "structure_id": hit.structure_id,
                "kp_id": str(card.get("kp_id") or hit.structure_id),
                "title": str(card.get("title") or hit.title),
                "one_liner": str(card.get("one_liner") or ""),
                "traps": traps[:3],
                "coverage_check": [str(x) for x in (card.get("coverage_check") or [])][:4],
            }
    return None


def match_structure(
    text: str, subject: str = "", threshold: float = MATCH_THRESHOLD,
    extra: str = "",
) -> StructureHit | None:
    """题干 → 结构卡。低于阈值或没命中返回 None（**不入组，不是入"其他"组**）。

    返回 None 的含义是"系统不知道这道题属于哪个套路"，它在错题本里
    单独立着；硬塞进一个"其他"组会让家长以为那是同一类题。
    """
    index = _load_index()
    if index is None or not text.strip():
        return None
    ranked = index.rank(text, subject, extra=extra)
    if not ranked:
        return None
    score, card = ranked[0]
    if score < threshold:
        return None
    return StructureHit(
        structure_id=str(card["structure_id"]),
        title=str(card.get("title") or ""),
        score=round(float(score), 4),
    )


@dataclass
class StructureGroup:
    structure_id: str
    title: str
    mistake_ids: list[str]

    @property
    def count(self) -> int:
        return len(self.mistake_ids)


@dataclass(frozen=True)
class ScopeVerdict:
    """G2 术语闸判定：out_of_scope 为命中的超纲词（空元组 = 通过）。"""

    out_of_scope: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.out_of_scope


def scope_whitelist(
    card: dict[str, Any],
    homework_terms: Iterable[str] = (),
    kg_terms: Iterable[str] = (),
) -> dict[str, Any]:
    """G1 输入侧：一张结构卡的白名单（ML-02，交接稿 §9 G1）。

    组装口径 = ``structure_id.prereq[] + 该校作业实际出现概念``：

    - ``terms``：词形放行项——KG 前置链概念名与本校作业已出现的 kp 标签，
      由调用方显式传入（KG 数据 CC BY-NC-SA 不随包分发，缺数据就是空集，
      **不硬造**；k12_kg 前置链的接入点在 ML-05/调用方汇合）；
    - ``corpus``：本卡全文（标题/一句话/骨架/坑/触发条件）——哨兵词出现在
      卡片语料里说明这张卡本就讲它，视为纲内（substring 豁免，无需分词）。

    返回 ``{"terms": set[str], "corpus": str}``，供 ``check_scope`` 消费。
    """
    corpus_parts: list[str] = [
        card.get("title"),
        card.get("one_liner"),
        *(s.get("do") for s in (card.get("skeleton") or []) if isinstance(s, dict)),
        *(t.get("trap") for t in (card.get("traps") or []) if isinstance(t, dict)),
        *(card.get("triggers") or []),
    ]
    terms = {str(t).strip() for t in (*homework_terms, *kg_terms) if str(t).strip()}
    return {
        "terms": terms,
        "corpus": "\n".join(str(p) for p in corpus_parts if p),
    }


@lru_cache(maxsize=1)
def _load_scope_sentinels() -> dict[str, dict[str, tuple[str, ...]]]:
    """超纲哨兵词表（增量种子，见 data/scope-sentinels.json 的 note）。"""
    path = Path(__file__).parent / "data" / "scope-sentinels.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("超纲哨兵词表读取失败 %s: %s（术语闸停用，G3 兜底）", path, exc)
        return {}
    out: dict[str, dict[str, tuple[str, ...]]] = {}
    for band, table in (data.get("bands") or {}).items():
        if not isinstance(table, dict):
            continue
        out[str(band)] = {
            str(subject): tuple(str(t) for t in (terms or []) if str(t))
            for subject, terms in table.items()
        }
    return out


def check_scope(
    text: str,
    whitelist: dict[str, Any],
    band: str = "",
    subject: str = "",
) -> ScopeVerdict:
    """G2 生成侧术语闸（ML-02，交接稿 §9 G2）：命中白名单外哨兵词 → 超纲。

    判定规则：哨兵词（按 band + subject 取）出现在 ``text`` 里，且
    ① 不在白名单 ``terms`` 放行集、② 不在白名单 ``corpus``（卡本就讲它）→ 超纲。
    哨兵表只拦高置信标记，拦不住的不硬拦——诚实口径，别把它当完备词法分析器。
    """
    table = _load_scope_sentinels().get(str(band or "")) or {}
    sentinel_terms: set[str] = set(table.get("*") or ())
    if subject and table.get(str(subject)):
        sentinel_terms |= set(table[str(subject)])
    if not sentinel_terms:
        return ScopeVerdict(out_of_scope=())
    allow = whitelist.get("terms") or set()
    corpus = str(whitelist.get("corpus") or "")
    body = str(text or "")
    hits = tuple(
        term
        for term in sorted(sentinel_terms)
        if term not in allow and term not in corpus and term in body
    )
    return ScopeVerdict(out_of_scope=hits)


def group_mistakes(
    mistakes: Iterable[Any], min_count: int = 3
) -> tuple[list[StructureGroup], list[Any]]:
    """按 `structure_id` 聚合错题。

    返回 `(成组的, 没成组的)`。只有 ≥`min_count` 道同结构的才成组——
    错一次是偶然，错三次才是"这个套路没过关"（PRD P0-6 的验收口径）。
    没有 `structure_id` 的题**原样单独返回**，不合并、不归到"其他"。
    """
    items = list(mistakes)
    buckets: dict[str, list[Any]] = {}
    for m in items:
        sid = str(getattr(m, "structure_id", "") or "")
        if not sid:
            continue
        buckets.setdefault(sid, []).append(m)

    groups: list[StructureGroup] = []
    grouped_ids: set[str] = set()
    for sid, members in buckets.items():
        if len(members) < min_count:
            continue
        groups.append(
            StructureGroup(
                structure_id=sid,
                title=str(getattr(members[0], "structure_title", "") or ""),
                mistake_ids=[str(getattr(m, "id", "")) for m in members],
            )
        )
        grouped_ids.update(groups[-1].mistake_ids)

    loose = [m for m in items if str(getattr(m, "id", "")) not in grouped_ids]
    return groups, loose
