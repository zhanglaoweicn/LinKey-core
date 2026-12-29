from __future__ import annotations

from pathlib import Path

from deeptutor.agents.math_animator.cache import (
    cache_dir,
    normalized_fingerprint,
    prune_cache,
)


def test_normalized_fingerprint_same_shape_same_key() -> None:
    a = normalized_fingerprint("已知 3/5 + 1/2，求值", "zh", "gpt-4", "video", "medium")
    b = normalized_fingerprint("已知 7/9 + 5/8，求值", "zh", "gpt-4", "video", "medium")
    assert a == b


def test_normalized_fingerprint_differs_from_exact() -> None:
    # 数字不同时精确键不同，但归一化后相同（通过上面测试证明同型复用）。
    from deeptutor.agents.math_animator.cache import _fingerprint

    exact_a = _fingerprint("已知 3/5 + 1/2，求值", "zh", "gpt-4", "video", "medium")
    exact_b = _fingerprint("已知 7/9 + 5/8，求值", "zh", "gpt-4", "video", "medium")
    assert exact_a != exact_b


def test_normalized_fingerprint_respects_quality_and_mode() -> None:
    base = normalized_fingerprint("3 + 5", "zh", "gpt-4", "video", "medium")
    assert base != normalized_fingerprint("3 + 5", "zh", "gpt-4", "video", "high")
    assert base != normalized_fingerprint("3 + 5", "zh", "gpt-4", "image", "medium")


def test_normalized_fingerprint_preserves_structure() -> None:
    # 换数字同型命中；换了运算符号/结构则不同。
    a = normalized_fingerprint("3 + 5", "zh", "m", "video", "medium")
    b = normalized_fingerprint("9 + 11", "zh", "m", "video", "medium")
    c = normalized_fingerprint("3 - 5", "zh", "m", "video", "medium")
    assert a == b
    assert a != c


def test_cache_dir_and_prune(tmp_path: Path) -> None:
    # cache_dir(base_dir, key) 落在 base_dir/_cache/key 下；prune 作用于 _cache 目录。
    _cache_root = cache_dir(tmp_path, "_").parent
    for i in range(4):
        d = _cache_root / f"entry{i}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "f").write_bytes(b"x")
    import os

    for i in range(4):
        os.utime(_cache_root / f"entry{i}", (0, 100 + i))

    prune_cache(_cache_root, keep=2)
    remaining = {p.name for p in _cache_root.iterdir() if p.is_dir()}
    assert remaining == {"entry2", "entry3"}  # 保留最新的两个


def test_capability_write_cache_uses_single_cache_level(tmp_path: Path, monkeypatch) -> None:
    from deeptutor.agents.math_animator import capability as capability_module
    from deeptutor.agents.math_animator.cache import (
        _fingerprint,
        normalized_fingerprint,
    )

    class _Paths:
        def get_agent_dir(self, module: str):
            return tmp_path / module

    monkeypatch.setattr(capability_module, "get_path_service", lambda: _Paths())
    capability_module.MathAnimatorCapability._write_cache(
        question="3 + 5",
        model="m",
        language="zh",
        output_mode="video",
        quality="low",
        payload={"summary": {}, "artifacts": []},
        artifact_files=[],
        workspace=None,
    )
    key = _fingerprint("3 + 5", "zh", "m", "video", "low")
    norm = normalized_fingerprint("3 + 5", "zh", "m", "video", "low")
    cache_root = tmp_path / "math_animator" / "_cache"
    assert (cache_root / key / "meta.json").is_file()
    assert (cache_root / norm / "meta.json").is_file()
    assert not (cache_root / "_cache").exists()
