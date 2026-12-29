"""侧聊（问林老师）工具面与安全基线核实（plan 任务 C2）。

学生壳侧聊 turn 携带 ``config_overrides.k12_tutor=true`` + ``knowledge_bases
= ["教材库"]`` + ``enabled_tools=["web_search"]``（FollowupChatComposer，
tutorMode 分支）。本文件钉住三条链路的契约：

1. KB 绑定 → rag 自动挂载（compose_enabled_tools 的条件自动挂载）
2. enabled_tools=["web_search"] → web_search 挂载（开关型工具按请求启用）
3. k12_tutor_requested 命中 → 系统块含 SAFETY 红线文本（安全基线随侧聊生效）

注：不 import AgenticChatPipeline——其依赖链在精简测试 venv 里缺
defusedxml（环境限制，同 fastapi）；工具组合契约由 compose_enabled_tools
直接钉住，pipeline 级先例见 test_rag_consistency.py。
"""

from __future__ import annotations

from types import SimpleNamespace

from deeptutor.agents._shared.tool_composition import (
    ToolMountFlags,
    compose_enabled_tools,
)
from deeptutor.capabilities.k12_tutor.block import (
    k12_tutor_requested,
    k12_tutor_system_block,
)


def _registry() -> SimpleNamespace:
    return SimpleNamespace(
        get_enabled=lambda selected: [SimpleNamespace(name=n) for n in selected]
    )


def _compose(enabled_tools: list[str]) -> list[str]:
    return compose_enabled_tools(
        registry=_registry(),
        requested_tools=enabled_tools,
        optional_whitelist=["web_search", "read_memory"],
        mount_flags=ToolMountFlags(has_kb=True),
        capability_owned=(),
    )


def test_sidechat_knowledge_base_mounts_rag() -> None:
    tools = _compose([])
    assert "rag" in tools


def test_sidechat_requested_web_search_mounts() -> None:
    tools = _compose(["web_search"])
    assert "web_search" in tools
    assert "rag" in tools  # 两条链路并存：教材引用 + 联网来源


def test_sidechat_without_toggle_keeps_web_search_off() -> None:
    assert "web_search" not in _compose([])


def test_k12_tutor_requested_reads_overrides_dict() -> None:
    # overrides 即 config_overrides 本体（不是外层 metadata）。
    assert k12_tutor_requested({"k12_tutor": True}) is True
    assert k12_tutor_requested({"k12_tutor": False}) is False
    assert k12_tutor_requested(None) is False


def test_sidechat_system_block_carries_safety_redline() -> None:
    block = k12_tutor_system_block({"k12_tutor": True, "child_id": "child-1"})
    assert block is not None
    assert "【内容安全红线】" in block.content
    assert "不推荐任何游戏" in block.content
