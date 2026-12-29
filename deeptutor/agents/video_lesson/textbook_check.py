"""Deterministic textbook-grounding checks for knowledge micro-lessons.

Runs alongside content_check / kg_check before TTS/build. Conservative by design:

- only meaningful when the lesson's knowledge point has matched textbook evidence
  (`textbook_refs`: book/chapter/section/pages/quote coming from the parsed textbook index);
- measures how much of the textbook quote's character bigrams appear in the lesson
  script (a cheap, deterministic proxy for "紧扣教材"), and reports whether the
  required provenance is complete;
- missing evidence (`no_evidence`) is a warning by default and not an error;
- low overlap is a warning by default and an error only when
  ``TEXTBOOK_LESSON_GATE_STRICT=1`` so a failed lesson gets one repair round;
- never invents textbook content and never touches the network.
"""

from __future__ import annotations

from .diagnostics import diag as _diag
from .spec_strings import flatten_spec_text as spec_text

import os
import re
import unicodedata
from typing import Any

_PUNCT_RE = re.compile(r"[\s\W_]+", re.UNICODE)


def enabled() -> bool:
    return os.environ.get("TEXTBOOK_LESSON_GATE_ENABLED", "1").strip() not in {
        "0", "false", "False", "no",
    }


def strict() -> bool:
    return os.environ.get("TEXTBOOK_LESSON_GATE_STRICT", "0").strip() in {
        "1", "true", "True", "yes",
    }


def require_evidence() -> bool:
    return os.environ.get("TEXTBOOK_LESSON_REQUIRE_EVIDENCE", "0").strip() in {
        "1", "true", "True", "yes",
    }


def min_quote_coverage() -> float:
    try:
        return max(0.0, float(os.environ.get("TEXTBOOK_QUOTE_MIN_COVERAGE", "0.06") or 0.06))
    except ValueError:
        return 0.06


def _norm(value: Any) -> str:
    return _PUNCT_RE.sub("", unicodedata.normalize("NFKC", str(value or "")).lower())


def _bigrams(text: Any) -> set[str]:
    norm = _norm(text)
    if len(norm) < 2:
        return {norm} if norm else set()
    return {norm[i:i + 2] for i in range(len(norm) - 1)}


def _coverage(source: Any, target: Any) -> float:
    src, dst = _bigrams(source), _bigrams(target)
    if not src or not dst:
        return 0.0
    return len(src & dst) / len(src)


def clean_refs(refs: Any, *, max_refs: int = 2) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(refs, list):
        return out
    for raw in refs[:max_refs]:
        if not isinstance(raw, dict):
            continue
        quote = str(raw.get("quote") or raw.get("excerpt") or "").strip()
        row = {
            "book_id": str(raw.get("book_id") or ""),
            "book_title": str(raw.get("book_title") or ""),
            "chapter_title": str(raw.get("chapter_title") or ""),
            "section_id": str(raw.get("section_id") or ""),
            "section_title": str(raw.get("section_title") or ""),
            "pages": raw.get("pages") if isinstance(raw.get("pages"), list) else [],
            "quote": quote,
        }
        if any(v for v in row.values()):
            out.append(row)
    return out


def assess_textbook_grounding(
    text: str,
    *,
    refs: Any,
    card: dict[str, Any] | None = None,
    min_coverage: float | None = None,
) -> dict[str, Any]:
    """Deterministic grounding assessment (no AI): status + coverage numbers."""
    threshold = min_quote_coverage() if min_coverage is None else float(min_coverage)
    clean = clean_refs(refs)
    if not clean:
        return {
            "status": "no_evidence",
            "score": 0.0,
            "quote_coverage": 0.0,
            "card_coverage": 0.0,
            "refs_count": 0,
            "min_coverage": threshold,
            "issues": ["教材证据缺失：该知识点未匹配到已解析教材"],
        }
    quote_coverages: list[float] = []
    missing_quote = 0
    for ref in clean:
        quote = str(ref.get("quote") or "")
        if len(quote.strip()) < 12:
            missing_quote += 1
            continue
        quote_coverages.append(_coverage(quote, text))
    best = max(quote_coverages) if quote_coverages else 0.0
    issues: list[str] = []
    if missing_quote:
        issues.append(f"教材证据缺少可核对的原文摘录（{missing_quote} 条）")
    if not quote_coverages:
        issues.append("教材引用摘录过短，无法核对原文贴合度")
    elif best < threshold:
        issues.append(
            f"教材原文核心词覆盖偏低（{best:.2f} < {threshold:.2f}），可能未紧扣教材"
        )
    card_cov = 0.0
    if isinstance(card, dict):
        card_text = " ".join(
            [
                str(card.get("title") or ""),
                str(card.get("definition") or ""),
                " ".join(str(x) for x in (card.get("key_points") or [])),
            ]
        )
        card_cov = _coverage(card_text, text)
    status = "grounded" if quote_coverages and best >= threshold else "low_overlap"
    return {
        "status": status,
        "score": round(best, 4),
        "quote_coverage": round(best, 4),
        "card_coverage": round(card_cov, 4),
        "refs_count": len(clean),
        "min_coverage": threshold,
        "issues": issues,
    }


def check_textbook_consistency(
    spec: dict[str, Any],
    *,
    refs: Any,
    card: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Return diagnostics (severity error/warning) for capability repair loop."""
    if not isinstance(spec, dict) or not enabled():
        return []
    clean = clean_refs(refs)
    text = spec_text(spec)
    if not clean:
        if require_evidence():
            return [_diag(
                "error",
                "textbook-refs-missing",
                "spec",
                "该知识点没有匹配到教材证据（textbook_refs 为空）；"
                "如开启教材门禁，请补充教材对齐后再生成。",
            )]
        return []
    issues = assess_textbook_grounding(text, refs=clean, card=card)
    if issues["status"] != "grounded":
        severity = "error" if strict() else "warning"
        return [_diag(
            severity,
            "textbook-quote-low-overlap",
            "spec",
            "；".join(issues["issues"]) or "教材贴合度不足",
        )]
    return []
