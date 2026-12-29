"""plan 嵌入 profile 预置（plan-2026-12-11-kb-ask-linlaoshi.md 任务 B1）。

学生壳零选择创建知识库：catalog 的 embedding profiles 为空时，
注入套餐默认 profile（Doubao-embedding-vision，走套餐网关）并设为
active；家长一旦自配（profiles 非空）即不注入，用户配置永远优先。
"""

from deeptutor.services.embedding.plan_profile import (
    PLAN_EMBEDDING_MODEL_ID,
    PLAN_EMBEDDING_PROFILE_ID,
    ensure_plan_embedding_profile,
)


def _catalog(profiles: list | None) -> dict:
    cat: dict = {"services": {"embedding": {"active_profile_id": "", "active_model_id": ""}}}
    if profiles is not None:
        cat["services"]["embedding"]["profiles"] = profiles
    return cat


def test_empty_profiles_get_plan_profile_injected_and_activated():
    cat = _catalog([])
    result = ensure_plan_embedding_profile(cat)
    service = result["services"]["embedding"]
    assert len(service["profiles"]) == 1
    profile = service["profiles"][0]
    assert profile["id"]
    assert profile["binding"] == "openai_compatible"
    models = profile["models"]
    assert any(m["id"] == PLAN_EMBEDDING_MODEL_ID for m in models)
    assert service["active_profile_id"] == profile["id"]
    assert service["active_model_id"] == PLAN_EMBEDDING_MODEL_ID


def test_missing_services_section_is_created():
    result = ensure_plan_embedding_profile({})
    service = result["services"]["embedding"]
    assert service["profiles"], "expected plan profile even from a bare catalog"


def test_existing_user_profiles_are_never_overwritten():
    own = {
        "id": "user-own",
        "binding": "openai_compatible",
        "models": [{"id": "my-model", "model": "my-model"}],
    }
    cat = _catalog([own])
    result = ensure_plan_embedding_profile(cat)
    service = result["services"]["embedding"]
    assert [p["id"] for p in service["profiles"]] == ["user-own"]
    # 不被强制切到套餐（active 保持用户自己的状态，哪怕为空——
    # 该状态由 resolve 的 _active_profile_and_model 自行裁决）。
    assert service["active_profile_id"] != PLAN_EMBEDDING_PROFILE_ID


def test_injection_is_idempotent():
    cat = ensure_plan_embedding_profile(_catalog([]))
    again = ensure_plan_embedding_profile(cat)
    assert len(again["services"]["embedding"]["profiles"]) == 1


def test_resolve_picks_up_plan_profile_when_catalog_empty():
    """端到端：空 catalog 经注入后 resolve 出套餐模型名（骨架期仅验形状）。"""
    from deeptutor.services.config.provider_runtime import resolve_embedding_runtime_config

    cat = ensure_plan_embedding_profile(_catalog([]))
    resolved = resolve_embedding_runtime_config(catalog=cat)
    assert resolved.model == PLAN_EMBEDDING_MODEL_ID
