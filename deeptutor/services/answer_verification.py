"""Cross-validation helpers: standard-answer anchor, official-source check, Socratic follow-ups.

Three product promises this module makes explicit:
- An answer-key answer (教辅标准答案) is a *known anchor*: models receive it as a
  reference and the final card compares the proposed solution against it instead
  of letting a model silently overrule the key.
- Official-source checking is optional and failure-open: if search is not
  configured, the caller gets an explicit ``unavailable/skipped`` status rather
  than a fabricated verification claim.
- Follow-up questions are generated from the actual solution steps so learners
  are invited to explain/check the next step instead of receiving only a final
  answer.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable
from urllib.parse import urlparse

OFFICIAL_DOMAINS = (
    "pep.com.cn",
    "moe.gov.cn",
    "smartedu.cn",
    "people.com.cn",
    "xinhuanet.com",
    "cnki.net",
)
OFFICIAL_SUFFIXES = (".gov.cn", ".edu.cn")


def _strip_latex_and_punct(text: Any) -> str:
    raw = str(text or "").strip().lower()
    raw = raw.replace("$", "").replace("\\(", "").replace("\\)", "")
    raw = re.sub(r"\\d?frac\{(-?\d+)\}\{(-?\d+)\}", r"\1/\2", raw)
    raw = re.sub(r"\\[a-zA-Z]+", "", raw)
    raw = raw.replace("，", ",").replace("；", ";").replace("：", ":")
    raw = re.sub(r"[\s\u3000]+", "", raw)
    return raw.rstrip("。.;；")


def answer_candidate_from_solution(solution_text: str) -> str:
    """Best-effort final-answer line from a solution (used for anchor checks)."""
    raw = str(solution_text or "")
    hits = re.findall(
        r"(?:最终答案|参考答案|正确答案|答案|答)\s*[:：]\s*([^\n]{1,160})",
        raw,
    )
    if hits:
        return hits[-1].strip()[:160]
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    return (lines[-1] if lines else "")[:160]


def _number_value(token: str) -> float | None:
    try:
        if token.endswith("%"):
            return float(token[:-1]) / 100.0
        if "/" in token:
            num, den = token.split("/", 1)
            if float(den) == 0:
                return None
            return float(num) / float(den)
        return float(token)
    except (TypeError, ValueError):
        return None


def _choice_letters(text: Any) -> list[str]:
    norm = str(text or "").upper()
    # Prefer an explicit letter or a set of A-D/B-H letters near the start.
    explicit = re.findall(r"(?<![A-Z])([A-H])(?![A-Z])", norm)
    if not explicit:
        return []
    if len(explicit) == 1:
        return explicit
    # Multiple letters: keep unique letters in first-seen order; only treat as a
    # choice answer if the raw text is short / choice-like.
    if len(norm) <= 40:
        return list(dict.fromkeys(explicit))[:4]
    return []


def _canonical_answer(text: Any) -> str:
    raw = _strip_latex_and_punct(text)
    # Strip common leading labels / punctuation artifacts.
    raw = re.sub(r"^(?:最终答案|参考答案|正确答案|答案|答)[:：]?", "", raw)
    letters = _choice_letters(raw)
    raw_letters = set(re.findall(r"[a-d]", raw))
    if letters and (len(raw) <= 24 or len(letters) == len(raw_letters)):
        return "choice:" + "".join(sorted(set(letters)))
    # Numeric core (before parenthetical equivalence notes).
    core = re.split(r"[（(]", raw, maxsplit=1)[0]
    tokens = re.findall(r"-?\d+/\d+|-?\d+(?:\.\d+)?%?", core)
    values = []
    for token in tokens:
        value = _number_value(token)
        if value is not None:
            values.append(round(value, 6))
    if values and len(values) == len(tokens):
        return "num:" + ",".join(f"{v:g}" for v in values)
    return "text:" + raw[:120]


def compare_answers(a: Any, b: Any) -> bool | None:
    """Compare two answer strings; None when either side has no usable answer."""
    ca, cb = _canonical_answer(a), _canonical_answer(b)
    if ca in {"", "text:"} or cb in {"", "text:"}:
        return None
    if ca in {"choice:", "num:"} or cb in {"choice:", "num:"}:
        return ca == cb
    return ca == cb


# Reference verification only. Practice scoring keeps its existing contract.
_SCALES = {
    "length": {1: "mm 毫米", 10: "cm 厘米", 100: "dm 分米", 1000: "m 米", 1000000: "km 千米 公里"},
    "area": {1: "mm2 平方毫米", 100: "cm2 平方厘米", 1000000: "m2 平方米"},
    "mass": {1: "mg 毫克", 1000: "g 克", 1000000: "kg 千克 公斤"},
    "time": {1: "s 秒", 60: "min 分钟", 3600: "h 小时"},
    "current": {1: "mA 毫安", 1000: "A 安 安培"},
    "force": {1: "N 牛 牛顿", 1000: "kN 千牛"},
    "speed": {5: "km/h 千米/时 千米/小时", 18: "m/s 米/秒"},
    "acceleration": {1: "m/s2 米/秒2"},
}
_UNITS = {u: (dim, k) for dim, scales in _SCALES.items()
          for k, names in scales.items() for u in names.split()}


def _quantity(raw):
    from fractions import Fraction
    text = unicodedata.normalize("NFKC", str(raw)).strip().rstrip("。").strip("$ ")
    text = text.replace("−", "-").replace("^2", "2")
    match = re.fullmatch(r"([+-]?(?:\d{1,30}(?:\.\d{1,30})?|\.\d{1,30}))\s*(\S{1,10})", text)
    if match and match[2] in _UNITS:
        dimension, factor = _UNITS[match[2]]
        return dimension, Fraction(match[1]) * factor
    return None


def compare_reference(a: Any, b: Any) -> bool | None:
    """Compare simple explicit quantities without guessing omitted units."""
    left, right = _quantity(a), _quantity(b)
    if left is not None or right is not None:
        if left is None or right is None:
            return None
        return left == right
    return compare_answers(a, b)


def build_standard_anchor(
    *,
    standard_answer: str,
    standard_answer_source: str = "",
    solution_text: str = "",
    model_answers: list[str] | None = None,
    solution_candidate: str = "",
) -> dict[str, Any]:
    """Compare a provided answer-key answer with the solution and model answers."""
    standard = str(standard_answer or "").strip()
    if not standard:
        return {"provided": False, "status": "missing", "source": str(standard_answer_source or "")}
    candidate = str(solution_candidate or "").strip() or answer_candidate_from_solution(solution_text)
    solution_match = compare_reference(standard, candidate) if candidate else None
    model_matches = []
    for raw in model_answers or []:
        value = str(raw or "").strip()
        if not value:
            continue
        model_matches.append({
            "answer": value[:200],
            "matches_standard": compare_reference(standard, value),
        })
    if solution_match is False:
        status = "mismatch"
    elif solution_match is True:
        status = "match"
    else:
        status = "unknown"
    conflict_models = [row for row in model_matches if row["matches_standard"] is False]
    return {
        "provided": True,
        "status": status,
        "answer": standard[:200],
        "source": str(standard_answer_source or "").strip()[:120],
        "solution_candidate": candidate[:200],
        "solution_matches": solution_match,
        "model_matches": model_matches,
        "models_match_standard": (
            False if conflict_models else True if model_matches and all(
                row["matches_standard"] is True for row in model_matches
            ) else None
        ),
        "conflict_models": len(conflict_models),
    }


def _domain(url: str) -> str:
    try:
        return urlparse(str(url or "")).netloc.lower()
    except Exception:  # noqa: BLE001
        return ""


def is_official_domain(url: str) -> bool:
    host = _domain(url)
    if not host:
        return False
    return any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_DOMAINS) or any(
        host.endswith(suffix) for suffix in OFFICIAL_SUFFIXES
    )


def _citation_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in ("citations", "search_results"):
        raw = payload.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw[:12]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "")
            title = str(item.get("title") or "")
            snippet = str(item.get("snippet") or item.get("content") or "")
            if not url and not title:
                continue
            rows.append({
                "url": url,
                "title": title[:160],
                "snippet": snippet[:360],
                "official": is_official_domain(url),
            })
    # Dedup by URL/title; official rows first, then preserve provider order.
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: 0 if r["official"] else 1):
        key = row["url"] or row["title"]
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out[:8]


def check_official_sources(
    question_text: str,
    standard_answer: str = "",
    *,
    subject: str = "",
    search_fn: Callable[..., dict[str, Any]] | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Optional web-search check; never raises and never claims unverified success.

    ``search_fn`` is injectable for tests and for callers that already resolved
    a provider. Without a configured search provider the result is explicitly
    ``unavailable``/``skipped``.
    """
    text = str(question_text or "").strip()
    if not text:
        return {"status": "skipped", "reason": "empty_question", "citations": [], "official_hits": []}
    final_query = str(query or "").strip()
    if not final_query:
        subject_label = {"math": "数学", "physics": "物理", "chemistry": "化学", "biology": "生物"}.get(
            str(subject or ""), ""
        )
        stub = " ".join(text.split())[:120]
        final_query = f"{subject_label} {stub} 标准答案 解析 site:pep.com.cn OR site:edu.cn"
    fn = search_fn
    if fn is None:
        try:
            from deeptutor.services.search import web_search

            fn = web_search
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "unavailable",
                "reason": f"search_import_failed:{type(exc).__name__}",
                "query": final_query,
                "citations": [],
                "official_hits": [],
                "provider": "",
            }
    try:
        payload = fn(final_query)
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "unavailable",
            "reason": f"search_failed:{type(exc).__name__}",
            "query": final_query,
            "citations": [],
            "official_hits": [],
            "provider": "",
        }
    payload = payload if isinstance(payload, dict) else {}
    try:
        from deeptutor.services.search import web_search as _unused  # noqa: F401
    except Exception:  # noqa: BLE001
        pass
    citations = _citation_rows(payload)
    official_hits = [row for row in citations if row["official"]]
    standard_norm = _canonical_answer(standard_answer) if standard_answer else ""
    standard_token = standard_norm.split(":", 1)[-1].lower() if standard_norm else ""
    for row in citations:
        snippet = _strip_latex_and_punct(f"{row.get('title', '')} {row.get('snippet', '')}")
        row["contains_answer"] = bool(
            standard_token and standard_norm not in {"text:"} and standard_token in snippet
        )
    if official_hits:
        status = "official_hit"
    elif citations:
        status = "no_official_hit"
    else:
        status = "no_results"
    return {
        "status": status,
        "query": final_query,
        "provider": str(payload.get("provider") or ""),
        "answer": str(payload.get("answer") or "")[:600],
        "citations": citations,
        "official_hits": official_hits[:5],
        "standard_answer_mentioned": any(row.get("contains_answer") for row in citations),
    }


def suggest_followups(
    question_text: str,
    solution_text: str = "",
    *,
    subject: str = "",
    steps: list[dict[str, Any]] | None = None,
    limit: int = 4,
) -> list[dict[str, str]]:
    """Socratic follow-up prompts grounded in the solution's steps."""
    steps = steps if isinstance(steps, list) else []
    step_texts = [
        " ".join(str(s.get(k) or "").strip() for k in ("claim", "expression", "result") if str(s.get(k) or "").strip())
        for s in steps
        if isinstance(s, dict)
    ]
    step_texts = [t for t in step_texts if t]
    if not step_texts and solution_text:
        for line in solution_text.splitlines():
            line = re.sub(r"^\s*(?:第?\s*\d+\s*[.、．:：)]|[-*•])\s*", "", line).strip()
            if len(line) >= 6:
                step_texts.append(line)
            if len(step_texts) >= 5:
                break
    prompts: list[dict[str, str]] = []

    def add(label: str, prompt: str, focus: str) -> None:
        if len(prompts) >= limit:
            return
        if any(item["prompt"] == prompt for item in prompts):
            return
        prompts.append({"id": f"f{len(prompts) + 1}", "label": label, "prompt": prompt, "focus": focus})

    if step_texts:
        first = step_texts[0][:70]
        add("先复述第一步", f"先不要看后面的答案：这一步为什么这样做？请用自己的话说说「{first}」的依据。", "第1步依据")
    if len(step_texts) >= 2:
        second = step_texts[1][:70]
        add("这一步从哪来", f"「{second}」这一步是从上一步的哪个条件或公式推出来的？", "第2步连接")
    # Subject-aware nudge is placed early so it survives a small prompt budget.
    if str(subject or "").lower() == "physics":
        add("物理情景", "先画受力/运动过程图：每个阶段物体受什么力、速度怎样变化？", "物理情景")
    add("检查关键条件", "题目里哪个条件决定了这一步？如果把其中一个条件改掉，结论会怎么变？", "关键条件")
    add("找易错点", "这道题最容易在哪一步出错？你会用什么方法快速检查自己的答案？", "易错点")
    add("反向验证", "能否把答案代回原题/用另一种方法估算，验证答案是否合理？", "反向验证")
    return prompts[:limit]


__all__ = [
    "OFFICIAL_DOMAINS",
    "answer_candidate_from_solution",
    "build_standard_anchor",
    "check_official_sources",
    "compare_answers",
    "is_official_domain",
    "suggest_followups",
]
