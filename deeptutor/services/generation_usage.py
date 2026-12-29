"""Usage metering for non-LLM generation — image / video / tts / asr.

Modelled on OpenMAIC's ``lib/server/usage-storage.ts`` (``recordUsage`` /
``recordGenerationUsage``): one JSONL line per billable generation call, filed
under a monthly file (``data/usage/YYYY-MM.jsonl``), fire-and-forget, and
invisible to tests unless they pass an explicit ``base_dir``.

Why a file of rows and not just logs: a log line is for a human reading
yesterday's console; a usage row is for answering "how many images did the
lesson pipeline buy this month, from which provider" — the question the
image-metering gap existed because nobody could answer it. OpenMAIC ships
``readUsageRecords`` alongside ``recordUsage`` for the same reason.

The LLM side keeps its own tracker (:class:`deeptutor.runtime.agentic.usage.
UsageTracker`) because LLM rows bill in tokens and non-LLM rows bill in
countable artefacts. The two share the *file*, not the schema: LLM rows carry
token counts, non-LLM rows carry ``quantity``/``unit``. This module only
writes the non-LLM shape.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

USAGE_KINDS = ("image", "video", "tts", "asr")
USAGE_UNITS = ("image", "second", "character")

_counter = 0


def usage_dir(base_dir: Path | str | None = None) -> Path:
    """Where usage rows live: ``<project root>/data/usage`` by default."""
    if base_dir is not None:
        return Path(base_dir)
    from deeptutor.services.config.loader import PROJECT_ROOT

    return Path(PROJECT_ROOT) / "data" / "usage"


def _monthly_file(directory: Path) -> Path:
    import datetime as _dt

    year_month = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m")
    return directory / f"{year_month}.jsonl"


def _make_id() -> str:
    global _counter
    import time

    _counter = (_counter + 1) % 1_000_000
    return f"{int(time.time() * 1000)}-{_counter:x}"


def record_generation_usage(
    *,
    kind: str,
    unit: str,
    provider_id: str,
    model_id: str = "",
    quantity: int,
    source: str | None = None,
    base_dir: Path | str | None = None,
) -> dict[str, Any] | None:
    """Append one non-LLM generation usage row. Fire-and-forget.

    Returns the written record (handy for tests); ``None`` when the row was
    skipped or the write failed. Never raises: a metering failure must not
    break a generation that already succeeded — the image has been paid for
    either way, and losing the row is cheaper than losing the lesson.

    Mirrors OpenMAIC's ``recordGenerationUsage``: ``source`` defaults to the
    kind, ``modelString`` is ``provider:model``, and a row without a positive
    quantity is not a billable row.
    """
    if kind not in USAGE_KINDS:
        logger.warning("usage kind %r not recordable; row skipped", kind)
        return None
    if unit not in USAGE_UNITS:
        logger.warning("usage unit %r not recordable; row skipped", unit)
        return None
    if quantity <= 0:
        return None
    if base_dir is None and "PYTEST_CURRENT_TEST" in os.environ:
        # A test run must never append to the app's real usage log (OpenMAIC
        # learned this the hard way — three of its test suites were sitting in
        # the live file next to production traffic). Tests that mean to
        # exercise storage pass an explicit base_dir.
        return None

    model_id = model_id or provider_id
    record: dict[str, Any] = {
        "id": _make_id(),
        "kind": kind,
        "source": source or kind,
        "providerId": provider_id,
        "modelId": model_id,
        "modelString": f"{provider_id}:{model_id}",
        "quantity": int(quantity),
        "unit": unit,
    }
    try:
        import datetime as _dt

        directory = usage_dir(base_dir)
        directory.mkdir(parents=True, exist_ok=True)
        record["createdAt"] = int(_dt.datetime.now(_dt.timezone.utc).timestamp() * 1000)
        path = _monthly_file(directory)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record
    except Exception:  # noqa: BLE001 — metering never breaks generation
        logger.warning("failed to record %s usage (ignored)", kind, exc_info=True)
        return None


def read_usage_records(
    base_dir: Path | str | None = None,
    *,
    months: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Read usage rows across monthly files, oldest first.

    Malformed lines are skipped, not fatal — a half-written row (crash between
    append and flush) must not hide the rest of the month's accounting.
    """
    directory = usage_dir(base_dir)
    if not directory.is_dir():
        return []
    files = sorted(path for path in directory.glob("*.jsonl") if path.is_file())
    if months:
        files = [path for path in files if path.stem in set(months)]
    records: list[dict[str, Any]] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            logger.warning("usage file %s unreadable (ignored)", path)
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("skipping malformed usage row in %s", path)
                continue
            if isinstance(record, dict):
                records.append(record)
    return records
