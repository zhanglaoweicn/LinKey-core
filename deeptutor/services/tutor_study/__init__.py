"""LinkTutor student-shell study layer (child-scoped).

This package adapts LinKey's backend learning engines (practice scheduler,
K12 evidence ledger, Book Engine, Reading Engine, Co-Writer) to LinkTutor's
student shell.  Every durable row/workspace is keyed by ``child_id`` so the
family profiles never mix.  The existing student endpoints under
``/api/homework`` remain untouched; this layer only adds the new surfaces.
"""

from __future__ import annotations

__all__ = [
    "store",
    "practice",
    "profile",
    "plan",
    "books",
    "reading",
    "writing",
]
