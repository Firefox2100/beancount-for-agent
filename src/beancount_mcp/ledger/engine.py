from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from beancount import loader

from beancount_mcp.ledger import read
from beancount_mcp.ledger.edit import apply_operation
from beancount_mcp.ledger.errors import ChangeRejected, StaleVersion
from beancount_mcp.ledger.lock import LedgerLock
from beancount_mcp.ledger.receipts import DOCUMENTS_DIR
from beancount_mcp.ledger.layout import MAIN_FILE, SIDECAR_DIR
from beancount_mcp.models.ledger import LedgerOptions
from beancount_mcp.models import (
    AccountBalance,
    AccountInfo,
    Layout,
    LedgerError,
    LedgerInfo,
    LedgerStatus,
    Operation,
    Record,
    Transaction,
)

# The default loader drops pickle caches next to the ledger files.
loader.initialize(use_cache=False)


@dataclass(frozen=True)
class AppliedChange:
    version: str
    transaction_id: str | None = None
    record_id: str | None = None
    account: str | None = None


APPLY_ATTEMPTS = 3

# Written before a change replaces any ledger file, and removed once every replacement is done, so a crash in between
# leaves the intended content's hashes behind: the next read can prove whether the change landed, did not land, or
# landed only partly, instead of guessing from the ledger's version.
JOURNAL_FILE = ".apply-journal.json"


@dataclass(frozen=True)
class _Snapshot:
    """One parse of a ledger's files, and the cheap key that says it is still current."""

    key: tuple
    entries: list
    errors: list
    options: dict
    version: str


class _Snapshots:
    """Parsed ledgers, shared by every `Ledger` handle of one root.

    Every accessor used to parse the whole ledger again (a `financial_position` with twelve points parsed it
    fourteen times, seconds of work on a large file), and `Ledger` handles are made per request, so the cache
    lives here rather than on the instance. The key is the files' name, size and modification time: cheap to
    take, and wrong only if a file is rewritten within the file system's timestamp granularity to the same
    length, which is why this service drops the entry after writing a ledger itself.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, _Snapshot] = {}
        self._keep = 8

    def get(self, root: str, key: tuple) -> _Snapshot | None:
        with self._lock:
            snapshot = self._items.get(root)
        return snapshot if snapshot is not None and snapshot.key == key else None

    def put(self, root: str, snapshot: _Snapshot) -> None:
        with self._lock:
            self._items.pop(root, None)
            self._items[root] = snapshot
            while len(self._items) > self._keep:
                self._items.pop(next(iter(self._items)))

    def drop(self, root: str | Path) -> None:
        """Forget one ledger folder, called after a write so the next read sees it."""
        key = Path(root).as_posix()
        with self._lock:
            self._items.pop(key, None)


SNAPSHOTS = _Snapshots()


@dataclass(frozen=True)
class Ledger:
    id: str
    root: Path
    layout: Layout
    # The store hands out one LedgerLock per ledger; a Ledger built directly (a test, a script) falls back to a thread lock.
    lock: LedgerLock | threading.RLock = field(default_factory=threading.RLock, compare=False)

    @property
    def main_file(self) -> Path:
        return self.root / MAIN_FILE

    def ledger_files(self) -> list[Path]:
        return sorted(
            path
            for path in self.root.rglob("*.beancount")
            if SIDECAR_DIR not in path.relative_to(self.root).parts
        )

    def _key(self) -> tuple:
        return tuple(
            (path.relative_to(self.root).as_posix(), stat.st_mtime_ns, stat.st_size)
            for path in self.ledger_files()
            for stat in (path.stat(),)
        )

    def _snapshot(self) -> _Snapshot:
        root = self.root.as_posix()
        key = self._key()
        cached = SNAPSHOTS.get(root, key)
        if cached is not None:
            return cached
        entries, errors, options = loader.load_file(str(self.main_file))
        digest = hashlib.sha256()
        for path in self.ledger_files():
            digest.update(path.relative_to(self.root).as_posix().encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
        snapshot = _Snapshot(
            key=key,
            entries=entries,
            errors=[_convert_error(error, self.root) for error in errors],
            options=options,
            version=digest.hexdigest(),
        )
        SNAPSHOTS.put(root, snapshot)
        return snapshot

    def forget(self) -> None:
        """Drop the parsed copy after writing, so the next read sees what this process just wrote."""
        SNAPSHOTS.drop(self.root.as_posix())

    def version(self) -> str:
        """Hash of every ledger file's path and content, excluding the sidecar."""
        return self._snapshot().version

    def info(self) -> LedgerInfo:
        return LedgerInfo(id=self.id, layout=self.layout, version=self.version())

    def load(self) -> tuple[list, list[LedgerError]]:
        snapshot = self._snapshot()
        return snapshot.entries, snapshot.errors

    def operating_currencies(self) -> list[str]:
        """Configured reporting currencies, without exposing raw ledger options at the service boundary."""
        return list(self._snapshot().options.get("operating_currency", []))

    def options(self) -> LedgerOptions:
        """The options this service knows how to change."""
        options = self._snapshot().options
        return LedgerOptions(
            title=options.get("title") or None,
            operating_currency=list(options.get("operating_currency", [])),
            render_commas=bool(options.get("render_commas", False)),
            booking_method=str(getattr(options.get("booking_method"), "value", "STRICT")),
        )

    def status(self) -> LedgerStatus:
        _, errors = self.load()
        return LedgerStatus(**self.info().model_dump(), errors=errors)

    def accounts(self) -> list[AccountInfo]:
        return read.list_accounts(self.load()[0])

    def balances(self, as_of: date | None) -> list[AccountBalance]:
        return read.balances(self.load()[0], as_of)

    def transactions(self, **filters) -> list[Transaction]:
        return read.list_transactions(self.load()[0], **filters)

    def transaction(self, identifier: str) -> Transaction | None:
        entry = read.find_transaction(self.load()[0], identifier)
        return None if entry is None else read.to_transaction(entry)

    def records(self, **filters) -> list[Record]:
        return read.list_records(self.load()[0], root=self.root, **filters)

    def record(self, identifier: str) -> Record | None:
        entry = read.find_record(self.load()[0], identifier)
        return None if entry is None else read.to_record(entry, self.root)

    def fingerprint(self, identifier: str) -> str | None:
        """Content hash of the transaction or record with this id, if it exists."""
        entries = self.load()[0]
        entry = read.find_transaction(entries, identifier) or read.find_record(entries, identifier)
        return None if entry is None else read.entry_fingerprint(entry)

    def apply(
        self,
        operation: Operation,
        expected_version: str | None = None,
        dry_run: bool = False,
    ) -> AppliedChange:
        """Validate `operation` on a staged copy, then commit it atomically.

        Nothing is written unless the change introduces no new ledger errors and
        the ledger is still at the version the change was computed against. With
        `dry_run` the full validation runs but nothing is committed.
        """
        with self.lock:
            for attempt in range(1, APPLY_ATTEMPTS + 1):
                version = self.version()
                if expected_version is not None and expected_version != version:
                    raise StaleVersion(f"ledger is at version {version}, not {expected_version}")
                try:
                    return self._apply_once(operation, version, dry_run)
                except _ChangedUnderneath:
                    # Someone else (Fava, an editor) wrote a ledger file while this change was being prepared. The
                    # edit is computed from line positions, so it is simply computed again on what is there now.
                    # A caller that pinned a version asked for exactly that state and gets the conflict instead.
                    if expected_version is not None or attempt == APPLY_ATTEMPTS:
                        raise StaleVersion("ledger changed while the change was being prepared") from None
        raise AssertionError("unreachable")

    def _apply_once(self, operation: Operation, version: str, dry_run: bool) -> AppliedChange:
        with tempfile.TemporaryDirectory() as temp:
            stage = Path(temp)
            self._copy_to(stage)
            entries, baseline = loader.load_file(str(stage / MAIN_FILE))[:2]
            touched = apply_operation(stage, self.layout, entries, operation)
            errors = loader.load_file(str(stage / MAIN_FILE))[1]

            introduced = _introduced_errors(baseline, errors)
            if introduced:
                raise ChangeRejected([_convert_error(error, stage) for error in introduced])

            if dry_run:
                return AppliedChange(version=version, **touched)
            if self.version() != version:
                raise _ChangedUnderneath()
            self._commit_from(stage, version)
            self.forget()
        return AppliedChange(version=self.version(), **touched)

    def _copy_to(self, stage: Path) -> None:
        documents = self.root / DOCUMENTS_DIR
        if documents.is_dir():
            # Linked files are not copied: the stage only has to see them, so a missing file is still an error.
            try:
                (stage / DOCUMENTS_DIR).symlink_to(documents, target_is_directory=True)
            except OSError:
                # Windows without Developer Mode refuses a directory symlink (WinError 1314), and so do FAT volumes
                # and some network shares. Copying costs time and disk, but reading is all the stage needs.
                shutil.copytree(documents, stage / DOCUMENTS_DIR)
        for path in self.ledger_files():
            target = stage / path.relative_to(self.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())

    def _commit_from(self, stage: Path, version: str) -> None:
        """Put the staged files in place, journalled so an interrupted commit can be settled on the next read."""
        changes: list[tuple[Path, bytes, bytes]] = []
        for path in sorted(stage.rglob("*.beancount")):
            relative = path.relative_to(stage)
            target = self.root / relative
            content = path.read_bytes()
            before = target.read_bytes() if target.exists() else b""
            if target.exists() and before == content:
                continue
            changes.append((relative, content, before))
        if not changes:
            return
        journal = self.root / JOURNAL_FILE
        journal.write_text(
            json.dumps(
                {
                    "version": version,
                    "files": {
                        relative.as_posix(): {"before": _sha(before), "after": _sha(content)}
                        for relative, content, before in changes
                    },
                }
            ),
            encoding="utf-8",
        )
        # Every new file is written beside its target first, so the replacements below only rename names that already
        # exist, which is the smallest window the file system can offer for N files.
        temps = []
        for relative, content, _before in changes:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            temp.write_bytes(content)
            temps.append((temp, target))
        for temp, target in temps:
            _replace(temp, target)
        journal.unlink(missing_ok=True)

    def settle_journal(self) -> str | None:
        """How far an interrupted commit of this ledger got, and then clear its journal.

        `None` means there was nothing to settle. `done` and `untouched` are proof: every file holds the journal's
        after-content, or every file holds its before-content. `partial` means the commit stopped between files, which
        no re-read can repair; the caller reports it rather than guess.
        """
        journal = self.root / JOURNAL_FILE
        if not journal.is_file():
            return None
        try:
            recorded = json.loads(journal.read_text(encoding="utf-8")).get("files", {})
        except (OSError, ValueError):
            journal.unlink(missing_ok=True)
            return "partial"
        landed = untouched = 0
        for relative, hashes in recorded.items():
            target = self.root / relative
            current = _sha(target.read_bytes() if target.is_file() else b"")
            if current == hashes.get("after"):
                landed += 1
            elif current == hashes.get("before"):
                untouched += 1
        journal.unlink(missing_ok=True)
        if landed == len(recorded):
            return "done"
        if untouched == len(recorded):
            return "untouched"
        return "partial"


class _ChangedUnderneath(Exception):
    """The ledger files changed between staging a change and committing it."""


def _replace(temp: Path, target: Path, tries: int = 10) -> None:
    """Put the new file in place, waiting out a reader that has the old one open.

    Windows refuses to replace a file while any process holds a handle on it (a Fava window, an editor, a virus
    scanner), and the lock lasts as long as the reader keeps it; POSIX never fails, so the retry costs nothing there.
    """
    for attempt in range(tries):
        try:
            os.replace(temp, target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _introduced_errors(baseline: list, current: list) -> list:
    # The position matters: two errors with the same text at different lines are different errors.
    allowed = Counter(_error_key(error) for error in baseline)
    introduced = []
    for error in current:
        key = _error_key(error)
        if allowed[key] > 0:
            allowed[key] -= 1
        else:
            introduced.append(error)
    return introduced


def _error_key(error) -> tuple:
    source = error.source or {}
    return (source.get("filename"), source.get("lineno"), error.message)


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _convert_error(error, base: Path) -> LedgerError:
    source = error.source or {}
    filename = source.get("filename")
    if filename and Path(filename).is_absolute() and Path(filename).is_relative_to(base):
        filename = Path(filename).relative_to(base).as_posix()
    return LedgerError(message=error.message, filename=filename, lineno=source.get("lineno"))
