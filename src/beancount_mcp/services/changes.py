from __future__ import annotations

import asyncio

from types import SimpleNamespace

from beancount_mcp.ledger import profile_items, receipts
from beancount_mcp.ledger import opening as opening_logic
from beancount_mcp.ledger import splits as splits_logic
from beancount_mcp.ledger.profile import ProfileStore
from datetime import UTC, datetime

from beancount_mcp.ledger.engine import Ledger
from beancount_mcp.ledger.errors import (
    ApprovalRequired,
    ChangeConflict,
    ChangeNotPending,
    RecipeError,
    VersionRequired,
)
from beancount_mcp.ledger.pending import PendingStore
from beancount_mcp.ledger.store import LedgerStore
from beancount_mcp.services.actions import ActionService
from beancount_mcp.models import (
    ActionRequest,
    Caller,
    ChangeStatus,
    DeleteDirective,
    DeleteTransaction,
    Operation,
    PendingChange,
    Provenance,
    SetProfileItem,
    SubmitChangeRequest,
    UpdateDirective,
    UpdateTransaction,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _provenance(request: SubmitChangeRequest, source: ActionRequest | None) -> Provenance | None:
    """What the caller said about where this came from, or what the request itself shows."""
    given = request.provenance
    if given is None and source is not None:
        given = Provenance(kind="recipe", ref=source.recipe)
    if given is None and request.receipts:
        given = Provenance(kind="receipt")
    if given is not None and request.receipts and not given.receipts:
        given = given.model_copy(update={"receipts": list(request.receipts)})
    return given


def _target_id(operation: Operation) -> str | None:
    if isinstance(operation, UpdateTransaction | DeleteTransaction | UpdateDirective | DeleteDirective):
        return operation.id
    return None


class ChangeService:
    """Proposed changes: submit, amend, approve, reject and withdraw."""

    def __init__(self, store: LedgerStore, actions: ActionService, agent_approval_required: bool):
        self._store = store
        self._actions = actions
        self._agent_approval_required = agent_approval_required

    async def submit(
        self,
        ledger_id: str,
        request: SubmitChangeRequest,
        caller: Caller,
        expected_version: str | None,
    ) -> PendingChange:
        return await asyncio.to_thread(self._submit, ledger_id, request, caller, expected_version)

    async def get(self, ledger_id: str, change_id: str) -> PendingChange:
        return await asyncio.to_thread(self._get, ledger_id, change_id)

    async def list(self, ledger_id: str, status: ChangeStatus | None) -> list[PendingChange]:
        return await asyncio.to_thread(self._list, ledger_id, status)

    async def amend(self, ledger_id: str, change_id: str, operation: Operation, caller: Caller) -> PendingChange:
        return await asyncio.to_thread(self._amend, ledger_id, change_id, operation, caller)

    async def approve(
        self, ledger_id: str, change_id: str, note: str | None, caller: Caller, elicited: bool = False
    ) -> PendingChange:
        """Apply a proposal on a person's decision.

        `elicited` is set only by the MCP adapter, after the client has put the stored proposal in front of the user and
        the user accepted that exact text; it is never a general permission for a program to approve its own proposal.
        """
        return await asyncio.to_thread(self._approve, ledger_id, change_id, note, caller, elicited)

    async def reject(
        self, ledger_id: str, change_id: str, note: str | None, caller: Caller, elicited: bool = False
    ) -> PendingChange:
        return await asyncio.to_thread(self._close, ledger_id, change_id, ChangeStatus.REJECTED, note, caller, elicited)

    async def withdraw(self, ledger_id: str, change_id: str, note: str | None, caller: Caller) -> PendingChange:
        return await asyncio.to_thread(self._close, ledger_id, change_id, ChangeStatus.WITHDRAWN, note, caller, False)

    def _pending(self, ledger_id: str) -> PendingStore:
        return PendingStore(self._store.open(ledger_id).root)

    def _get(self, ledger_id: str, change_id: str) -> PendingChange:
        ledger = self._store.open(ledger_id)
        with ledger.lock:
            return self._recovered(ledger, PendingStore(ledger.root).get(change_id))

    def _list(self, ledger_id: str, status: ChangeStatus | None) -> list[PendingChange]:
        ledger = self._store.open(ledger_id)
        store = PendingStore(ledger.root)
        with ledger.lock:
            # One scan: settling interrupted approvals may change a pending change's status, so the list is filtered
            # after recovery rather than re-read.
            changes = store.list(None)
            for change in changes:
                if change.status is ChangeStatus.PENDING:
                    self._recovered(ledger, change)
            return [change for change in changes if status is None or change.status is status]

    def _recovered(self, ledger: Ledger, change: PendingChange) -> PendingChange:
        """Settle a change whose approval was interrupted between writing the ledger and recording the decision."""
        if change.status is not ChangeStatus.PENDING or change.phase != "applying":
            return change
        store = PendingStore(ledger.root)
        current = ledger.version()
        # The commit journals what it was about to write, so this can tell "landed" from "did not land" by content
        # rather than by a version that somebody else's edit would also move.
        settled = ledger.settle_journal()
        landed = settled == "done"
        partial = settled == "partial"
        if settled is None and change.before_version is not None:
            # No journal at all: the write either finished (and cleared it) or predates the journal. Fall back to the
            # version, which is all this case ever had.
            landed = current != change.before_version
        elif settled is None and isinstance(change.operation, SetProfileItem):
            profile, version = ProfileStore(ledger.root).load()
            landed = change.profile_version is not None and version != change.profile_version
        change.phase = "proposed"
        change.before_version = None
        change.profile_version = None
        if partial:
            change.status = ChangeStatus.APPROVED
            change.resolved_at = _now()
            change.resolution_note = "recovered after an interrupted approval: the ledger was only partly written, so check the entry files"
            change.result_version = current
        elif landed:
            change.status = ChangeStatus.APPROVED
            change.resolved_at = _now()
            change.resolution_note = "recovered after an interrupted approval: the change had been written"
            change.result_version = current
        store.save(change)
        return change

    def _submit(
        self,
        ledger_id: str,
        request: SubmitChangeRequest,
        caller: Caller,
        expected_version: str | None,
    ) -> PendingChange:
        if expected_version is None:
            raise VersionRequired("submit changes with the ledger version you last saw (If-Match)")
        ledger = self._store.open(ledger_id)
        operation, source = self._operation_of(ledger_id, request)
        if request.splits:
            operation = splits_logic.apply(operation, request.splits, request.splits[0].account)
        if request.receipts:
            operation = receipts.attach(operation, request.receipts, ledger.root)
        if request.open_accounts:
            opening_logic.check(request.open_accounts, ledger.accounts())
            operation = opening_logic.open_first(operation, request.open_accounts)
        store = PendingStore(ledger.root)
        profile_change = isinstance(operation, SetProfileItem)
        if profile_change:
            self._check_profile_item(operation, ledger)
        with ledger.lock:
            # A profile item changes how the ledger is treated, so it always waits for a person.
            auto_approve = caller.actor == "agent" and not self._agent_approval_required and not profile_change
            change = PendingChange(
                id=store.new_id(),
                ledger_id=ledger_id,
                operation=operation,
                base_version=expected_version,
                status=ChangeStatus.PENDING,
                caller=caller,
                note=request.note,
                source=source,
                provenance=_provenance(request, source),
                created_at=_now(),
                target_fingerprint=_fingerprint(ledger, operation),
            )
            if auto_approve:
                applied = ledger.apply(operation, expected_version)
                change.status = ChangeStatus.APPROVED
                change.resolved_at = _now()
                change.result_version = applied.version
            elif not profile_change:
                ledger.apply(operation, expected_version, dry_run=True)
            store.save(change)
            return change

    def _check_profile_item(self, operation: SetProfileItem, ledger) -> None:
        """Refuse a change to the profile that could not be saved, so a person is never asked to approve it."""
        try:
            parsed = profile_items.parse(operation.item, operation.id, operation.value)
        except ValueError as error:
            raise RecipeError(str(error)) from None
        # Rules that span items (a name for one account only) are checked against the profile as it is now, and again on approval.
        profile_items.apply(ProfileStore(ledger.root).load()[0], operation.item, operation.id, parsed)
        if operation.item == "recipe" and parsed is not None:
            self._actions.validate_definition(operation.id, parsed)

    def _operation_of(self, ledger_id: str, request: SubmitChangeRequest) -> tuple[Operation, ActionRequest | None]:
        if request.action is None:
            return request.operation, None
        action = request.action
        return self._actions.compile(ledger_id, action.account, action.recipe, action.params, request.open_accounts), action

    def _amend(self, ledger_id: str, change_id: str, operation: Operation, caller: Caller) -> PendingChange:
        ledger = self._store.open(ledger_id)
        store = PendingStore(ledger.root)
        with ledger.lock:
            change = _require_pending(self._recovered(ledger, store.get(change_id)))
            _require_owner(change, caller, "amended")
            version = ledger.version()
            if isinstance(operation, SetProfileItem):
                self._check_profile_item(operation, ledger)
            else:
                ledger.apply(operation, version, dry_run=True)
            change.operation = operation
            change.base_version = version
            change.target_fingerprint = _fingerprint(ledger, operation)
            store.save(change)
            return change

    def _approve(
        self, ledger_id: str, change_id: str, note: str | None, caller: Caller, elicited: bool
    ) -> PendingChange:
        _require_human(caller, elicited, "approved")
        ledger = self._store.open(ledger_id)
        store = PendingStore(ledger.root)
        with ledger.lock:
            change = self._recovered(ledger, store.get(change_id))
            _require_pending(change)
            if _fingerprint(ledger, change.operation) != change.target_fingerprint:
                raise ChangeConflict("the entry this change targets was modified or removed after it was proposed")
            # Record the intent before writing the ledger, so a crash in between is settled on the next read rather
            # than applied a second time.
            change.phase = "applying"
            change.before_version = ledger.version()
            if isinstance(change.operation, SetProfileItem):
                change.profile_version = ProfileStore(ledger.root).load()[1]
            store.save(change)
            try:
                if isinstance(change.operation, SetProfileItem):
                    self._check_profile_item(change.operation, ledger)
                    store_ = ProfileStore(ledger.root)
                    profile, version = store_.load()
                    parsed = profile_items.parse(change.operation.item, change.operation.id, change.operation.value)
                    store_.save(profile_items.apply(profile, change.operation.item, change.operation.id, parsed), version)
                    applied = SimpleNamespace(version=ledger.version())
                else:
                    applied = ledger.apply(change.operation)
            except BaseException:
                # apply() validates on a staged copy, so a refusal wrote nothing.
                change.phase = "proposed"
                change.before_version = None
                change.profile_version = None
                store.save(change)
                raise
            change.status = ChangeStatus.APPROVED
            change.resolved_at = _now()
            change.resolution_note = note
            change.result_version = applied.version
            change.phase = "proposed"
            change.before_version = None
            change.profile_version = None
            store.save(change)
            return change

    def _close(
        self,
        ledger_id: str,
        change_id: str,
        status: ChangeStatus,
        note: str | None,
        caller: Caller,
        elicited: bool,
    ) -> PendingChange:
        ledger = self._store.open(ledger_id)
        store = PendingStore(ledger.root)
        with ledger.lock:
            change = self._recovered(ledger, store.get(change_id))
            if change.status is status:
                return change
            _require_pending(change)
            if status is ChangeStatus.REJECTED:
                _require_human(caller, elicited, "rejected")
            else:
                _require_owner(change, caller, "withdrawn")
            change.status = status
            change.resolved_at = _now()
            change.resolution_note = note
            store.save(change)
            return change


def _require_human(caller: Caller, elicited: bool, verb: str) -> None:
    """Only a person decides an approval, or a client that asked the user and got that exact proposal accepted."""
    if caller.actor == "user" or elicited:
        return
    raise ApprovalRequired(f"a proposal is {verb} by the user")


def _require_owner(change: PendingChange, caller: Caller, verb: str) -> None:
    """A program may only revise or withdraw its own proposal, never another client's.

    Ownership is the client name, not the session: a session id is not stable on every transport (an MCP connection
    may carry a fresh one per call), and the session is what narrows a listing, not what grants a right.
    """
    if caller.actor == "user":
        return
    if change.caller.client_id == caller.client_id:
        return
    raise ApprovalRequired(f"a program may only revise or withdraw a proposal it made: this one was {verb} by another client")


def _require_pending(change: PendingChange) -> PendingChange:
    if change.status is not ChangeStatus.PENDING:
        raise ChangeNotPending(f"change {change.id} is {change.status}")
    return change


def _fingerprint(ledger: Ledger, operation: Operation) -> str | None:
    target = _target_id(operation)
    return None if target is None else ledger.fingerprint(target)
