"""Reconciling an account against a statement.

A statement (uploaded, or read from a document by an agent) is held up against the ledger: which entries it confirms,
which of its lines the ledger lacks, and which ledger entries it does not show. Completing it marks the confirmed
entries `cleared`, and when every difference is accounted for it asserts the closing balance. The entries themselves
are untouched, so Fava and everything else read the ledger exactly as before.
"""

import asyncio
import datetime as dt
from decimal import Decimal

from beancount_mcp.ledger.errors import ApprovalRequired, RecipeError
from beancount_mcp.models import Caller, ClearEntries, PendingChange, Provenance, SubmitChangeRequest
from beancount_mcp.models.common import Amount
from beancount_mcp.models.imports import ImportReview, LineStatus, Statement, StatementImport
from beancount_mcp.models.reconciliation import LedgerOnly, MatchedEntry, MissingLine, Reconciliation
from beancount_mcp.services.changes import ChangeService
from beancount_mcp.services.imports import MATCH_DAYS, ImportService
from beancount_mcp.services.ledgers import LedgerService, WriteResult

CLEARED = "cleared"


def _shown(value: Decimal) -> str:
    """Money with at least two decimals, as a statement prints it."""
    return format(value if value.as_tuple().exponent <= -2 else value.quantize(Decimal("0.01")), "f")


class ReconciliationService:
    def __init__(self, ledgers: LedgerService, changes: ChangeService, imports: ImportService):
        self._ledgers = ledgers
        self._changes = changes
        self._imports = imports

    async def review(self, ledger_id: str, import_id: str, only_new: bool = False, limit: int = 200) -> ImportReview:
        """A statement's lines with their status, and how it stands against the ledger."""
        review = await self._imports.review(ledger_id, import_id, only_new, limit)
        return review.model_copy(update={"reconciliation": await self.view(ledger_id, import_id)})

    async def submit(self, ledger_id: str, account: str, statement: Statement, label: str, document: str | None) -> ImportReview:
        item = await self._imports.submit(ledger_id, account, statement, label, document)
        return await self.review(ledger_id, item.id)

    async def view(self, ledger_id: str, import_id: str) -> Reconciliation:
        item = await self._imports.get(ledger_id, import_id)
        return await self._view(ledger_id, item)

    async def _balance(self, ledger_id: str, account: str, currency: str, as_of: dt.date) -> Decimal:
        for row in await self._ledgers.balances(ledger_id, as_of):
            if row.account == account:
                return Decimal(row.balances.get(currency, "0"))
        return Decimal(0)

    async def _view(self, ledger_id: str, item: StatementImport) -> Reconciliation:
        statement, account, currency = item.statement, item.account, item.statement.currency
        start = statement.start or min(line.date for line in statement.lines)
        end = statement.end or max(line.date for line in statement.lines)
        matches = await self._imports.line_matches(ledger_id, item)
        window = dt.timedelta(days=MATCH_DAYS)
        page = await self._ledgers.list_transactions(ledger_id, account=account, start=start - window, end=end + window, limit=100_000)
        by_id = {t.id: t for t in page.items}

        def moved(transaction) -> Decimal:
            return sum((p.units.number for p in transaction.postings if p.account == account and p.units and p.units.currency == currency), Decimal(0))

        matched, missing, claimed = [], [], set()
        for line in statement.lines:
            status, found = matches[line.number]
            transaction = by_id.get(found) if found else None
            if status is LineStatus.NEW or transaction is None:
                missing.append(MissingLine(line=line.number, date=line.date, amount=_shown(line.amount), description=" ".join(filter(None, (line.payee, line.description)))))
                continue
            claimed.add(transaction.id)
            matched.append(MatchedEntry(
                line=line.number, transaction=transaction.id, date=transaction.date, description=transaction.narration or transaction.payee or "",
                amount=_shown(moved(transaction)), how="reference" if status is LineStatus.IMPORTED else "amount_and_date",
                cleared=bool(transaction.meta.get(CLEARED)),
            ))
        not_on_statement, already = [], 0
        for transaction in page.items:
            if transaction.id in claimed or not start <= transaction.date <= end:
                continue
            if transaction.meta.get(CLEARED):
                already += 1
                continue
            if moved(transaction) == 0:
                continue
            not_on_statement.append(LedgerOnly(transaction=transaction.id, date=transaction.date, payee=transaction.payee, narration=transaction.narration, amount=_shown(moved(transaction))))

        opening = await self._balance(ledger_id, account, currency, start - dt.timedelta(days=1))
        closing = await self._balance(ledger_id, account, currency, end)
        extra = sum((Decimal(m.amount) for m in missing), Decimal(0))
        absent = sum((Decimal(e.amount) for e in not_on_statement), Decimal(0))
        opening_difference = None if statement.opening_balance is None else statement.opening_balance - opening
        unexplained = None if statement.closing_balance is None else statement.closing_balance - (closing + extra - absent)
        can_assert = (
            statement.closing_balance is not None and not missing and not not_on_statement
            and statement.closing_balance == closing
        )
        notes = []
        if missing:
            notes.append(f"{len(missing)} statement line(s) are not in the ledger: record them first (they total {_shown(extra)} {currency}).")
        if not_on_statement:
            notes.append(f"{len(not_on_statement)} ledger entr{'y' if len(not_on_statement) == 1 else 'ies'} in the period are not on the statement ({_shown(absent)} {currency}): still pending at the bank, dated differently, or wrong.")
        if opening_difference not in (None, Decimal(0)):
            notes.append(f"The ledger held {_shown(opening)} {currency} before the period but the statement opens at {_shown(statement.opening_balance)}: earlier entries may not be on any statement yet, or one is missing.")
        if unexplained not in (None, Decimal(0)):
            notes.append(f"{_shown(unexplained)} {currency} of the difference is not explained by the lines above.")
        if any(m.how == "amount_and_date" for m in matched):
            notes.append("Some entries were matched only by amount and nearby date, not by the bank's own id: look at them before clearing.")
        return Reconciliation(
            import_id=item.id, account=account, currency=currency, start=start, end=end,
            statement_opening=None if statement.opening_balance is None else _shown(statement.opening_balance),
            statement_closing=None if statement.closing_balance is None else _shown(statement.closing_balance),
            ledger_opening=_shown(opening), ledger_closing=_shown(closing), matched=matched, missing_from_ledger=missing,
            not_on_statement=not_on_statement, already_cleared=already,
            opening_difference=None if opening_difference is None else _shown(opening_difference),
            unexplained=None if unexplained is None else _shown(unexplained), can_assert_balance=can_assert,
            notes=notes, to_clear=sum(1 for m in matched if not m.cleared),
        )

    async def _operation(self, ledger_id: str, import_id: str, assert_balance: bool) -> tuple[ClearEntries, Reconciliation]:
        item = await self._imports.get(ledger_id, import_id)
        view = await self._view(ledger_id, item)
        ids = [m.transaction for m in view.matched if not m.cleared]
        if not ids and not (assert_balance and view.can_assert_balance):
            raise RecipeError("nothing to clear: no entry in the ledger is confirmed by this statement, or every one already is")
        if assert_balance and not view.can_assert_balance:
            raise RecipeError("the closing balance cannot be asserted yet: " + " ".join(view.notes or ["the statement has no closing balance."]))
        closing = Amount(number=Decimal(view.statement_closing), currency=view.currency) if assert_balance and view.statement_closing else None
        ids = ids or [m.transaction for m in view.matched][:1]
        return ClearEntries(account=view.account, ids=ids, cleared_on=view.end, closing_balance=closing), view

    async def complete(self, ledger_id: str, import_id: str, assert_balance: bool, caller: Caller) -> WriteResult:
        """A person completes the reconciliation: the entries are marked cleared at once. An agent proposes it instead."""
        if caller.actor == "agent":
            raise ApprovalRequired("a reconciliation is completed by the user")
        operation, _ = await self._operation(ledger_id, import_id, assert_balance)
        return await self._ledgers.apply(ledger_id, operation, caller, None)

    async def propose(
        self, ledger_id: str, import_id: str, assert_balance: bool, note: str | None, caller: Caller, version: str | None
    ) -> PendingChange:
        """An agent proposes it, for a person to approve."""
        operation, view = await self._operation(ledger_id, import_id, assert_balance)
        if version is None:
            version = (await self._ledgers.get_ledger(ledger_id)).version
        summary = note or f"Reconcile {view.account} against the statement ending {view.end}: {len(operation.ids)} entries confirmed" + (", closing balance asserted" if operation.closing_balance else "")
        provenance = Provenance(kind="reconciliation", ref=import_id, detail=f"{view.account}, statement ending {view.end}")
        return await self._changes.submit(ledger_id, SubmitChangeRequest(operation=operation, note=summary, provenance=provenance), caller, version)
