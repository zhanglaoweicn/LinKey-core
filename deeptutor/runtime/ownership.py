"""Owner-worker liveness checks for cross-process turn recovery.

``owner_id`` is ``{hostname}:{pid}:{token}`` (see ApplicationContainer). A
second backend process sharing the same data directory runs its own recovery
pass, but its coordinator cannot see the first process's leases — without a
liveness check it reaps every live foreign turn it finds (split-brain:
the still-running worker then crashes on the injected terminal seq).
"""

from __future__ import annotations

import os


def owner_process_alive(owner_id: str) -> bool | None:
    """Best-effort liveness of the worker process that owns a turn row.

    Returns ``True`` (alive), ``False`` (dead), or ``None`` when the id cannot
    be parsed or liveness cannot be determined. Callers must treat ``None`` as
    alive: leaving a zombie row is recoverable, killing a live turn is not.
    """
    try:
        _host, rest = owner_id.split(":", 1)
        pid = int(rest.split(":", 1)[0])
    except (ValueError, AttributeError):
        return None
    if pid <= 0:
        return None
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return exit_code.value == STILL_ACTIVE
                return None
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None


__all__ = ["owner_process_alive"]
