"""Cross-process exclusion for one ledger's files.

The per-process lock only orders threads of this process. A second service (another DSH profile, a CLI run, a script
pointed at the same data directory) would otherwise interleave with an approval: both could read the same version,
both pass the staleness check, and both commit. An OS file lock on the ledger root makes the read-check-write path
exclusive across processes as well.

Both locks are held together. The file lock alone is not re-entrant, and the approval path nests (a change service
holds the ledger lock, then calls the engine, which takes it again).
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

LOCK_NAME = ".ledger.lock"
# How long to wait for another process before giving up: an approval is short, so a long wait means something is stuck.
LOCK_TIMEOUT = 10.0


class LedgerBusy(RuntimeError):
    """Another process holds the ledger and did not let go in time."""


class LedgerLock:
    """A re-entrant lock that also excludes other processes working on the same ledger.

    Usable exactly like the RLock it replaces: `with ledger.lock:`.
    """

    def __init__(self, root: Path, timeout: float = LOCK_TIMEOUT) -> None:
        self._root = root
        self._timeout = timeout
        self._threads = threading.RLock()
        self._state = threading.local()

    def __enter__(self) -> "LedgerLock":
        self._threads.acquire()
        try:
            held = getattr(self._state, "held", 0)
            if held == 0:
                self._state.file = _acquire(self._root / LOCK_NAME, self._timeout)
            self._state.held = held + 1
        except BaseException:
            self._threads.release()
            raise
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        try:
            held = getattr(self._state, "held", 0) - 1
            self._state.held = held
            if held == 0:
                file = self._state.file
                self._state.file = None
                _release(file)
        finally:
            self._threads.release()


def _acquire(path: Path, timeout: float) -> int:
    """Open and lock one byte of `path`, waiting up to `timeout` seconds."""
    handle = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    deadline = time.monotonic() + timeout
    try:
        while True:
            if _try_lock(handle):
                return handle
            if time.monotonic() >= deadline:
                raise LedgerBusy(f"{path.parent.name} is being written by another process")
            time.sleep(0.05)
    except BaseException:
        os.close(handle)
        raise


def _try_lock(handle: int) -> bool:
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _release(handle: int | None) -> None:
    if handle is None:
        return
    try:
        if os.name == "nt":
            import msvcrt

            os.lseek(handle, 0, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)
