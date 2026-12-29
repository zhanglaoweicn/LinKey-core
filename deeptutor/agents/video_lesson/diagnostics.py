"""Shared diagnostic constructors for video lesson validators.

Most pre-generation checks return plain ``{"severity", "code", "path", "message"}``
dicts that are merged into ``draft.spec_diagnostics``. Keeping the shape in one
place avoids seven near-identical ``_diag`` helpers drifting apart.
"""

from __future__ import annotations

from typing import Any


def diag(severity: str, code: str, path: str, message: str) -> dict[str, Any]:
    return {
        "severity": severity,
        "code": code,
        "path": path,
        "message": message,
    }


__all__ = ["diag"]
