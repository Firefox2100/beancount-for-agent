"""The cross-process lock: re-entrant in one thread, exclusive across threads and processes."""

import subprocess
import sys
import threading
import textwrap
from pathlib import Path

import pytest

from beancount_mcp.ledger.lock import LedgerBusy, LedgerLock


def hold_in_another_process(root: Path) -> subprocess.Popen:
    """Start a process that takes the lock and holds it until its stdin closes."""
    script = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path

        from beancount_mcp.ledger.lock import LedgerLock

        with LedgerLock(Path(sys.argv[1])):
            print("held", flush=True)
            sys.stdin.read()
        """
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(root)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "held"
    return process


def test_the_same_thread_can_take_it_twice(tmp_path: Path) -> None:
    lock = LedgerLock(tmp_path)
    with lock:
        with lock:
            assert (tmp_path / ".ledger.lock").exists()


def test_another_process_cannot_take_it(tmp_path: Path) -> None:
    process = hold_in_another_process(tmp_path)
    try:
        with pytest.raises(LedgerBusy):
            with LedgerLock(tmp_path, timeout=0.2):
                pass
    finally:
        assert process.stdin is not None
        process.stdin.close()
        process.wait(30)


def test_it_is_free_once_the_other_process_lets_go(tmp_path: Path) -> None:
    process = hold_in_another_process(tmp_path)
    assert process.stdin is not None
    process.stdin.close()
    process.wait(30)
    with LedgerLock(tmp_path, timeout=5):
        pass


def test_another_thread_waits_for_the_first(tmp_path: Path) -> None:
    lock = LedgerLock(tmp_path)
    order: list[str] = []
    started = threading.Event()
    release = threading.Event()

    def first() -> None:
        with lock:
            order.append("first")
            started.set()
            release.wait(10)

    def second() -> None:
        started.wait(10)
        with lock:
            order.append("second")

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    started.wait(10)
    release.set()
    for thread in threads:
        thread.join(30)
    assert order == ["first", "second"]
