"""Image-generation usage metering — OpenMAIC's ``recordGenerationUsage`` parity.

Three properties the meter must keep, in order of importance:

1. *Metering never breaks generation.* A row is worth one JSONL line; the image
   it accounts for was already paid for. Any failure inside the recorder is
   swallowed and warned.
2. *No caller forgets.* Recording hangs off the ``generate_image`` facade (the
   provider-call choke point), exactly like OpenMAIC hangs ``recordGenerationUsage``
   off the image step — the chat tool, the settings test runner and the lesson
   pipeline all get metered without knowing it.
3. *Tests never write the live log.* OpenMAIC shipped three test suites that sat
   in the production usage file until someone noticed; the pytest guard here is
   that scar. Tests that mean to exercise storage pass an explicit ``base_dir``.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.services.generation_usage import (
    read_usage_records,
    record_generation_usage,
)


def test_row_lands_in_monthly_jsonl_with_full_fields(tmp_path: Path):
    record = record_generation_usage(
        kind="image",
        unit="image",
        provider_id="volcengine",
        model_id="seedream-5.0-lite",
        quantity=1,
        base_dir=tmp_path / "usage",
    )
    assert record is not None
    assert record["createdAt"] > 0
    files = list((tmp_path / "usage").glob("*.jsonl"))
    assert len(files) == 1
    row = json.loads(files[0].read_text(encoding="utf-8").splitlines()[0])
    # 字段口径对齐 OpenMAIC 的 UsageRecord（非 LLM 侧）
    assert row["kind"] == "image"
    assert row["source"] == "image"
    assert row["providerId"] == "volcengine"
    assert row["modelId"] == "seedream-5.0-lite"
    assert row["modelString"] == "volcengine:seedream-5.0-lite"
    assert row["quantity"] == 1
    assert row["unit"] == "image"


def test_zero_quantity_is_not_a_billable_row(tmp_path: Path):
    """An adapter that returns [] billed nothing — and an empty row would lie."""
    assert (
        record_generation_usage(
            kind="image", unit="image", provider_id="openai", quantity=0, base_dir=tmp_path
        )
        is None
    )
    assert list(tmp_path.glob("*.jsonl")) == []


def test_metering_failure_never_breaks_the_caller(tmp_path: Path):
    """base_dir points at a *file*: mkdir fails, the recorder swallows it."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    assert (
        record_generation_usage(
            kind="image", unit="image", provider_id="openai", quantity=1, base_dir=blocker
        )
        is None
    )


def test_test_runs_do_not_touch_the_live_log():
    """Under pytest, a caller that forgets base_dir writes nothing.

    This is OpenMAIC's VITEST guard, translated: the guard has to live in the
    recorder because the whole point of the facade wiring is that callers
    *cannot* be relied on to remember.
    """
    assert (
        record_generation_usage(
            kind="image", unit="image", provider_id="openai", quantity=1
        )
        is None
    )


def test_reader_skips_malformed_and_halfwritten_rows(tmp_path: Path):
    good = record_generation_usage(
        kind="image", unit="image", provider_id="openai", quantity=2, base_dir=tmp_path
    )
    assert good is not None
    # 模拟崩溃留下的半行：追加一条残缺记录再读
    month_file = next(tmp_path.glob("*.jsonl"))
    with month_file.open("a", encoding="utf-8") as handle:
        handle.write('{"id": "torn", "kind": "imag')  # 无换行、无闭合
    records = read_usage_records(base_dir=tmp_path)
    assert len(records) == 1
    assert records[0]["quantity"] == 2


def test_reader_filters_by_month(tmp_path: Path):
    record = record_generation_usage(
        kind="image", unit="image", provider_id="openai", quantity=1, base_dir=tmp_path
    )
    assert record is not None
    stem = next(tmp_path.glob("*.jsonl")).stem  # e.g. "2026-12"
    assert read_usage_records(base_dir=tmp_path, months=[stem])
    assert read_usage_records(base_dir=tmp_path, months=["1999-01"]) == []


# ─────────────────────────── 门面接线 ───────────────────────────


def _fake_config(*_args, **_kwargs):
    from deeptutor.services.imagegen.config import ImagegenConfig

    return ImagegenConfig(
        provider_name="volcengine",
        model="seedream-5.0-lite",
        adapter="openai_compat",
        api_key="k",
    )


def test_generate_image_meters_actual_images_returned():
    """The facade meters the *returned* count, not the requested n.

    Run through asyncio.run rather than pytest.mark.asyncio so the test holds
    without an async plugin in the runner.
    """
    import asyncio

    from deeptutor.services.imagegen import generate_image

    captured: list[dict] = []

    def spy(**kwargs):
        captured.append(kwargs)
        return None

    adapter = AsyncMock()
    adapter.generate.return_value = [(b"\x89PNG", "image/png"), (b"\x89PNG", "image/png")]

    async def scenario():
        with (
            patch("deeptutor.services.config.provider_runtime.resolve_imagegen_runtime_config", _fake_config),
            patch("deeptutor.services.imagegen.get_imagegen_adapter", lambda _a: adapter),
            patch("deeptutor.services.imagegen.record_generation_usage", spy),
        ):
            return await generate_image("a cell", n=3)

    images = asyncio.run(scenario())

    assert len(images) == 2
    assert len(captured) == 1
    call = captured[0]
    assert call["quantity"] == 2  # 实际产出 2 张，不是请求的 3 张
    assert call["provider_id"] == "volcengine"
    assert call["model_id"] == "seedream-5.0-lite"
    assert call["kind"] == "image" and call["unit"] == "image"


def test_generate_image_does_not_meter_a_failed_call():
    """A provider exception propagates before any row is written (OpenMAIC parity)."""
    import asyncio

    from deeptutor.services.generation_http import GenerationProviderError
    from deeptutor.services.imagegen import generate_image

    captured: list[dict] = []

    adapter = AsyncMock()
    adapter.generate.side_effect = GenerationProviderError("boom")

    async def scenario():
        with (
            patch("deeptutor.services.config.provider_runtime.resolve_imagegen_runtime_config", _fake_config),
            patch("deeptutor.services.imagegen.get_imagegen_adapter", lambda _a: adapter),
            patch("deeptutor.services.imagegen.record_generation_usage", lambda **kw: captured.append(kw)),
        ):
            await generate_image("a cell")

    with pytest.raises(GenerationProviderError):
        asyncio.run(scenario())

    assert captured == []
