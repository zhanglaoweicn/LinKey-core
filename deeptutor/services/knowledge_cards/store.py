"""知识卡运行时存储 —— 加载 knowledge/cards 产物，供讲题/课件/提示阶梯消费。

设计约束（2026-12-03 Phase 3）：
- **纯本地、确定性、零 token**：卡是打包前批量生成的成品 JSON，运行时只读，
  不联网、不调模型、不做向量检索（内置库走目录命中，不走 RAG）。
- **多路径解析**：显式 env > 仓库根（开发态）> DEEPTUTOR_HOME（打包态）。
  打包时把 knowledge/cards 拷进 DEEPTUTOR_HOME/knowledge/cards 即可。
- **mtime 缓存**：开发期改卡即时生效；生产态卡只读，缓存命中零开销。
- 失败安全：卡目录缺失/损坏时返回空集，绝不挡讲题主链路。
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: 卡根目录候选（按优先级）。
_ENV_VAR = "LINKEY_KNOWLEDGE_CARDS_DIR"

_CACHE: dict[str, Any] = {"cards": None, "stamp": None, "root": None, "by_id": None}


def _resolve_knowledge_subdir(name: str, home: str | os.PathLike | None = None) -> Path | None:
    """解析 knowledge/<name> 目录；找不到返回 None。

    优先级：显式 env（LINKEY_KNOWLEDGE_CARDS_DIR 仅对 cards 生效）
    > 仓库根（开发态，逐级向上找）> DEEPTUTOR_HOME（打包态）。
    """
    env = os.environ.get(_ENV_VAR, "").strip()
    if name == "cards" and env:
        p = Path(env)
        return p if p.is_dir() else None
    # 云端版本化快照：云端共享开启时优先读取同步缓存；本地精简模式下默认
    # 使用随包/仓库分发的本地知识（显式 LINKEY_KNOWLEDGE_SYNC_DIR 或显式
    # home 参数的测试/工具调用仍按原语义读取指定快照）。
    try:
        sync_env = os.environ.get("LINKEY_KNOWLEDGE_SYNC_DIR", "").strip()
        use_synced = bool(sync_env) or home is not None
        if not use_synced:
            try:
                from deeptutor.services.feature_flags import feature_enabled

                use_synced = feature_enabled("cloud_courseware_share")
            except Exception:  # noqa: BLE001 — 缺省保持兼容
                use_synced = True
        if use_synced:
            from deeptutor.services.knowledge_sync import synced_root

            synced = synced_root(home) / name
            if synced.is_dir() and any(synced.iterdir()):
                return synced
    except Exception:  # noqa: BLE001 — 同步层异常不影响本地内置知识
        pass
    # 开发态 / 打包态都逐级向上找 knowledge/<name>：
    # - vendor 源码：store.py → …/linktutor/knowledge（5 级）
    # - 仓库 runtime 副本：store.py → …/src-tauri/runtime/... → linktutor（9 级）
    # - 安装版 runtime 副本：store.py → …/<安装目录>/runtime/... → 安装目录（8 级）
    # 用 12 级覆盖以上布局，避免 dev 用 runtime Python 且 cwd=data-home 时找不到内置知识。
    here = Path(__file__).resolve()
    for _ in range(12):
        parent = here.parent
        if parent == here:
            break
        here = parent
        cand = here / "knowledge" / name
        if cand.is_dir() and any(cand.iterdir()):
            return cand
    # 运行态兜底：用打包 Python 但从仓库目录启动时，源码不在仓库内，
    # 逐级向上找不到；再看 cwd/knowledge/<name>（与 /api/kgraph 的口径一致）。
    cwd_cand = Path.cwd() / "knowledge" / name
    if cwd_cand.is_dir() and any(cwd_cand.iterdir()):
        return cwd_cand
    # 打包态：DEEPTUTOR_HOME/knowledge/<name>
    base = Path(home or os.environ.get("DEEPTUTOR_HOME") or ".")
    cand = base / "knowledge" / name
    return cand if cand.is_dir() else None


def cards_root(home: str | os.PathLike | None = None) -> Path | None:
    """解析卡根目录；找不到返回 None。"""
    return _resolve_knowledge_subdir("cards", home)


def lessons_root(home: str | os.PathLike | None = None) -> Path | None:
    """解析内置微课根目录（knowledge/lessons）；找不到返回 None。"""
    return _resolve_knowledge_subdir("lessons", home)


_MANIFEST_CACHE: dict[str, Any] = {"data": None, "stamp": None}


def load_manifest(home: str | os.PathLike | None = None) -> dict[str, Any]:
    """内置微课清单（manifest.json）：{"lessons": {card_id: entry}}。

    单文件读放大的成本可忽略；mtime 变了才重读。缺失/损坏返回空清单，
    绝不影响课件页主列表。
    """
    root = lessons_root(home)
    manifest = root / "manifest.json" if root else None
    if manifest is None or not manifest.is_file():
        _MANIFEST_CACHE.update(data=None, stamp=None)
        return {"lessons": {}}
    stat = manifest.stat()
    stamp = (manifest.resolve(), stat.st_mtime_ns, stat.st_size)
    if _MANIFEST_CACHE["data"] is not None and _MANIFEST_CACHE["stamp"] == stamp:
        return _MANIFEST_CACHE["data"]
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("lessons"), dict):
            data = {"lessons": {}}
    except Exception:  # noqa: BLE001 — 清单损坏按空处理
        logger.warning("内置微课 manifest 损坏，按空清单处理")
        data = {"lessons": {}}
    _MANIFEST_CACHE.update(data=data, stamp=stamp)
    return data


def builtin_lesson_file(card_id: str, home: str | os.PathLike | None = None) -> Path | None:
    """内置课 lesson.html 路径；不存在返回 None。"""
    entry = load_manifest(home).get("lessons", {}).get(str(card_id))
    if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
        return None
    root = lessons_root(home)
    if root is None:
        return None
    path = (root / entry["path"]).resolve()
    if not path.is_relative_to(root.resolve()):
        return None
    return path if path.is_file() else None


def player_engine_file(home: str | os.PathLike | None = None) -> Path | None:
    """外置播放器共享引擎（knowledge/lessons/player/engine.js）；Phase 4b。"""
    root = lessons_root(home)
    if root is None:
        return None
    path = root / "player" / "engine.js"
    return path if path.is_file() else None


def builtin_scene_file(card_id: str, home: str | os.PathLike | None = None) -> Path | None:
    """内置课外置场景 scene.js（引擎外置形态）；未外置返回 None。"""
    entry = load_manifest(home).get("lessons", {}).get(str(card_id))
    if not isinstance(entry, dict) or not entry.get("external"):
        return None
    lesson = builtin_lesson_file(card_id, home)
    if lesson is None:
        return None
    path = lesson.with_name("scene.js")
    return path if path.is_file() else None


def builtin_shell_data(card_id: str, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    """外置课的壳数据（shell.json：标题/讲解边界/插图 data URI）；缺失返回 None。"""
    path = builtin_lesson_file(card_id, home)
    if path is None:
        return None
    shell = path.with_name("shell.json")
    if not shell.is_file():
        return None
    try:
        data = json.loads(shell.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001 — 壳数据损坏按缺省处理
        return None


def _dir_stamp(root: Path) -> tuple[int, int]:
    """目录指纹：变了才重扫。

    云同步快照目录（``<knowledge>/cards``，同级有 ``snapshot.json``）由原子
    替换整体切换，直接看目录与 snapshot.json 的 mtime 即可，避免每次调用
    rglob 扫描两千多个单卡文件（实测 ~100ms/次）。开发态单卡目录仍用
    「文件数 + 最新 mtime」以支持原地修改即时生效。
    """
    snapshot = root.parent / "snapshot.json"
    if snapshot.is_file():
        try:
            rs = root.stat()
            ss = snapshot.stat()
            return (int(rs.st_mtime_ns ^ ss.st_mtime_ns), 1)
        except OSError:
            pass
    files = list(root.rglob("*.json"))
    if not files:
        return (0, 0)
    return (len(files), max(int(f.stat().st_mtime) for f in files))


def _load_card(path: Path) -> dict[str, Any] | None:
    try:
        card = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — 单卡损坏只跳过自己
        logger.warning("knowledge card 损坏，跳过: %s", path)
        return None
    if not isinstance(card, dict) or not card.get("id"):
        return None
    card.setdefault("review", "seed")
    return card


def _load_aggregate_cards(root: Path) -> dict[str, dict[str, Any]] | None:
    """优先读取同步快照的聚合卡文件 ``cards/<subject>.json``（5 个文件），
    避免逐个读取两千多个单卡文件。目录不存在聚合文件时返回 None，回退单卡扫描。
    """
    aggregates = sorted(
        path
        for path in root.glob("*.json")
        if path.is_file() and path.name != "index.json"
    )
    if not aggregates:
        return None
    cards: dict[str, dict[str, Any]] = {}
    for path in aggregates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — 聚合文件损坏则整体回退单卡扫描
            return None
        if not isinstance(data, list):
            return None
        for card in data:
            if not isinstance(card, dict) or not card.get("id"):
                continue
            card.setdefault("review", "seed")
            cards[str(card["id"])] = card
    return cards or None


def list_cards(home: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    """全部知识卡（按 id 排序）。目录缺失/为空返回 []。"""
    root = cards_root(home)
    if root is None:
        _CACHE.update(cards=None, stamp=None, root=None, by_id=None)
        return []
    stamp = _dir_stamp(root)
    if _CACHE["cards"] is not None and _CACHE["root"] == root and _CACHE["stamp"] == stamp:
        return _CACHE["cards"]
    cards = _load_aggregate_cards(root)
    if cards is None:
        cards = {}
        for path in sorted(root.rglob("*.json")):
            card = _load_card(path)
            if card is not None:
                cards[card["id"]] = card
    if {"math-001","biology-001","physics-004"}.issubset(cards):
        from .primary_pilot import cards as pilot_cards
        for cid, c in pilot_cards().items():
            cards.setdefault(cid, c)
    result = sorted(cards.values(), key=lambda c: str(c.get("id")))
    _CACHE.update(
        cards=result,
        stamp=stamp,
        root=root,
        by_id={c["id"]: c for c in result},
    )
    return result


def cards_by_id(home: str | os.PathLike | None = None) -> dict[str, dict[str, Any]]:
    """id → 卡 的映射（同源缓存，避免每次重建 dict）。"""
    cards = list_cards(home)
    cached = _CACHE.get("by_id")
    if isinstance(cached, dict) and len(cached) == len(cards):
        return cached
    by_id = {c["id"]: c for c in cards}
    _CACHE["by_id"] = by_id
    return by_id


def get_card(card_id: str, home: str | os.PathLike | None = None) -> dict[str, Any] | None:
    return cards_by_id(home).get(str(card_id))


__all__ = [
    "cards_root",
    "lessons_root",
    "load_manifest",
    "builtin_lesson_file",
    "player_engine_file",
    "builtin_scene_file",
    "builtin_shell_data",
    "list_cards",
    "cards_by_id",
    "get_card",
]
