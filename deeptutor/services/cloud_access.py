"""Shared opt-in cloud lesson service resolution.

Local-only mode is the default: every cloud consumer resolves its base URL
through this helper so the feature switch and config precedence cannot drift
between solution bank, problem lesson bank and knowledge cards.
"""

from __future__ import annotations

import os

from deeptutor.runtime.home import get_runtime_home


def cloud_lessons_base(base_url: str | None = None) -> str:
    """Return configured cloud base or "" when cloud sharing is disabled.

    Explicit ``base_url`` wins (used by tests / one-off callers); otherwise the
    `cloud_courseware_share` feature flag gates env / runtime-home config.
    """
    explicit = str(base_url or "").strip().rstrip("/")
    if explicit:
        return explicit
    from deeptutor.services.feature_flags import feature_enabled

    if not feature_enabled("cloud_courseware_share"):
        return ""
    env = os.environ.get("CLOUD_LESSONS_API", "").strip().rstrip("/")
    if env:
        return env
    try:
        path = get_runtime_home() / "cloud_lessons_api.txt"
        if path.is_file():
            return path.read_text(encoding="utf-8").strip().rstrip("/")
    except OSError:
        pass
    return ""


__all__ = ["cloud_lessons_base"]
