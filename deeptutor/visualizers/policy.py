"""Whether a process may install visualizer packages at runtime.

The shipped catalog is the whole supported surface: every visualization type is
provisioned by the product. A per-user package is an iframe bundle that runs its
own JavaScript inside the renderer, so it is not something an end user should be
able to add — the only way to load one is an operator turning this flag on for a
single server process, out of band.
"""

from __future__ import annotations

import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

ALLOW_USER_PACKAGES_ENV = "DEEPTUTOR_ALLOW_VISUALIZER_IMPORT"

_TRUTHY = {"1", "true", "yes", "on"}


def allow_user_packages() -> bool:
    """True only when the operator explicitly opted in for this process."""

    return os.environ.get(ALLOW_USER_PACKAGES_ENV, "").strip().lower() in _TRUTHY


LATEX_VISUALIZERS_ENV = "DEEPTUTOR_ENABLE_LATEX_VISUALIZERS"


_FALSY = {"0", "false", "no", "off"}


def _bundled_tex_bin() -> Path | None:
    """Locate the TeX binaries shipped next to the bundled Python runtime.

    Layout: ``runtime/python/python.exe`` -> ``runtime/latex/bin/windows``.
    A development checkout has no such sibling, so this returns None and the
    probe falls back to whatever is already on PATH.
    """
    runtime = Path(sys.executable).resolve().parent.parent
    for candidate in (
        runtime / "latex" / "bin" / "windows",
        runtime / "latex" / "bin",
    ):
        if (candidate / "latex.exe").is_file() or (candidate / "latex").is_file():
            return candidate
    return None


def ensure_tex_on_path() -> None:
    """Prepend the bundled TeX bin to PATH so Manim's latex/dvisvgm calls work.

    Idempotent. ``deeptutor.api.main`` already does this at startup; keeping a
    copy here makes the probe (and dev-mode renders) independent of that
    startup hook's timing.
    """
    bin_dir = _bundled_tex_bin()
    if bin_dir is None:
        return
    entries = os.environ.get("PATH", "").split(os.pathsep)
    if str(bin_dir) in entries:
        return
    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


@lru_cache(maxsize=1)
def _tex_toolchain_available() -> bool:
    ensure_tex_on_path()
    return shutil.which("latex") is not None and shutil.which("dvisvgm") is not None


def reset_tex_probe_cache() -> None:
    """Re-run auto-detection (tests, or after installing TeX at runtime)."""

    _tex_toolchain_available.cache_clear()


def latex_visualizers_enabled() -> bool:
    """True when a usable TeX toolchain is available.

    Precedence:
      1. an explicit operator override via ``DEEPTUTOR_ENABLE_LATEX_VISUALIZERS``
         (``1/true/yes/on`` -> on, ``0/false/no/off`` -> off);
      2. auto-detection of ``latex`` + ``dvisvgm``, including the TinyTeX
         distribution shipped in ``runtime/latex``.

    Manim types are core (never uninstallable) but only enter the picker when
    they can actually render: a machine without LaTeX can only fail, and a
    failed pick in the render menu is worse than an absent one.
    """
    override = os.environ.get(LATEX_VISUALIZERS_ENV, "").strip().lower()
    if override in _TRUTHY:
        return True
    if override in _FALSY:
        return False
    return _tex_toolchain_available()
