"""Pick a fast visual model for this turn only, within the active Agent Plan."""
from typing import Any


def visual_turn_default() -> dict[str, str] | None:
    try:
        from deeptutor.multi_user.model_access import allowed_llm_options
        return select_visual_model(allowed_llm_options())
    except (ImportError, OSError, RuntimeError, KeyError, ValueError, TypeError):
        return None


def select_visual_model(catalog: dict[str, Any]) -> dict[str, str] | None:
    current = catalog.get("active") or {}
    profile = current.get("profile_id")
    if profile != "llm-profile-agentplan":
        return None
    for option in catalog.get("options", []):
        if (option.get("profile_id") == profile and option.get("model_id")
                and option.get("model") == "deepseek-v4.1-flash"
                and option.get("supports_vision", option.get("declared_vision")) is not False):
            if current.get("model_id") == option["model_id"]:
                return None
            return {"profile_id": profile, "model_id": option["model_id"]}
    return None
