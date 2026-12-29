"""Re-export the shared column-arithmetic validator (owned by core services).

The pure validation logic lives in ``deeptutor.services.column_arithmetic`` so
both the visualize module and the video-lesson module can share one contract
without a cross-module wheel dependency.
"""

from deeptutor.services.column_arithmetic import (
    normalize_column_arithmetic,
    validate_column_arithmetic_payload,
)

__all__ = [
    "normalize_column_arithmetic",
    "validate_column_arithmetic_payload",
]
