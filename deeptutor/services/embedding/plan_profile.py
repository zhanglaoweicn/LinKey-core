"""套餐嵌入 profile 预置（学生壳零选择创建知识库，规格 2）。

设计：
- catalog 的 ``services.embedding.profiles`` 为空（家长从未配置）时，
  在内存里注入套餐默认 profile（Doubao-embedding-vision，OpenAI 兼容
  协议指向套餐网关）并设为 active——学生零配置零密钥。
- 家长一旦自配任何嵌入模型，本函数不注入：用户配置永远优先。
- 只改内存中的 catalog 副本，不回写 model_catalog.json——设置页仍显示
  「未配置」，避免把套餐条目泄漏进家长的管理界面。
- binding/signature 机制（embedding_binding.py）保证换模型不影响旧库。

诚实边界（2026-12-12）：套餐网关地址与鉴权形态须在有套餐的生产机核对
后回填 ``PLAN_EMBEDDING_BASE_URL``/``PLAN_EMBEDDING_API_KEY`` 常量；
开发机 catalog 为空，无法从本地观察套餐连接的真实形态。
"""

from __future__ import annotations

from typing import Any

# TODO(production): 生产机核对套餐网关后回填这两个常量。
PLAN_EMBEDDING_BASE_URL = ""
PLAN_EMBEDDING_API_KEY = ""

PLAN_EMBEDDING_PROFILE_ID = "plan-default-embedding"
PLAN_EMBEDDING_MODEL_ID = "doubao-embedding-vision"


def _plan_profile() -> dict[str, Any]:
    return {
        "id": PLAN_EMBEDDING_PROFILE_ID,
        "label": "套餐·Doubao-embedding-vision",
        "binding": "openai_compatible",
        "base_url": PLAN_EMBEDDING_BASE_URL,
        "api_key": PLAN_EMBEDDING_API_KEY,
        "models": [
            {
                "id": PLAN_EMBEDDING_MODEL_ID,
                "model": PLAN_EMBEDDING_MODEL_ID,
                "label": "Doubao-embedding-vision（套餐）",
                # 多模态嵌入：拍照讲义/试卷可被以图向图检索。维度以首次
                # 连接实测为准（provider_runtime 的 default=0 语义）。
                "dimension": 0,
            }
        ],
    }


def ensure_plan_embedding_profile(catalog: dict[str, Any] | None) -> dict[str, Any]:
    """Return ``catalog`` with the plan embedding profile active when unset.

    Mutates (and returns) the given mapping in place. No-op when the user
    already has any embedding profile configured.
    """
    cat = catalog if catalog is not None else {}
    service = cat.setdefault("services", {}).setdefault("embedding", {})
    profiles = service.setdefault("profiles", [])
    if profiles:
        return cat
    profiles.append(_plan_profile())
    service["active_profile_id"] = PLAN_EMBEDDING_PROFILE_ID
    service["active_model_id"] = PLAN_EMBEDDING_MODEL_ID
    return cat
