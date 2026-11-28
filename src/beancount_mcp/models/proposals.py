"""What an agent is shown of a proposal: a summary always, and the full operation only when it is small.

A change that imports two hundred statement lines carries two hundred transactions. An agent does not need them back
to know what it proposed, and a small model cannot afford them, so large ones come back as a summary and the detail
is fetched on request (`get_proposal`).
"""

import datetime as dt
from decimal import Decimal

from pydantic import BaseModel, Field

from beancount_mcp.models.changes import PendingChange, Provenance  # noqa: F401
from beancount_mcp.models.operations import Operation

INLINE_LIMIT = 5
LINES_SHOWN = 5
ACCOUNTS_SHOWN = 12


class OperationSummary(BaseModel):
    kind: str
    operations: int = Field(description="How many entries and directives it holds, counting inside a batch.")
    first_date: dt.date | None = None
    last_date: dt.date | None = None
    accounts: list[str] = Field(description="The accounts it touches. Cut at twelve.")
    more_accounts: int = 0
    moved: dict[str, str] = Field(default_factory=dict, description="Per currency, the money it moves: the positive postings added up.")
    lines: list[str] = Field(description="The first few entries in one line each.")
    more_lines: int = 0


class Proposal(PendingChange):
    """A pending change as agents see it."""

    operation: Operation | None = Field(default=None, description="Left out when the change is large: it has a summary, and `get_proposal` returns it whole.")  # type: ignore[assignment]
    summary: OperationSummary


def leaves(operation) -> list:
    return [leaf for member in operation.operations for leaf in leaves(member)] if operation.kind == "batch" else [operation]


def _line(leaf) -> str:
    kind = leaf.kind
    if kind in ("add_transaction", "update_transaction"):
        t = leaf.transaction
        first = next((p for p in t.postings if p.units is not None), None)
        amount = f" {first.units.number} {first.units.currency}" if first else ""
        return f"{'add' if kind == 'add_transaction' else 'change'} {t.date} {' '.join(filter(None, (t.payee, t.narration)))}{amount}".strip()
    if kind == "add_directive":
        d = leaf.directive
        return f"add {d.kind} {d.date}"
    if kind == "open_account":
        return f"open {leaf.account}"
    if kind == "close_account":
        return f"close {leaf.account}"
    if kind == "clear_entries":
        return f"mark {len(leaf.ids)} entries of {leaf.account} cleared on {leaf.cleared_on}"
    if kind == "set_profile_item":
        return f"{'remove' if leaf.value is None else 'set'} {leaf.item} {leaf.id}"
    return kind.replace("_", " ")


def summarize(operation) -> OperationSummary:
    parts = leaves(operation)
    dates, accounts, moved = [], [], {}
    for leaf in parts:
        if leaf.kind in ("add_transaction", "update_transaction"):
            dates.append(leaf.transaction.date)
            for posting in leaf.transaction.postings:
                accounts.append(posting.account)
                if posting.units is not None and posting.units.number > 0:
                    moved[posting.units.currency] = moved.get(posting.units.currency, Decimal(0)) + posting.units.number
        elif leaf.kind == "add_directive":
            dates.append(leaf.directive.date)
            if hasattr(leaf.directive, "account"):
                accounts.append(leaf.directive.account)
        elif hasattr(leaf, "account"):
            accounts.append(leaf.account)
    unique = list(dict.fromkeys(accounts))
    lines = [_line(leaf) for leaf in parts]
    return OperationSummary(
        kind=operation.kind, operations=len(parts), first_date=min(dates, default=None), last_date=max(dates, default=None),
        accounts=unique[:ACCOUNTS_SHOWN], more_accounts=max(len(unique) - ACCOUNTS_SHOWN, 0),
        moved={c: format(n, "f") for c, n in sorted(moved.items())}, lines=lines[:LINES_SHOWN], more_lines=max(len(lines) - LINES_SHOWN, 0),
    )


def brief(change: PendingChange, full: bool = False) -> Proposal:
    """The change as an agent is shown it."""
    if isinstance(change, Proposal) and not full:
        return change
    summary = summarize(change.operation)
    keep = full or summary.operations <= INLINE_LIMIT
    return Proposal(**{**change.model_dump(), "operation": change.operation if keep else None, "summary": summary})
