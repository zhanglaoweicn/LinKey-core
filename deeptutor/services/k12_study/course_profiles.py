"""Course-level assessment profiles (题构 / 判分 / 证据门槛 / 题源).

A profile is a *course strategy*, not a system-wide constant.  Math, physics
and the other science subjects ship active presets so the existing K12 flow can
use them immediately; unknown or unconfirmed subjects fall back to an advisory
conservative blueprint (9 客观 + 1 简答) and must not award formal mastery until
the profile is confirmed and set active.

Only this module owns the defaults and validation.  Storage is a small JSON
override file under ``<runtime home>/data/user/settings/course_profiles.json``;
built-in presets stay in code so a fresh install always has a safe fallback.
"""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
from typing import Any

SUBJECT_ALIASES = {
    "math": "math",
    "mathematics": "math",
    "数学": "math",
    "physics": "physics",
    "物理": "physics",
    "chemistry": "chemistry",
    "化学": "chemistry",
    "biology": "biology",
    "生物": "biology",
    "chinese": "chinese",
    "语文": "chinese",
    "english": "english",
    "英语": "english",
    "history": "history",
    "历史": "history",
    "geography": "geography",
    "地理": "geography",
    "politics": "politics",
    "political": "politics",
    "政治": "politics",
    "道德与法治": "politics",
    "science": "science",
    "科学": "science",
}

SCORING_KINDS = {
    "auto",
    "rule",
    "rubric",
    "human_confirm",
    "observation",
    "code_run",
}

CORE_ERROR_TAXONOMY = [
    "概念不清",
    "审题偏差",
    "步骤断裂",
    "方法选择错误",
    "计算不稳",
    "表达不清",
    "记忆不牢",
    "迁移困难",
    "注意力或启动困难",
    "假装会了",
    "提示依赖",
    "前置知识断层",
]

_MODE_RULES: dict[str, dict[str, Any]] = {
    "objective": {"kind": "auto", "counts_as_evidence": True, "manual_confirm": False},
    "short_answer": {"kind": "rule", "counts_as_evidence": True, "manual_confirm": False},
    "translation": {"kind": "rule", "counts_as_evidence": True, "manual_confirm": False},
    "proof": {"kind": "rubric", "counts_as_evidence": True, "manual_confirm": True},
    "experiment": {"kind": "human_confirm", "counts_as_evidence": True, "manual_confirm": True},
    "oral": {"kind": "observation", "counts_as_evidence": True, "manual_confirm": True},
    "writing": {"kind": "rubric", "counts_as_evidence": True, "manual_confirm": True},
    "coding": {"kind": "code_run", "counts_as_evidence": True, "manual_confirm": False},
    "creative_work": {"kind": "rubric", "counts_as_evidence": True, "manual_confirm": True},
    "portfolio": {"kind": "rubric", "counts_as_evidence": True, "manual_confirm": True},
    "practical_task": {"kind": "human_confirm", "counts_as_evidence": True, "manual_confirm": True},
}

# (discipline, profile_status, mix)
_BUILTIN_MIX: dict[str, tuple[str, str, dict[str, int]]] = {
    "math": ("math", "active", {"objective": 6, "short_answer": 3, "proof": 1}),
    "physics": ("science-lab", "active", {"objective": 6, "short_answer": 3, "experiment": 1}),
    "chemistry": ("science-lab", "active", {"objective": 6, "short_answer": 3, "experiment": 1}),
    "biology": ("science-lab", "active", {"objective": 6, "short_answer": 3, "experiment": 1}),
    "chinese": ("language", "needs_confirmation", {"objective": 5, "short_answer": 2, "oral": 2, "writing": 1}),
    "english": ("language-en", "needs_confirmation", {"objective": 5, "translation": 3, "oral": 2}),
    "history": ("humanities", "needs_confirmation", {"objective": 6, "short_answer": 3, "oral": 1}),
    "geography": ("humanities", "needs_confirmation", {"objective": 6, "short_answer": 3, "oral": 1}),
    "politics": ("humanities", "needs_confirmation", {"objective": 6, "short_answer": 3, "oral": 1}),
    "science": ("science-lab", "needs_confirmation", {"objective": 6, "short_answer": 3, "experiment": 1}),
}

_BUILTIN_ORDER = [
    "math",
    "physics",
    "chemistry",
    "biology",
    "chinese",
    "english",
    "history",
    "geography",
    "politics",
    "science",
]


class CourseProfileError(ValueError):
    """Raised when a course profile payload is invalid or contradictory."""


def normalize_subject(subject: str | None) -> str:
    raw = str(subject or "").strip()
    if not raw:
        return ""
    return SUBJECT_ALIASES.get(raw.lower(), SUBJECT_ALIASES.get(raw, raw.lower()))


def _profiles_path(home: str | os.PathLike | None = None) -> Path:
    base = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
    path = base / "data" / "user" / "settings" / "course_profiles.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _read_overrides(home: str | os.PathLike | None = None) -> dict[str, Any]:
    path = _profiles_path(home)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    profiles = data.get("profiles") if isinstance(data, dict) else None
    return profiles if isinstance(profiles, dict) else {}


def _write_overrides(profiles: dict[str, Any], home: str | os.PathLike | None = None) -> None:
    path = _profiles_path(home)
    path.write_text(
        json.dumps({"schema": "course-profiles-v1", "profiles": profiles}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _scoring_map(mix: dict[str, int] | None = None) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for mode in sorted((mix or {}).keys()):
        rule = _MODE_RULES.get(mode)
        if rule:
            result[mode] = deepcopy(rule)
    return result


def _manual_modes(scoring: dict[str, Any]) -> list[str]:
    return sorted(
        mode
        for mode, rule in (scoring or {}).items()
        if isinstance(rule, dict) and bool(rule.get("manual_confirm"))
    )


def _build_profile(
    subject: str,
    discipline: str,
    profile_status: str,
    mix: dict[str, int],
) -> dict[str, Any]:
    mix_copy = {str(k): int(v) for k, v in mix.items()}
    scoring = _scoring_map(mix_copy)
    return {
        "subject": subject,
        "discipline": discipline,
        "profile_status": profile_status,
        "authorization": "authoritative" if profile_status == "active" else "advisory",
        "default_assessment_blueprint": {
            "total": sum(mix_copy.values()),
            "mix": mix_copy,
            "variants": {},
        },
        "assessment_modes": sorted(mix_copy.keys()),
        "scoring_model": scoring,
        "evidence_requirements": {
            "min_items": 5,
            "min_accuracy": 0.8,
            "require_retell": True,
            "manual_confirm_modes": _manual_modes(scoring),
        },
        "constraints": {
            "manual_confirm_modes": _manual_modes(scoring),
        },
        "error_taxonomy": {"core": list(CORE_ERROR_TAXONOMY)},
        "source": "builtin",
    }


def _default_profile(subject: str) -> dict[str, Any]:
    mix = {"objective": 9, "short_answer": 1}
    profile = _build_profile(subject or "other", "generic", "needs_confirmation", mix)
    profile["source"] = "default"
    return profile


def _builtin_profile(subject: str) -> dict[str, Any]:
    spec = _BUILTIN_MIX.get(subject)
    if not spec:
        return _default_profile(subject)
    discipline, status, mix = spec
    return _build_profile(subject, discipline, status, mix)


def validate_course_profile(profile: dict[str, Any]) -> list[str]:
    """Return a list of human-readable contradictions; empty means valid."""
    errors: list[str] = []
    if not isinstance(profile, dict):
        return ["profile must be an object"]
    blueprint = profile.get("default_assessment_blueprint")
    if not isinstance(blueprint, dict):
        return ["default_assessment_blueprint is required"]
    try:
        total = int(blueprint.get("total") or 0)
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        errors.append("blueprint.total must be a positive integer")
    mix = blueprint.get("mix")
    if not isinstance(mix, dict) or not mix:
        errors.append("blueprint.mix must be a non-empty mapping")
        mix = {}
    clean_mix: dict[str, int] = {}
    for mode, count in mix.items():
        if not isinstance(mode, str) or not mode.strip():
            errors.append("blueprint.mix contains an empty mode")
            continue
        if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
            errors.append(f"blueprint.mix.{mode} must be a positive integer")
            continue
        clean_mix[mode] = count
    if total > 0 and clean_mix and sum(clean_mix.values()) != total:
        errors.append(
            f"blueprint.mix sums to {sum(clean_mix.values())}, expected total {total}"
        )

    scoring = profile.get("scoring_model")
    if not isinstance(scoring, dict) or not scoring:
        errors.append("scoring_model is required")
        scoring = {}
    for mode in clean_mix:
        rule = scoring.get(mode)
        if not isinstance(rule, dict):
            errors.append(f"missing scoring_model rule for {mode}")
            continue
        kind = str(rule.get("kind") or "")
        if kind not in SCORING_KINDS:
            errors.append(f"scoring_model.{mode}.kind is invalid: {kind or 'missing'}")
        if not isinstance(rule.get("counts_as_evidence"), bool):
            errors.append(f"scoring_model.{mode}.counts_as_evidence must be boolean")
        if not isinstance(rule.get("manual_confirm"), bool):
            errors.append(f"scoring_model.{mode}.manual_confirm must be boolean")
        if kind == "observation" and rule.get("counts_as_evidence") and not rule.get("manual_confirm"):
            errors.append(f"scoring_model.{mode}: observation must require manual_confirm")

    requirements = profile.get("evidence_requirements")
    if not isinstance(requirements, dict):
        errors.append("evidence_requirements is required")
    else:
        try:
            min_items = int(requirements.get("min_items") or 0)
        except (TypeError, ValueError):
            min_items = 0
        if min_items <= 0:
            errors.append("evidence_requirements.min_items must be a positive integer")
        try:
            min_accuracy = float(requirements.get("min_accuracy") or 0)
        except (TypeError, ValueError):
            min_accuracy = 0
        if not 0 < min_accuracy <= 1:
            errors.append("evidence_requirements.min_accuracy must be between 0 and 1")
        if total > 0 and min_items > total:
            errors.append(
                f"evidence_requirements.min_items ({min_items}) exceeds blueprint.total ({total})"
            )
        if not isinstance(requirements.get("require_retell"), bool):
            errors.append("evidence_requirements.require_retell must be boolean")
        manual = requirements.get("manual_confirm_modes")
        if manual is not None and not isinstance(manual, list):
            errors.append("evidence_requirements.manual_confirm_modes must be a list")
        elif isinstance(manual, list):
            unknown = [m for m in manual if m not in clean_mix]
            if unknown:
                errors.append(f"manual_confirm_modes includes modes outside mix: {unknown}")

    status = str(profile.get("profile_status") or "")
    if status not in {"active", "inferred", "needs_confirmation", "pending-config"}:
        errors.append(f"profile_status is invalid: {status or 'missing'}")
    return errors


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _normalize_loaded(profile: dict[str, Any]) -> dict[str, Any]:
    normalized = deepcopy(profile)
    blueprint = normalized.get("default_assessment_blueprint")
    if isinstance(blueprint, dict):
        mix = blueprint.get("mix") if isinstance(blueprint.get("mix"), dict) else {}
        clean_mix: dict[str, int] = {}
        for mode, count in mix.items():
            try:
                n = int(count)
            except (TypeError, ValueError):
                n = 0
            if n > 0:
                clean_mix[str(mode)] = n
        blueprint["mix"] = clean_mix
        if not blueprint.get("total"):
            blueprint["total"] = sum(clean_mix.values())
    normalized["assessment_modes"] = sorted(
        (normalized.get("default_assessment_blueprint") or {}).get("mix", {}).keys()
    )
    scoring = normalized.get("scoring_model") if isinstance(normalized.get("scoring_model"), dict) else {}
    for mode in normalized["assessment_modes"]:
        if mode not in scoring and mode in _MODE_RULES:
            scoring[mode] = deepcopy(_MODE_RULES[mode])
    normalized["scoring_model"] = scoring
    requirements = normalized.get("evidence_requirements")
    if not isinstance(requirements, dict):
        requirements = {}
        normalized["evidence_requirements"] = requirements
    requirements.setdefault("min_items", 5)
    requirements.setdefault("min_accuracy", 0.8)
    requirements.setdefault("require_retell", True)
    manual = _manual_modes(scoring)
    requirements["manual_confirm_modes"] = sorted(
        {str(m) for m in (requirements.get("manual_confirm_modes") or []) if str(m)} | set(manual)
    )
    constraints = normalized.get("constraints")
    if not isinstance(constraints, dict):
        constraints = {}
        normalized["constraints"] = constraints
    constraints["manual_confirm_modes"] = list(requirements["manual_confirm_modes"])
    normalized["error_taxonomy"] = normalized.get("error_taxonomy") or {"core": list(CORE_ERROR_TAXONOMY)}
    status = str(normalized.get("profile_status") or "needs_confirmation")
    normalized["profile_status"] = status
    normalized["authorization"] = "authoritative" if status == "active" else "advisory"
    normalized.setdefault("subject", "")
    normalized.setdefault("discipline", "generic")
    normalized.setdefault("source", "custom")
    return normalized


def resolve_course_profile(
    subject: str | None,
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    clean = normalize_subject(subject)
    overrides = _read_overrides(home)
    if clean and isinstance(overrides.get(clean), dict):
        base = _builtin_profile(clean)
        merged = _deep_merge(base, overrides[clean])
        merged["subject"] = clean
        profile = _normalize_loaded(merged)
        errors = validate_course_profile(profile)
        if errors:
            profile["profile_status"] = "needs_confirmation"
            profile["authorization"] = "advisory"
            profile["validation_errors"] = errors
        else:
            profile.pop("validation_errors", None)
        return profile
    return _normalize_loaded(_builtin_profile(clean or "other"))


def list_course_profiles(home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    overrides = _read_overrides(home)
    subjects = list(_BUILTIN_ORDER)
    for subject in overrides:
        clean = normalize_subject(subject)
        if clean and clean not in subjects:
            subjects.append(clean)
    return [resolve_course_profile(subject, home=home) for subject in subjects]


def update_course_profile(
    subject: str,
    patch: dict[str, Any],
    home: str | os.PathLike | None = None,
) -> dict[str, Any]:
    clean = normalize_subject(subject)
    if not clean:
        raise CourseProfileError("subject is required")
    if not isinstance(patch, dict):
        raise CourseProfileError("profile patch must be an object")
    current = resolve_course_profile(clean, home=home)
    # Runtime-only fields are derived; never persist stale copies of them.
    for derived in ("authorization", "validation_errors", "assessment_modes"):
        current.pop(derived, None)
    merged = _deep_merge(current, patch)
    merged["subject"] = clean
    if "profileStatus" in patch and "profile_status" not in patch:
        merged["profile_status"] = patch["profileStatus"]
    profile = _normalize_loaded(merged)
    errors = validate_course_profile(profile)
    if errors:
        raise CourseProfileError("; ".join(errors))
    overrides = _read_overrides(home)
    stored = deepcopy(profile)
    for derived in ("authorization", "assessment_modes"):
        stored.pop(derived, None)
    stored["source"] = "custom"
    overrides[clean] = stored
    _write_overrides(overrides, home=home)
    return resolve_course_profile(clean, home=home)


def is_authoritative(profile: dict[str, Any] | None) -> bool:
    return bool(
        isinstance(profile, dict)
        and profile.get("profile_status") == "active"
        and profile.get("authorization") == "authoritative"
    )




# Assessment-mode names → the question pipeline's canonical six-type taxonomy.
_PIPELINE_TYPE_BY_MODE = {
    "objective": "choice",
    "short_answer": "short_answer",
    "proof": "written",
    "experiment": "written",
    "oral": "short_answer",
    "writing": "written",
    "translation": "short_answer",
    "coding": "coding",
    "creative_work": "written",
    "portfolio": "written",
    "practical_task": "written",
}


def pipeline_question_plan(
    subject: str | None,
    num_questions: int,
    home: str | os.PathLike | None = None,
) -> tuple[list[str], dict[str, int]] | None:
    """Scale a course profile blueprint to the requested count.

    Returns ``(question_types, per_type_counts)`` in QuestionPipeline's
    canonical taxonomy, or ``None`` when the course profile is not confirmed
    (advisory profiles must not masquerade as a formal assessment blueprint).
    Callers still honour explicit user-selected types/counts above this helper.
    """
    profile = resolve_course_profile(subject, home=home)
    if not is_authoritative(profile):
        return None
    mix = (profile.get("default_assessment_blueprint") or {}).get("mix") or {}
    weights: dict[str, int] = {}
    for mode, raw_count in mix.items():
        try:
            count = int(raw_count)
        except (TypeError, ValueError):
            count = 0
        if count <= 0:
            continue
        pipeline_type = _PIPELINE_TYPE_BY_MODE.get(str(mode), "short_answer")
        weights[pipeline_type] = weights.get(pipeline_type, 0) + count
    if not weights:
        return None
    requested = max(1, int(num_questions or 1))
    total_weight = sum(weights.values())
    ordered = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))
    if requested < len(ordered):
        # Fewer questions than types: keep the profile's strongest types.
        chosen = dict(ordered[:requested])
        counts = {k: 1 for k in chosen}
        return list(counts.keys()), counts
    # Every selected type gets at least one question; distribute the rest by
    # largest-remainder over the profile weights.
    exact = {k: requested * v / total_weight for k, v in ordered}
    counts = {k: max(1, int(exact[k])) for k, _ in ordered}
    diff = requested - sum(counts.values())
    if diff > 0:
        remainders = sorted(
            ordered,
            key=lambda kv: (-(exact[kv[0]] - int(exact[kv[0]])), -kv[1], kv[0]),
        )
        idx = 0
        while diff > 0:
            key = remainders[idx % len(remainders)][0]
            counts[key] += 1
            diff -= 1
            idx += 1
    elif diff < 0:
        # Remove from the largest counts first while keeping every type ≥ 1.
        while diff < 0:
            surplus = sorted(
                ((k, v) for k, v in counts.items() if v > 1),
                key=lambda kv: (-kv[1], kv[0]),
            )
            if not surplus:
                break
            key = surplus[0][0]
            counts[key] -= 1
            diff += 1
    # Preserve deterministic ordering by profile weight.
    ordered_counts = {k: counts[k] for k, _ in ordered if counts.get(k, 0) > 0}
    return list(ordered_counts.keys()), ordered_counts


__all__ = [
    "CORE_ERROR_TAXONOMY",
    "CourseProfileError",
    "SCORING_KINDS",
    "is_authoritative",
    "list_course_profiles",
    "normalize_subject",
    "resolve_course_profile",
    "update_course_profile",
    "validate_course_profile",
    "pipeline_question_plan",
]
