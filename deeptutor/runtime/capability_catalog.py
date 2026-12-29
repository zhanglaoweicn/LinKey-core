"""Canonical catalog for turn capabilities and chat-loop extensions."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CapabilityKind = Literal["turn", "loop_extension"]
CapabilityFactory = Callable[[], object]


class EmptyConfig(BaseModel):
    """Explicit no-options schema; unknown fields are rejected.

    LinKey: ``k12_tutor`` is the cross-capability student-discipline flag the
    student composer injects on every start_turn (web/lib/student-profile.ts).
    The turn pipeline reads it from config_overrides at the seam in
    capabilities/k12_tutor/block.py, so every capability contract must accept
    it even though upstream capability options know nothing about it.
    """

    model_config = ConfigDict(extra="forbid")

    k12_tutor: bool = False
    #: 多档案场景下当前孩子 id（profiles.json 的 id）。讲题纪律块按它取
    #: 学段与错题画像（capabilities/k12_tutor/block.py）；缺省空串即不注入
    #: 孩子画像，行为与多档案上线前一致。
    child_id: str = ""
    #: 跨能力的教学上下文：学科（math/physics/…）与学段
    #: （primary_low/primary_high/junior/senior_high）。前端在已知学科/学段
    #: 的入口随 start_turn 的 config 带入；缺省空串时由
    #: services/teaching_policy 从题面/知识卡/孩子档案推断。和 k12_tutor 一样
    #: 每个能力契约都必须接受，避免 extra="forbid" 拒掉交接请求。
    subject: str = Field(default="", max_length=32)
    grade_band: str = Field(default="", max_length=32)
    teaching_point: str = Field(default="", max_length=128)
    teaching_source: str = Field(default="", pattern=r"^(?:[a-f0-9]{64})?$")


@dataclass(frozen=True, slots=True)
class CapabilityCatalogEntry:
    name: str
    kind: CapabilityKind
    manifest: Any
    factory: CapabilityFactory
    config_model: type[BaseModel]

    def create(self) -> object:
        return self.factory()


class CapabilityCatalog:
    """Factory-only registry shared by both capability execution levels."""

    def __init__(self) -> None:
        self._entries: dict[tuple[CapabilityKind, str], CapabilityCatalogEntry] = {}

    def register(
        self,
        *,
        name: str,
        kind: CapabilityKind,
        manifest: Any,
        factory: CapabilityFactory,
        config_model: type[BaseModel] = EmptyConfig,
        replace: bool = False,
    ) -> CapabilityCatalogEntry:
        normalized = str(name or "").strip()
        if not normalized:
            raise ValueError("Capability name must not be empty")
        key = (kind, normalized)
        if key in self._entries and not replace:
            raise ValueError(f"Capability already registered: {kind}:{normalized}")
        entry = CapabilityCatalogEntry(
            name=normalized,
            kind=kind,
            manifest=manifest,
            factory=factory,
            config_model=config_model,
        )
        self._entries[key] = entry
        return entry

    def get(self, kind: CapabilityKind, name: str) -> CapabilityCatalogEntry | None:
        return self._entries.get((kind, str(name or "").strip()))

    def create(self, kind: CapabilityKind, name: str) -> object | None:
        entry = self.get(kind, name)
        return entry.create() if entry is not None else None

    def entries(self, kind: CapabilityKind | None = None) -> tuple[CapabilityCatalogEntry, ...]:
        values: Iterable[CapabilityCatalogEntry] = self._entries.values()
        if kind is not None:
            values = (entry for entry in values if entry.kind == kind)
        return tuple(values)

    def clear(self) -> None:
        self._entries.clear()


_default_catalog: CapabilityCatalog | None = None


def get_capability_catalog() -> CapabilityCatalog:
    global _default_catalog
    if _default_catalog is None:
        _default_catalog = CapabilityCatalog()
    return _default_catalog


def set_capability_catalog(catalog: CapabilityCatalog | None) -> None:
    global _default_catalog
    _default_catalog = catalog


__all__ = [
    "CapabilityCatalog",
    "CapabilityCatalogEntry",
    "CapabilityKind",
    "EmptyConfig",
    "get_capability_catalog",
    "set_capability_catalog",
]
