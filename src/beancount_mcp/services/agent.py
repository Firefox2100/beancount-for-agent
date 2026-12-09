"""The operations agents use, shaped around intent rather than around the API.

Everything an agent writes is proposed as a pending change. The MCP tools are thin
wrappers over this class.
"""

import asyncio
from functools import wraps
import datetime as dt
from typing import Any

from pydantic_core import to_jsonable_python

from beancount_mcp.ledger import opening as opening_logic
from beancount_mcp.models.changes import NewAccount
from beancount_mcp.models.details import for_agent
from beancount_mcp.models.guidance import Guidance
from beancount_mcp.ledger.errors import ApprovalRequired, RecipeError
from beancount_mcp.ledger.recurring import DEFAULT_LOOKBACK_DAYS, DEFAULT_WITHIN_DAYS
from beancount_mcp.ledger.store import LedgerStore
from beancount_mcp.models import (
    AccountBalance,
    AccountInfo,
    ActionRequest,
    AddTransaction,
    Caller,
    ChangeStatus,
    CloseAccount,
    CreateLedgerRequest,
    DeleteTransaction,
    KindInfo,
    LedgerInfo,
    OpenAccount,
    Operation,
    PendingChange,
    Posting,
    Reconcile,
    RecipeInfo,
    SubmitChangeRequest,
    Transaction,
    TransactionResults,
    TransactionInput,
    UpdateTransaction,
)
from beancount_mcp.models.common import Amount
from beancount_mcp.models.views import DueItem, FinancialPosition, OpenItems, PoolStatus, ReferenceRateStatus
from beancount_mcp.ledger.splits import total_of as split_total
from beancount_mcp.models.changes import SplitLine
from beancount_mcp.recipes.helpers import ExpenseSplit, Money, amount_of
from beancount_mcp.services.actions import ActionService
from beancount_mcp.models.proposals import Proposal, brief
from beancount_mcp.models.imports import ImportReview, ImportSummary, Statement, StatementLine
from beancount_mcp.models.budgets import BudgetStatus, BudgetSuggestion
from beancount_mcp.models.checks import Finding
from beancount_mcp.models.goals import GoalStatus
from beancount_mcp.models.analytics import Breakdown, BreakdownRequest
from beancount_mcp.models.holdings import Holdings
from beancount_mcp.models.debt import DebtPlan, DebtPlanRequest
from beancount_mcp.models.forecast import Forecast, ForecastRequest, Patterns
from beancount_mcp.models.tax import TaxSummary
from beancount_mcp.models.reports import IncomeStatement
from beancount_mcp.models.recurring import RecurringStatus, RecurringSuggestion
from beancount_mcp.services.changes import ChangeService
from beancount_mcp.ledger import profile_items
from beancount_mcp.models import Provenance, SetProfileItem
from beancount_mcp.models.declarative import RecipeDefinition
from beancount_mcp.services.imports import ImportService
from beancount_mcp.services.profiles import ProfileService
from beancount_mcp.services.reconciliation import ReconciliationService
from beancount_mcp.services.receipts import ReceiptAccess, ReceiptService
from beancount_mcp.services.ledgers import LedgerService
from beancount_mcp.services.resolve import resolve_account, resolve_params
from beancount_mcp.services.views import ViewService

CASH_KINDS = {"checking", "savings", "cash", "ewallet"}
FUNDING_ROOTS = ("Assets", "Liabilities")


def briefed(function):
    """Return what an agent is shown of a proposal: a summary, and the whole operation only when it is small."""

    @wraps(function)
    async def wrapper(*args, **kwargs):
        result = await function(*args, **kwargs)
        return [brief(change) for change in result] if isinstance(result, list) else brief(result)

    return wrapper


def evaluate_expression(expression: str) -> dict:
    """The value of a formula, in the shape both transports report it.

    `calc` knows only arithmetic; turning its refusal into the service's error lives here so the HTTP router and the
    MCP server share one answer instead of importing each other's helpers.
    """
    from beancount_mcp.calc import CalcError, evaluate

    try:
        result = evaluate(expression)
    except CalcError as error:
        raise RecipeError(str(error)) from error
    return {
        "expression": result.expression,
        "value": format(result.value, "f"),
        "exact": format(result.exact.normalize(), "f"),
        "places": result.places,
    }


class AgentService:
    def __init__(
        self,
        store: LedgerStore,
        ledgers: LedgerService,
        changes: ChangeService,
        actions: ActionService,
        views: ViewService,
        imports: ImportService,
        receipts: ReceiptService,
        profiles: ProfileService,
        reconciliation: ReconciliationService,
    ):
        self._store = store
        self._ledgers = ledgers
        self._changes = changes
        self._actions = actions
        self._views = views
        self._imports = imports
        self._receipts = receipts
        self._profiles = profiles
        self._reconciliation = reconciliation

    async def resolve_ledger(self, ledger: str | None) -> str:
        """The named ledger, or the only one when there is exactly one."""
        if ledger:
            return ledger
        ids = [info.id for info in await self._ledgers.list_ledgers()]
        if len(ids) == 1:
            return ids[0]
        raise RecipeError(
            "no ledgers exist yet, create one first" if not ids else f"name the ledger: {', '.join(ids)}"
        )

    async def list_ledgers(self) -> list[LedgerInfo]:
        return await self._ledgers.list_ledgers()

    async def accounts(self, ledger: str | None, include_closed: bool = False) -> list[AccountInfo]:
        ledger_id = await self.resolve_ledger(ledger)
        accounts = await self._ledgers.list_accounts(ledger_id)
        visible = [a for a in accounts if include_closed or a.close_date is None]
        return [a.model_copy(update={"details": for_agent(a.details)}) for a in visible]

    async def create_ledger(self, request: CreateLedgerRequest) -> LedgerInfo:
        status = await self._ledgers.create_ledger(request)
        return LedgerInfo(id=status.id, layout=status.layout, version=status.version)

    def account_types(self) -> list[KindInfo]:
        return self._actions.list_kinds()

    async def balances(self, ledger: str | None, account: str | None, as_of: dt.date | None) -> list[AccountBalance]:
        """Balances per account. `account` keeps that account and its sub-accounts."""
        ledger_id = await self.resolve_ledger(ledger)
        result = await self._ledgers.balances(ledger_id, as_of)
        prefix = await self.lookup(ledger_id, account, subtree=True)
        if prefix:
            result = [b for b in result if b.account == prefix or b.account.startswith(prefix + ":")]
        return result

    async def search(
        self, ledger: str | None, text: str | None, account: str | None, start: dt.date | None,
        end: dt.date | None, tag: str | None, limit: int, offset: int = 0,
    ) -> TransactionResults:
        ledger_id = await self.resolve_ledger(ledger)
        account = await self.lookup(ledger_id, account, subtree=True)
        size = min(limit, 100)
        page = await self._ledgers.list_transactions(
            ledger_id, account=account, start=start, end=end, text=text, tag=tag, limit=size, offset=offset
        )
        more = offset + len(page.items) < page.total
        return TransactionResults(total=page.total, offset=offset, next_offset=offset + len(page.items) if more else None, items=page.items)

    async def transaction(self, ledger: str | None, transaction_id: str) -> Transaction:
        """One transaction by its id, which also appears in checks, open items, import matches and proposals."""
        return await self._ledgers.get_transaction(await self.resolve_ledger(ledger), transaction_id)

    async def proposal(self, ledger: str | None, change_id: str, full: bool = False) -> Proposal:
        """One proposal by id, with its whole operation when asked or when it is small."""
        return brief(await self._changes.get(await self.resolve_ledger(ledger), change_id), full)

    async def check_approval_request(self, ledger: str | None, change_id: str, caller: Caller, bind_session: bool = True):
        """Refuse before asking the user when this client may not have this proposal approved: only the session that made it may.

        `bind_session` is false on connections that have no lasting session (every call carries a fresh id); there the client
        must still match and the user still sees the exact operation before anything is committed."""
        ledger_id = await self.resolve_ledger(ledger)
        change = await self._changes.get(ledger_id, change_id)
        wrong_client = change.caller.client_id != caller.client_id
        wrong_session = bind_session and change.caller.session_id != caller.session_id  # a proposal with no recorded session is approvable only by a call with none either
        if wrong_client or wrong_session:
            raise ApprovalRequired("an MCP client can request approval only for its own proposal")
        return ledger_id

    async def approve_after_elicitation(
        self, ledger: str | None, change_id: str, caller: Caller, bind_session: bool = True
    ) -> Proposal:
        """Approve an MCP proposal after its client has elicited the user's decision.

        This is deliberately not exposed by either transport as a general approval
        operation.  The MCP adapter calls it only after an accepted elicitation whose
        contents it generated from the stored proposal.
        """
        ledger_id = await self.check_approval_request(ledger, change_id, caller, bind_session)
        return brief(await self._changes.approve(ledger_id, change_id, None, caller, elicited=True), True)

    async def recipes(self, ledger: str | None, account: str) -> list[RecipeInfo]:
        ledger_id = await self.resolve_ledger(ledger)
        return await self._actions.list_recipes(ledger_id, await self.lookup(ledger_id, account))

    async def open_items(self, ledger: str | None, account: str | None) -> list[OpenItems]:
        ledger_id = await self.resolve_ledger(ledger)
        return await self._views.open_items(ledger_id, await self.lookup(ledger_id, account))

    async def due(self, ledger: str | None, within_days: int | None) -> list[DueItem]:
        return await self._views.due(await self.resolve_ledger(ledger), within_days, None)

    async def pools(self, ledger: str | None) -> list[PoolStatus]:
        return await self._views.pools(await self.resolve_ledger(ledger), None)

    async def financial_position(self, ledger: str | None, interval: str, points: int) -> FinancialPosition:
        return await self._views.financial_position(await self.resolve_ledger(ledger), interval, points)

    async def imports(self, ledger: str | None) -> list[ImportSummary]:
        return await self._imports.summaries(await self.resolve_ledger(ledger))

    async def import_review(self, ledger: str | None, import_id: str, only_new: bool, limit: int) -> ImportReview:
        return await self._reconciliation.review(await self.resolve_ledger(ledger), import_id, only_new, limit)

    @briefed
    async def propose_import(
        self, ledger: str | None, import_id: str, categories: dict[int, str], default_account: str | None,
        skip: list[int], include: list[int], assert_balance: bool, note: str | None, caller: Caller, version: str | None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        accounts = await self._ledgers.list_accounts(ledger_id)
        categories = {number: resolve_account(accounts, name) for number, name in categories.items()}
        default = resolve_account(accounts, default_account) if default_account else None
        return await self._imports.propose(
            ledger_id, import_id, categories, default, skip, include, assert_balance, note, caller, version
        )

    async def income_statement(
        self, ledger: str | None, start: dt.date | None, end: dt.date | None, account: str | None, depth: int | None,
        interval: str | None, compare: bool,
    ) -> IncomeStatement:
        ledger_id = await self.resolve_ledger(ledger)
        prefix = await self.lookup(ledger_id, account, subtree=True)
        return await self._views.income_statement(ledger_id, start, end, depth, prefix, interval, compare)

    async def breakdown(self, ledger: str | None, request: BreakdownRequest) -> Breakdown:
        ledger_id = await self.resolve_ledger(ledger)
        if request.account:
            request = request.model_copy(update={"account": await self.lookup(ledger_id, request.account, subtree=True)})
        return await self._views.breakdown(ledger_id, request)

    async def forecast(self, ledger: str | None, request: ForecastRequest) -> Forecast:
        ledger_id = await self.resolve_ledger(ledger)
        if request.accounts:
            request = request.model_copy(update={"accounts": [await self.lookup(ledger_id, name, subtree=True) for name in request.accounts]})
        return await self._views.forecast(ledger_id, request)

    async def debt_plan(self, ledger: str | None, request: DebtPlanRequest) -> DebtPlan:
        ledger_id = await self.resolve_ledger(ledger)
        if request.debts:
            request = request.model_copy(update={"debts": [d.model_copy(update={"account": await self.lookup(ledger_id, d.account)}) for d in request.debts]})
        return await self._views.debt_plan(ledger_id, request)

    async def holdings(self, ledger: str | None) -> Holdings:
        return await self._views.holdings(await self.resolve_ledger(ledger))

    async def patterns(self, ledger: str | None, kind: str, account: str | None, depth: int) -> Patterns:
        ledger_id = await self.resolve_ledger(ledger)
        prefix = await self.lookup(ledger_id, account, subtree=True) if account else None
        return await self._views.patterns(ledger_id, kind, prefix, depth)

    async def tax_summary(self, ledger: str | None, year: str | None) -> TaxSummary:
        return await self._views.tax_summary(await self.resolve_ledger(ledger), year)

    async def goals(self, ledger: str | None) -> list[GoalStatus]:
        return await self._views.goals(await self.resolve_ledger(ledger))

    async def checks(self, ledger: str | None, stale_days: int) -> list[Finding]:
        return await self._views.checks(await self.resolve_ledger(ledger), stale_days)

    async def budgets(self, ledger: str | None) -> list[BudgetStatus]:
        return await self._views.budgets(await self.resolve_ledger(ledger))

    async def budget_suggestions(self, ledger: str | None) -> list[BudgetSuggestion]:
        return await self._views.budget_suggestions(await self.resolve_ledger(ledger))

    async def recurring(self, ledger: str | None, within_days: int, lookback_days: int) -> list[RecurringStatus]:
        return await self._views.recurring(await self.resolve_ledger(ledger), within_days, lookback_days)

    async def recurring_suggestions(self, ledger: str | None) -> list[RecurringSuggestion]:
        return await self._views.recurring_suggestions(await self.resolve_ledger(ledger))

    @briefed
    async def propose_recurring(
        self, ledger: str | None, item: str, amount: Money | None, date: dt.date | None, due: dt.date | None,
        note: str | None, caller: Caller, version: str | None,
    ) -> PendingChange:
        """Record one occurrence of a recurring item: the transaction the schedule describes, tied to the date it was due."""
        ledger_id = await self.resolve_ledger(ledger)
        statuses = {s.id: s for s in await self._views.recurring(ledger_id, DEFAULT_WITHIN_DAYS, DEFAULT_LOOKBACK_DAYS)}
        status = statuses.get(item)
        if status is None:
            known = ", ".join(sorted(statuses)) or "none are set up"
            raise RecipeError(f"no recurring item {item!r} (known: {known}). Only the user can add one")
        if amount is None and status.variable:
            raise RecipeError(f"{status.title} varies each time: give the amount")
        money = amount_of(amount, [status.amount.currency], "amount") if amount is not None else status.amount
        happened = date or dt.date.today()
        due_date = due or (status.occurrences[0].date if status.occurrences else happened)
        transaction = TransactionInput(
            date=happened, payee=status.payee, narration=status.narration or status.title,
            postings=[
                Posting(account=status.to_account, units=Amount(number=money.number, currency=money.currency)),
                Posting(account=status.from_account, units=Amount(number=-money.number, currency=money.currency)),
            ],
            meta={"recurring": item, "due": due_date.isoformat()},
        )
        return await self.propose_operation(
            ledger_id, AddTransaction(transaction=transaction), note, caller, version,
            provenance=Provenance(kind="recurring", ref=item, detail=f"due {due_date}"),
        )

    @property
    def receipt_access(self) -> ReceiptAccess:
        return self._receipts.access

    async def read_receipt(self, ledger: str | None, reference: str, with_pictures: bool = False):
        """The text and/or picture of a receipt, as far as this deployment allows."""
        return await self._receipts.read(await self.resolve_ledger(ledger), reference, with_pictures)

    async def _receipt_paths(self, ledger_id: str, receipt: str | None) -> list[str]:
        return [await self._receipts.find(ledger_id, receipt)] if receipt else []

    async def preferences(self, ledger: str | None) -> Guidance:
        """The user's standing rules and the other names they give accounts, for an agent to apply before recording."""
        profile = (await self._profiles.get(await self.resolve_ledger(ledger))).profile
        return Guidance(
            preferences={key: item.text for key, item in sorted(profile.preferences.items())},
            aliases={account: list(item.names) for account, item in sorted(profile.aliases.items())},
        )

    async def setup(self, ledger: str | None, item: str) -> dict:
        """What can be set up of one kind: its schema and what is there now. The agent proposes changes; a person approves."""
        ledger_id = await self.resolve_ledger(ledger)
        profile = (await self._profiles.get(ledger_id)).profile
        model, _, collection = profile_items.ITEMS[item]
        current = getattr(profile, collection)
        return {
            "item": item,
            "schema": model.model_json_schema(),
            "current": {key: value.model_dump(mode="json", exclude_none=True) for key, value in current.items()},
        }

    @briefed
    async def propose_setup(
        self, ledger: str | None, item: str, item_id: str, value: dict | None, note: str | None, caller: Caller, version: str | None
    ) -> PendingChange:
        operation = SetProfileItem(item=item, id=item_id, value=value)  # type: ignore[arg-type]
        return await self.propose_operation(ledger, operation, note, caller, version, provenance=Provenance(kind="setup", ref=f"{item}:{item_id}"))

    async def preview_recipe(self, ledger: str | None, recipe_id: str, definition: RecipeDefinition | None, account: str, params: dict) -> Operation:
        ledger_id = await self.resolve_ledger(ledger)
        accounts = await self._ledgers.list_accounts(ledger_id)
        found, resolved = await self._find(ledger_id, account), resolve_params(accounts, params)
        if definition is None:
            return await self._actions.preview_existing(ledger_id, found, recipe_id, resolved)
        return await self._actions.preview(ledger_id, recipe_id, definition, found, resolved)

    @briefed
    async def propose_reconciliation(
        self, ledger: str | None, import_id: str, assert_balance: bool, note: str | None, caller: Caller, version: str | None
    ) -> PendingChange:
        return await self._reconciliation.propose(await self.resolve_ledger(ledger), import_id, assert_balance, note, caller, version)

    async def submit_statement(
        self, ledger: str | None, account: str, currency: str, lines: list, opening_balance, closing_balance,
        start: dt.date | None, end: dt.date | None, label: str, document: str | None,
    ) -> ImportReview:
        """Lines an agent read from a statement document, kept so they can be reconciled and imported. The arithmetic must hold."""
        ledger_id = await self.resolve_ledger(ledger)
        statement = Statement(
            format="agent", currency=currency.upper(), opening_balance=opening_balance, closing_balance=closing_balance,
            start=start, end=end, lines=[StatementLine(**line) for line in lines],
        )
        found = await self._find(ledger_id, account)
        return await self._reconciliation.submit(ledger_id, found, statement, label, document)

    async def reference_rate_status(self) -> ReferenceRateStatus:
        return await self._views.reference_rate_status()

    async def submit(
        self,
        ledger: str | None,
        request: SubmitChangeRequest,
        caller: Caller,
        version: str | None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        if version is None:
            version = (await self._ledgers.get_ledger(ledger_id)).version
        return await self._changes.submit(ledger_id, request, caller, version)

    async def _chart(self, ledger_id: str, opening: list[NewAccount] | None = None) -> list[AccountInfo]:
        """The open accounts, plus those this proposal opens, which it may use like any other."""
        accounts = await self._ledgers.list_accounts(ledger_id)
        if opening:
            opening_logic.check(opening, accounts)
            accounts = [*accounts, *opening_logic.as_infos(opening, dt.date.today())]
        return accounts

    async def _find(self, ledger_id: str, name: str, roots: tuple[str, ...] | None = None, opening: list[NewAccount] | None = None) -> str:
        return resolve_account(await self._chart(ledger_id, opening), name, roots)

    @briefed
    async def propose_action(
        self, ledger: str | None, account: str, recipe: str, params: dict[str, Any], note: str | None,
        caller: Caller, version: str | None, receipt: str | None = None, splits: list[SplitLine] | None = None,
        opening: list[NewAccount] | None = None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        accounts = await self._chart(ledger_id, opening)
        account = resolve_account(accounts, account)
        params = resolve_params(accounts, params)
        request = SubmitChangeRequest(
            action=ActionRequest(account=account, recipe=recipe, params=params), note=note,
            receipts=await self._receipt_paths(ledger_id, receipt), splits=splits or [], open_accounts=opening or [],
        )
        return await self.submit(ledger_id, request, caller, version)

    @briefed
    async def propose_operation(
        self, ledger: str | None, operation: Operation, note: str | None, caller: Caller, version: str | None,
        receipt: str | None = None, provenance: Provenance | None = None, opening: list[NewAccount] | None = None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        request = SubmitChangeRequest(
            operation=operation, note=note, receipts=await self._receipt_paths(ledger_id, receipt), provenance=provenance, open_accounts=opening or [],
        )
        return await self.submit(ledger_id, request, caller, version)

    async def lookup(self, ledger: str | None, name: str | None, subtree: bool = False) -> str | None:
        """An account named loosely, for read filters. With `subtree`, a bare prefix such as Assets also passes."""
        if not name:
            return None
        ledger_id = await self.resolve_ledger(ledger)
        accounts = await self._ledgers.list_accounts(ledger_id)
        try:
            return resolve_account(accounts, name)
        except RecipeError:
            if subtree and any(a.name.startswith(name + ":") for a in accounts):
                return name
            raise

    async def _kind(self, ledger_id: str, account: str, opening: list[NewAccount] | None = None) -> tuple[str | None, AccountInfo]:
        info = next((a for a in await self._chart(ledger_id, opening) if a.name == account), None)
        if info is None or info.close_date is not None:
            raise RecipeError(f"account {account} is not open")
        return info.type, info

    @briefed
    async def expense(
        self, ledger: str | None, from_account: str, expense_account: str | None, amount: Money | None,
        date: dt.date | None, payee: str | None, narration: str, note: str | None, caller: Caller, version: str | None,
        receipt: str | None = None, splits: list[ExpenseSplit] | None = None, opening: list[NewAccount] | None = None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        from_account = await self._find(ledger_id, from_account, FUNDING_ROOTS, opening)
        kind, info = await self._kind(ledger_id, from_account, opening)
        parts: list[SplitLine] = []
        if splits:
            if len(splits) < 2:
                raise RecipeError("a split has at least two parts: give one expense_account and an amount for a single expense")
            for part in splits:
                parts.append(SplitLine(account=await self._find(ledger_id, part.account, ("Expenses",), opening), amount=amount_of(part.amount, info.currencies, f"amount of {part.account}")))
            total = split_total(parts)
            if amount is not None:
                given = amount_of(amount, info.currencies, "amount")
                if (given.number, given.currency) != (total.number, total.currency):
                    raise RecipeError(f"the parts add up to {total.number} {total.currency} but the amount is {given.number} {given.currency}: one of them is wrong, check against the receipt")
            amount, expense_account = total, parts[0].account
        elif expense_account is None or amount is None:
            raise RecipeError("give an expense_account and an amount, or splits to spread it over several accounts")
        else:
            expense_account = await self._find(ledger_id, expense_account, ("Expenses",), opening)
        params = _clean({"expense_account": expense_account, "amount": amount, "date": date, "payee": payee, "narration": narration})
        recipe = "spend" if kind in CASH_KINDS else "purchase" if kind == "credit_card" else None
        if recipe:
            return await self.propose_action(ledger_id, from_account, recipe, params, note, caller, version, receipt, parts, opening)
        money = amount_of(amount, info.currencies, "amount")
        legs = [(line.account, line.amount.number) for line in parts] if parts else [(expense_account, money.number)]
        return await self._plain(ledger_id, date, payee, narration, [*legs, (from_account, -money.number)], money.currency, note, caller, version, receipt, opening)

    @briefed
    async def income(
        self, ledger: str | None, to_account: str, income_account: str, amount: Money,
        date: dt.date | None, payee: str | None, narration: str, note: str | None, caller: Caller, version: str | None,
        receipt: str | None = None, opening: list[NewAccount] | None = None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        to_account = await self._find(ledger_id, to_account, FUNDING_ROOTS, opening)
        income_account = await self._find(ledger_id, income_account, ("Income",), opening)
        kind, info = await self._kind(ledger_id, to_account, opening)
        if kind in CASH_KINDS:
            params = _clean({"from_account": income_account, "amount": amount, "date": date, "payee": payee, "narration": narration})
            return await self.propose_action(ledger_id, to_account, "receive", params, note, caller, version, receipt, None, opening)
        money = amount_of(amount, info.currencies, "amount")
        return await self._plain(ledger_id, date, payee, narration, [(to_account, money.number), (income_account, -money.number)], money.currency, note, caller, version, receipt, opening)

    @briefed
    async def transfer(
        self, ledger: str | None, from_account: str, to_account: str, amount: Money, received: Money | None,
        rate: Any, date: dt.date | None, narration: str, note: str | None, caller: Caller, version: str | None,
        receipt: str | None = None, opening: list[NewAccount] | None = None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        from_account = await self._find(ledger_id, from_account, FUNDING_ROOTS, opening)
        to_account = await self._find(ledger_id, to_account, FUNDING_ROOTS, opening)
        kind, info = await self._kind(ledger_id, from_account, opening)
        if kind in CASH_KINDS:
            params = _clean({"to_account": to_account, "amount": amount, "received": received, "rate": rate, "date": date, "narration": narration})
            return await self.propose_action(ledger_id, from_account, "transfer", params, note, caller, version, receipt, None, opening)
        if received is not None or rate is not None:
            raise RecipeError(f"{from_account} has no type with currency conversion, set its type to convert on transfer")
        money = amount_of(amount, info.currencies, "amount")
        return await self._plain(ledger_id, date, None, narration or "Transfer", [(to_account, money.number), (from_account, -money.number)], money.currency, note, caller, version, receipt, opening)

    async def _plain(self, ledger_id, date, payee, narration, legs, currency, note, caller, version, receipt=None, opening=None) -> PendingChange:
        transaction = TransactionInput(
            date=date or dt.date.today(),
            payee=payee,
            narration=narration,
            postings=[Posting(account=name, units=Amount(number=number, currency=currency)) for name, number in legs],
        )
        return await self.propose_operation(ledger_id, AddTransaction(transaction=transaction), note, caller, version, receipt, opening=opening)

    @briefed
    async def pending(self, ledger: str | None, status: ChangeStatus | None, caller: Caller) -> list[PendingChange]:
        """Proposed changes, restricted to this client's own so sessions do not see each other's drafts."""
        ledger_id = await self.resolve_ledger(ledger)
        changes = await self._changes.list(ledger_id, status)
        return [c for c in changes if c.caller.client_id == caller.client_id]

    @briefed
    async def withdraw(self, ledger: str | None, change_id: str, note: str | None, caller: Caller) -> PendingChange:
        return await self._changes.withdraw(await self.resolve_ledger(ledger), change_id, note, caller)

    @briefed
    async def reconcile(
        self, ledger: str | None, account: str, amount: Money, date: dt.date | None, pad_account: str | None,
        note: str | None, caller: Caller, version: str | None,
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        account = await self._find(ledger_id, account)
        if pad_account:
            pad_account = await self._find(ledger_id, pad_account, ("Equity", "Expenses", "Income"))
        _, info = await self._kind(ledger_id, account)
        money = amount_of(amount, info.currencies, "amount") if not isinstance(amount, Amount) else amount
        operation = Reconcile(account=account, date=date or dt.date.today(), amount=money, pad_account=pad_account)
        return await self.propose_operation(ledger_id, operation, note, caller, version)

    @briefed
    async def open_account(
        self, ledger: str | None, account: str, type: str | None, currencies: list[str], date: dt.date | None,
        note: str | None, caller: Caller, version: str | None,
    ) -> PendingChange:
        operation = OpenAccount(account=account, date=date or dt.date.today(), currencies=currencies, type=type)
        return await self.propose_operation(ledger, operation, note, caller, version)

    @briefed
    async def close_account(
        self, ledger: str | None, account: str, date: dt.date | None, note: str | None, caller: Caller, version: str | None
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        operation = CloseAccount(account=await self._find(ledger_id, account), date=date or dt.date.today())
        return await self.propose_operation(ledger_id, operation, note, caller, version)

    @briefed
    async def amend_transaction(
        self, ledger: str | None, transaction_id: str, date: dt.date | None, payee: str | None,
        narration: str | None, tags: list[str] | None, note: str | None, caller: Caller, version: str | None,
    ) -> PendingChange:
        """Change the descriptive fields of a recorded transaction. Its postings are left alone."""
        ledger_id = await self.resolve_ledger(ledger)
        changes: dict[str, Any] = {
            key: value for key, value in {"date": date, "narration": narration, "tags": tags}.items() if value is not None
        }
        if payee is not None:
            changes["payee"] = payee or None
        if not changes:
            raise RecipeError("say what to change: date, payee, narration or tags. To change amounts, delete it and record it again")
        current = await self._ledgers.get_transaction(ledger_id, transaction_id)
        transaction = TransactionInput(**{**current.model_dump(exclude={"id"}), **changes})
        operation = UpdateTransaction(id=transaction_id, transaction=transaction)
        return await self.propose_operation(ledger_id, operation, note, caller, version)

    @briefed
    async def delete_transaction(
        self, ledger: str | None, transaction_id: str, note: str | None, caller: Caller, version: str | None
    ) -> PendingChange:
        ledger_id = await self.resolve_ledger(ledger)
        await self._ledgers.get_transaction(ledger_id, transaction_id)
        return await self.propose_operation(ledger_id, DeleteTransaction(id=transaction_id), note, caller, version)


def _clean(params: dict[str, Any]) -> dict[str, Any]:
    """Drop unset values and make the rest JSON-ready for the recipe's own validation."""
    return {
        key: to_jsonable_python(value) for key, value in params.items() if value is not None and value != ""
    }
