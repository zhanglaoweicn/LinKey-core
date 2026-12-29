"""答案交叉核对（2026-11-18，linktutor 分支）。

一道题解完后，答案不能只信一次生成：用 AgentPlan 里**另外 1-2 个模型**
独立重解（不给它们看主模型的推导，避免"顺着错的走"），再与主答案比对。
核对结果以一段脚注追加在回答末尾，冲突时显著标注——学生看到的是"已核对"
的答案，而不是一个未经复核的结论。

设计取向：
- 失败开放：没有第二个模型、超时、解析失败都只是"未核对"，绝不拦答案。
- 并行 + 整体时限：每个模型 30s、整体不叠加等待（见 ``DEEPTUTOR_K12_VERIFY_TIMEOUT_S``）。
- 结果缓存：同一道题 + 同一份解法只付出一次调用成本。
- 环境开关：``DEEPTUTOR_K12_VERIFY=0`` 关闭（默认开）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from typing import Any

logger = logging.getLogger(__name__)

VERDICT_AGREE = "agree"
VERDICT_DISAGREE = "disagree"
VERDICT_UNCERTAIN = "uncertain"

_CACHE_TTL_S = 7 * 24 * 3600
_CACHE_MAX_ENTRIES = 400
_MAX_VERIFIERS = 2
_MAX_SOLUTION_CHARS = 7000

_SYSTEM_PROMPT = (
    "你是一名独立的学科解题复核员。只依据题目本身独立求解，不要沿用给定的解法思路；"
    "解完后把最终答案与给定解法的最终答案比对。\n"
    "如果题目给出了 A/B/C/D 等选项，必须核对：你的答案是否落在这些选项里。"
    "不在选项里说明题面或选项很可能被 OCR 读错——此时 verdict 填 uncertain、"
    "option_ok 填 false，reason 以「选项中没有该答案，题面可能识别有误」开头。\n"
    "输出严格 JSON（不要 Markdown 代码块）：\n"
    '{"answer": "你的最终答案（选择题只写选项字母）", '
    '"verdict": "agree | disagree | uncertain", '
    '"option_ok": true, '
    '"reason": "不超过 60 字的关键依据；disagree 时指出分歧点"}\n'
    "没有选项的题目 option_ok 填 true。拿不准就填 uncertain，不要猜。"
)


def verification_enabled() -> bool:
    raw = os.getenv("DEEPTUTOR_K12_VERIFY", "1").strip().lower()
    return raw not in {"0", "off", "false", "no", "disabled"}


def _timeout_s() -> float:
    try:
        value = float(os.getenv("DEEPTUTOR_K12_VERIFY_TIMEOUT_S", "30"))
    except ValueError:
        value = 30.0
    return max(8.0, min(90.0, value))


# ---- cache -----------------------------------------------------------------


def _cache_path():
    from deeptutor.runtime.home import get_runtime_home

    return get_runtime_home() / "data" / "verification_cache.json"


def _load_cache() -> dict[str, Any]:
    try:
        p = _cache_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def _save_cache(key: str, value: dict[str, Any]) -> None:
    try:
        data = _load_cache()
        data[key] = value
        if len(data) > _CACHE_MAX_ENTRIES:
            cutoff = time.time() - _CACHE_TTL_S
            data = {
                k: v
                for k, v in data.items()
                if isinstance(v, dict) and float(v.get("at") or 0) >= cutoff
            }
            if len(data) > _CACHE_MAX_ENTRIES:
                newest = sorted(data.items(), key=lambda kv: float(kv[1].get("at") or 0), reverse=True)
                data = dict(newest[:_CACHE_MAX_ENTRIES])
        p = _cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except (OSError, ValueError):
        logger.warning("verification cache write failed", exc_info=True)


def _cache_key(question: str, solution: str, model: str) -> str:
    raw = f"v2|{model}|{question.strip()}|{solution.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


# ---- model candidates ------------------------------------------------------


def _candidate_models(main_model: str) -> list[dict[str, Any]]:
    """Configured models other than the one that just solved, best-effort.

    Reads the LLM service catalog (where AgentPlan's second model lives) and
    resolves each model to a runtime config. Anything that fails to resolve is
    simply not a candidate — verification must never fail a turn.
    """
    try:
        from deeptutor.services.config.model_catalog import get_model_catalog_service
        from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
        from deeptutor.services.model_selection.runtime import llm_config_from_resolved
    except Exception:
        return []

    try:
        catalog = get_model_catalog_service().load()
    except Exception:
        return []

    main = (main_model or "").strip().lower()
    profiles = ((catalog.get("services") or {}).get("llm") or {}).get("profiles") or []

    # 主模型所在的 profile 优先（同一个 AgentPlan 计划里的其他模型），
    # 这样"用别的模型复核"首先落在同一账号、同一计费计划内。
    main_profile = ""
    for profile in profiles:
        if not isinstance(profile, dict):
            continue
        models = [m for m in (profile.get("models") or []) if isinstance(m, dict)]
        if any(str(m.get("model") or "").strip().lower() == main for m in models):
            main_profile = str(profile.get("id") or "")
            break

    seen: set[str] = {main} if main else set()

    def _collect(same_profile_only: bool) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            is_main_profile = str(profile.get("id") or "") == main_profile
            if same_profile_only != is_main_profile:
                continue
            for model in profile.get("models") or []:
                if not isinstance(model, dict):
                    continue
                label = (
                    str(model.get("display_name") or "").strip()
                    or str(model.get("name") or "").strip()
                )
                # 视觉/听写专用模型不适合做纯文本复核
                if any(tag in label for tag in ("视觉", "看图", "听写", "画图")):
                    continue
                model_id = str(model.get("id") or "")
                if not model_id:
                    continue
                try:
                    cfg = llm_config_from_resolved(
                        resolve_llm_runtime_config(
                            catalog,
                            llm_selection={
                                "profile_id": str(profile.get("id") or ""),
                                "model_id": model_id,
                            },
                        )
                    )
                except Exception:
                    continue
                name = str(cfg.model or "").strip()
                if not name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                if not label or re.fullmatch(r"模型\s*\d+", label):
                    label = name
                out.append(
                    {
                        "label": label,
                        "model": name,
                        "profile": str(profile.get("name") or ""),
                        "config": cfg,
                    }
                )
        return out

    out = _collect(True)
    if len(out) < _MAX_VERIFIERS:
        out += _collect(False)
    return out[:_MAX_VERIFIERS]


# ---- one verifier ----------------------------------------------------------


def _parse_payload(raw: str) -> dict[str, str]:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    obj: dict[str, Any] = {}
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            obj = parsed
    except ValueError:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    obj = parsed
            except ValueError:
                obj = {}
    verdict = str(obj.get("verdict") or "").strip().lower()
    verdict = {
        "一致": VERDICT_AGREE,
        "same": VERDICT_AGREE,
        "ok": VERDICT_AGREE,
        "不一致": VERDICT_DISAGREE,
        "different": VERDICT_DISAGREE,
        "分歧": VERDICT_DISAGREE,
        "不确定": VERDICT_UNCERTAIN,
        "unknown": VERDICT_UNCERTAIN,
    }.get(verdict, verdict)
    if verdict not in {VERDICT_AGREE, VERDICT_DISAGREE, VERDICT_UNCERTAIN}:
        verdict = VERDICT_UNCERTAIN
    option_ok = obj.get("option_ok")
    if isinstance(option_ok, str):
        option_ok = option_ok.strip().lower() not in {"false", "0", "no", "否"}
    elif not isinstance(option_ok, bool):
        option_ok = True
    reason = str(obj.get("reason") or "").strip()[:200]
    if "选项中没有" in reason or "不在选项" in reason:
        option_ok = False
    return {
        "verdict": verdict,
        "answer": str(obj.get("answer") or "").strip()[:200],
        "reason": reason,
        "option_ok": bool(option_ok),
        "raw": text[:600],
    }


async def _verify_one(question: str, solution: str, candidate: dict[str, Any]) -> dict[str, Any]:
    cfg = candidate["config"]
    key = _cache_key(question, solution, candidate["model"])
    cached = _load_cache().get(key)
    if isinstance(cached, dict) and float(cached.get("at") or 0) > time.time() - _CACHE_TTL_S:
        return {**cached["result"], "model": candidate["label"], "cached": True}

    from deeptutor.agents.base_agent import BaseAgent

    class _VerifierAgent(BaseAgent):
        """只为 stream_llm 而生的一次性 agent（BaseAgent 是抽象类）。"""

        async def process(self, *_args, **_kwargs):
            raise NotImplementedError("verifier 只经 stream_llm 调用")

    agent = _VerifierAgent(
        module_name="k12_verify",
        agent_name="verifier",
        api_key=getattr(cfg, "api_key", None),
        base_url=getattr(cfg, "base_url", None),
        api_version=getattr(cfg, "api_version", None) or None,
        language="zh",
        binding=getattr(cfg, "binding", None),
    )
    agent.model = candidate["model"]
    user = f"题目：\n{question.strip()}\n\n待核对的解法（只比对最终答案，不要沿用它的思路）：\n{solution[:_MAX_SOLUTION_CHARS]}"
    chunks: list[str] = []
    async for chunk in agent.stream_llm(
        "",
        "",
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
        temperature=0.2,
        max_tokens=900,
        stage="k12_verify",
    ):
        chunks.append(chunk)
    parsed = _parse_payload("".join(chunks))
    result = {
        "verdict": parsed["verdict"],
        "answer": parsed["answer"],
        "reason": parsed["reason"],
        "option_ok": parsed["option_ok"],
    }
    _save_cache(key, {"at": time.time(), "result": result})
    return {**result, "model": candidate["label"], "cached": False}


# ---- aggregate -------------------------------------------------------------


async def cross_check(question: str, solution: str) -> dict[str, Any]:
    """Independently re-solve *question* on peer models and compare answers."""
    question = (question or "").strip()
    solution = (solution or "").strip()
    if not verification_enabled():
        return {"ok": False, "status": "disabled", "verifiers": []}
    if len(question) < 5 or len(solution) < 20:
        return {"ok": False, "status": "skipped", "verifiers": []}

    try:
        from deeptutor.services.llm import get_llm_config

        main_model = str(getattr(get_llm_config(), "model", "") or "")
    except Exception:
        main_model = ""

    candidates = _candidate_models(main_model)
    if not candidates:
        return {"ok": False, "status": "no_peer_model", "verifiers": []}

    per_call = _timeout_s()
    tasks = [
        asyncio.wait_for(_verify_one(question, solution, cand), timeout=per_call)
        for cand in candidates
    ]
    raw = await asyncio.gather(*tasks, return_exceptions=True)

    verifiers: list[dict[str, Any]] = []
    for cand, item in zip(candidates, raw):
        if isinstance(item, BaseException):
            verifiers.append(
                {
                    "model": cand["label"],
                    "verdict": VERDICT_UNCERTAIN,
                    "answer": "",
                    "reason": "复核超时" if isinstance(item, asyncio.TimeoutError) else "复核失败",
                    "error": True,
                }
            )
        elif isinstance(item, dict):
            verifiers.append(item)

    usable = [v for v in verifiers if not v.get("error")]
    if not usable:
        status = "unavailable"
    elif any(v.get("option_ok") is False for v in usable):
        # 复核模型算出的答案不在给定选项里 → 优先怀疑题面/选项被读错。
        status = "suspect"
    elif any(v["verdict"] == VERDICT_DISAGREE for v in usable):
        status = "conflict"
    elif usable and all(v["verdict"] == VERDICT_AGREE for v in usable):
        status = "agreed"
    else:
        status = "uncertain"

    return {
        "ok": status in {"agreed", "conflict", "uncertain", "suspect"},
        "status": status,
        "main_model": main_model,
        "verifiers": verifiers,
    }


def format_footer(result: dict[str, Any]) -> str:
    """The markdown footer appended to a solved answer (empty = nothing to say)."""
    status = str(result.get("status") or "")
    verifiers = [v for v in (result.get("verifiers") or []) if isinstance(v, dict)]
    usable = [v for v in verifiers if not v.get("error")]
    if status == "agreed":
        lines = [f"- ✅ {v['model']}：一致" + (f" · 答案 {v['answer']}" if v.get("answer") else "") for v in usable]
        return "\n\n---\n**🔍 交叉核对**：独立重解与本题答案一致。\n" + "\n".join(lines)
    if status == "suspect":
        lines = []
        for v in usable:
            detail = f"得到 {v['answer']}" if v.get("answer") else "无法落在选项中"
            if v.get("reason"):
                detail += f" — {v['reason']}"
            lines.append(f"- ⚠️ {v['model']}：{detail}")
        return (
            "\n\n---\n**⚠️ 题面或选项可能识别有误**：复核模型独立重解后，答案不在给出的选项里。"
            "先对照原卷核对题干与选项，再采信本题结论。\n"
            + "\n".join(lines)
        )
    if status == "conflict":
        lines = []
        for v in usable:
            if v["verdict"] == VERDICT_DISAGREE:
                detail = f" · 得到 {v['answer']}" if v.get("answer") else ""
                if v.get("reason"):
                    detail += f" — {v['reason']}"
                lines.append(f"- ⚠️ {v['model']}：不一致{detail}")
            else:
                lines.append(f"- ✓ {v['model']}：一致")
        return (
            "\n\n---\n**🔍 交叉核对发现分歧**：独立重解没有得到相同答案，"
            "先别急着抄结论，对照上面的分歧点核对关键一步。\n"
            + "\n".join(lines)
        )
    if status == "uncertain":
        lines = [f"- ❔ {v['model']}：无法确认" + (f"（{v['reason']}）" if v.get("reason") else "") for v in usable]
        return "\n\n---\n**🔍 交叉核对**：独立重解未能确认答案，建议以老师讲解为准。\n" + "\n".join(lines)
    return ""


async def verify_and_publish(
    context: Any,
    stream: Any,
    answer: str,
    *,
    source: str = "chat",
    stage: str = "responding",
) -> None:
    """Run the cross-check and append its footer to the turn's answer.

    Called after the solve loop has finished. The footer is emitted as ordinary
    content before the turn completes, so it persists with the message; a
    failure only logs and leaves the answer untouched.
    """
    try:
        result = await cross_check(str(getattr(context, "user_message", "") or ""), answer)
        footer = format_footer(result)
        if not footer:
            return
        if result.get("status") != "agreed":
            logger.info("k12 cross-check: %s (%s)", result.get("status"), answer[:60])
        await stream.content(
            footer,
            source=source,
            stage=stage,
            metadata={"trace_kind": "verification", "verification_status": result.get("status")},
        )
    except Exception:
        logger.warning("k12 cross-check failed", exc_info=True)


__all__ = [
    "VERDICT_AGREE",
    "VERDICT_DISAGREE",
    "VERDICT_UNCERTAIN",
    "cross_check",
    "format_footer",
    "verification_enabled",
    "verify_and_publish",
]
