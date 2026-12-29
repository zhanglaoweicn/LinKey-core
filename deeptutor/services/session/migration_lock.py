"""Cross-process exclusion for durable session migrations."""

from collections.abc import Iterator
from contextlib import contextmanager
import errno
from pathlib import Path

try:  # POSIX
    import fcntl
except ImportError:  # pragma: no cover - exercised only on Windows
    fcntl = None  # type: ignore[assignment]
try:  # Windows
    import msvcrt
except ImportError:  # pragma: no cover - exercised only off Windows
    msvcrt = None  # type: ignore[assignment]


@contextmanager
def exclusive_lock(lock_path: Path) -> Iterator[None]:
    with lock_path.open("a+b") as lock_file:
        if fcntl is not None:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        elif msvcrt is not None:
            # Without a lock, workers starting together race the WAL switch
            # ("database is locked") and CREATE TRIGGER ("already exists").
            lock_file.seek(0, 2)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            lock_file.seek(0)
            # LK_LOCK gives up with EDEADLK after about ten seconds, and a
            # one-time upgrade of a large database can take longer than that.
            # Keep waiting, as flock does on POSIX.
            while True:
                try:
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined]  # Windows-only API
                    break
                except OSError as exc:
                    if exc.errno != errno.EDEADLK:
                        raise
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]  # Windows-only API


class InstanceLock:
    """进程生命周期级的数据目录排他锁(非阻塞获取)。

    双后端并存(如泄漏的孤儿 sidecar 与活跃后端)共享同一 SQLite 时,各自的
    协调器看不见对方的租约,僵尸进程的 recovery 会把活跃进程正在执行的回合
    判为无主并收割(worker_lost),活跃 worker 随即以事件序号冲突真死。
    后端启动时获取本锁、拒绝第二个实例,是该故障的源头封堵。

    锁随进程退出与文件句柄关闭自动释放;调用方应把实例挂在应用对象上,
    防止句柄被垃圾回收提前释放锁。
    """

    def __init__(self, lock_path: Path) -> None:
        self._path = Path(lock_path)
        self._file = None

    def acquire(self) -> bool:
        """尝试获取;已被占用返回 False(不等待)。"""
        if self._file is not None:
            return True
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fileobj = self._path.open("a+b")
        if fcntl is not None:
            try:
                fcntl.flock(fileobj.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fileobj.close()
                return False
        elif msvcrt is not None:
            fileobj.seek(0, 2)
            if fileobj.tell() == 0:
                fileobj.write(b"\0")
                fileobj.flush()
            fileobj.seek(0)
            try:
                msvcrt.locking(fileobj.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]  # Windows-only API
            except OSError:
                fileobj.close()
                return False
        self._file = fileobj
        return True

    def release(self) -> None:
        if self._file is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]  # Windows-only API
        finally:
            self._file.close()
            self._file = None
