import asyncio
import re
import calendar
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from beancount.core import prices

from beancount_mcp.ledger import budgets as budget_logic
from beancount_mcp.ledger import checks as check_logic
from beancount_mcp.ledger import goals as goal_logic
from beancount_mcp.ledger import analytics, debt, patterns, recurring, reports, views
from beancount_mcp.ledger import forecast as forecasting
from beancount_mcp.ledger.conversion import Rates
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.ledger.profile import ProfileStore
from beancount_mcp.ledger.store import LedgerStore
from beancount_mcp.models.views import (
    AllocationItem, DueItem, FinancialPosition, OpenItems, PoolStatus, PositionPoint,
    PositionTotal, ReferenceRateStatus, ReferenceValue,
)
from beancount_mcp.models.checks import Finding
from beancount_mcp.models.goals import GoalStatus
from beancount_mcp.models.budgets import Budget, BudgetStatus, BudgetSuggestion
from beancount_mcp import tax
from beancount_mcp.models.analytics import Breakdown, BreakdownRequest
from beancount_mcp.ledger import holdings as holdings_logic
from beancount_mcp.models.holdings import Holdings
from beancount_mcp.models.debt import DebtPlan, DebtPlanRequest
from beancount_mcp.models.forecast import Forecast, ForecastRequest, Patterns
from beancount_mcp.models.tax import TaxSettings, TaxSummary
from beancount_mcp.models.reports import IncomeStatement
from beancount_mcp.models.recurring import RecurringStatus, RecurringSuggestion
from beancount_mcp.services.reference_rates import RateResult, ReferenceRateService


class ViewService:
    """Summaries that answer "what is open, due or available" without the caller adding up postings."""

    def __init__(self, store: LedgerStore, reference_rates: ReferenceRateService):
        self._store = store
        self._rates = reference_rates

    async def open_items(self, ledger_id: str, account: str | None) -> list[OpenItems]:
        return await asyncio.to_thread(self._open_items, ledger_id, account)

    async def due(self, ledger_id: str, within_days: int | None, today: dt.date | None) -> list[DueItem]:
        return await asyncio.to_thread(self._due, ledger_id, within_days, today or dt.date.today())

    async def pools(self, ledger_id: str, today: dt.date | None) -> list[PoolStatus]:
        return await asyncio.to_thread(self._pools, ledger_id, today or dt.date.today())

    async def financial_position(
        self, ledger_id: str, interval: str, points: int, today: dt.date | None = None
    ) -> FinancialPosition:
        return await asyncio.to_thread(self._financial_position, ledger_id, interval, points, today or dt.date.today())

    async def recurring(
        self, ledger_id: str, within_days: int, lookback_days: int, today: dt.date | None = None
    ) -> list[RecurringStatus]:
        return await asyncio.to_thread(self._recurring, ledger_id, within_days, lookback_days, today or dt.date.today())

    async def recurring_suggestions(self, ledger_id: str, today: dt.date | None = None) -> list[RecurringSuggestion]:
        return await asyncio.to_thread(self._suggestions, ledger_id, today or dt.date.today())

    async def income_statement(
        self, ledger_id: str, start: dt.date | None, end: dt.date | None, depth: int | None, account: str | None,
        interval: str | None, compare: bool, today: dt.date | None = None,
    ) -> IncomeStatement:
        today = today or dt.date.today()
        start, end = start or today.replace(day=1), end or today
        if start > end:
            raise RecipeError(f"the period starts after it ends ({start} to {end})")
        if depth is None:
            depth = account.count(":") + 2 if account else 2
        return await asyncio.to_thread(self._income_statement, ledger_id, start, end, depth, account, interval, compare)

    async def breakdown(self, ledger_id: str, request: BreakdownRequest, today: dt.date | None = None) -> Breakdown:
        return await asyncio.to_thread(self._breakdown, ledger_id, request, today or dt.date.today())

    async def forecast(self, ledger_id: str, request: ForecastRequest, today: dt.date | None = None) -> Forecast:
        return await asyncio.to_thread(self._forecast, ledger_id, request, today or dt.date.today())

    async def debt_plan(self, ledger_id: str, request: DebtPlanRequest, today: dt.date | None = None) -> DebtPlan:
        return await asyncio.to_thread(self._debt_plan, ledger_id, request, today or dt.date.today())

    async def holdings(self, ledger_id: str, today: dt.date | None = None) -> Holdings:
        return await asyncio.to_thread(self._holdings, ledger_id, today or dt.date.today())

    async def patterns(self, ledger_id: str, kind: str, account: str | None, depth: int, today: dt.date | None = None) -> Patterns:
        return await asyncio.to_thread(self._patterns, ledger_id, kind, account, depth, today or dt.date.today())

    async def tax_summary(self, ledger_id: str, year: str | None = None, today: dt.date | None = None) -> TaxSummary:
        return await asyncio.to_thread(self._tax_summary, ledger_id, year, today or dt.date.today())

    async def tax_settings(self, ledger_id: str) -> TaxSettings:
        return await asyncio.to_thread(self._tax_settings, ledger_id)

    async def budgets(self, ledger_id: str, today: dt.date | None = None) -> list[BudgetStatus]:
        return await asyncio.to_thread(self._budgets, ledger_id, today or dt.date.today())

    async def budget_suggestions(self, ledger_id: str, today: dt.date | None = None) -> list[BudgetSuggestion]:
        return await asyncio.to_thread(self._budget_suggestions, ledger_id, today or dt.date.today())

    async def goals(self, ledger_id: str, today: dt.date | None = None) -> list[GoalStatus]:
        return await asyncio.to_thread(self._goals, ledger_id, today or dt.date.today())

    async def checks(self, ledger_id: str, stale_days: int, today: dt.date | None = None) -> list[Finding]:
        return await asyncio.to_thread(self._checks, ledger_id, stale_days, today or dt.date.today())

    async def reference_rate_status(self) -> ReferenceRateStatus:
        return await asyncio.to_thread(self._rates.status)

    async def refresh_reference_rates(self, ledger_id: str) -> ReferenceRateStatus:
        """Throw the cache away and price the ledger again, so one click has something to show for itself."""
        await asyncio.to_thread(self._rates.refresh)
        position = await self.financial_position(ledger_id, "month", 12)
        return position.valuation

    def _open_items(self, ledger_id: str, account: str | None) -> list[OpenItems]:
        ledger = self._store.open(ledger_id)
        entries = ledger.load()[0]
        accounts = ledger.accounts()
        if account is not None:
            if account not in {a.name for a in accounts}:
                raise RecipeError(f"account {account} does not exist")
            names = [account]
        else:
            names = views.open_item_accounts(accounts)
        return [views.open_items(entries, name) for name in names]

    def _due(self, ledger_id: str, within_days: int | None, today: dt.date) -> list[DueItem]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        return views.due_items(ledger.load()[0], ledger.accounts(), profile, today, within_days)

    def _recurring(self, ledger_id: str, within_days: int, lookback_days: int, today: dt.date) -> list[RecurringStatus]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        transactions = ledger.transactions()
        items = [recurring.status(rid, item, transactions, today, within_days, lookback_days) for rid, item in profile.recurring.items()]
        return sorted(items, key=lambda s: (s.occurrences[0].date if s.occurrences else dt.date.max, s.id))

    def _suggestions(self, ledger_id: str, today: dt.date) -> list[RecurringSuggestion]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        return recurring.suggest(ledger.transactions(), profile.recurring, today)

    def _income_statement(self, ledger_id, start, end, depth, account, interval, compare) -> IncomeStatement:
        ledger = self._store.open(ledger_id)
        if account is not None and not any(a.name == account or a.name.startswith(account + ":") for a in ledger.accounts()):
            raise RecipeError(f"no account or group {account!r}")
        return reports.income_statement(ledger.load()[0], ledger_id, start, end, depth, account, interval, compare)

    def _breakdown(self, ledger_id: str, request: BreakdownRequest, today: dt.date) -> Breakdown:
        ledger = self._store.open(ledger_id)
        if request.account is not None and not any(a.name == request.account or a.name.startswith(request.account + ":") for a in ledger.accounts()):
            raise RecipeError(f"no account or group {request.account!r}")
        return analytics.breakdown(ledger.load()[0], ledger_id, request, today)

    def _forecast(self, ledger_id: str, request: ForecastRequest, today: dt.date) -> Forecast:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        entries = ledger.load()[0]
        goals = self._goals(ledger_id, today) if profile.goals else []
        return forecasting.forecast(ledger_id, entries, ledger.transactions(), ledger.accounts(), profile, request, today, goals)

    def _debt_plan(self, ledger_id: str, request: DebtPlanRequest, today: dt.date) -> DebtPlan:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        rates = {name: Decimal(str(p.interest_rate)) for name, p in profile.accounts.items() if p.interest_rate is not None}
        return debt.plan(ledger.load()[0], ledger_id, ledger.accounts(), rates, request, today)

    def _holdings(self, ledger_id: str, today: dt.date) -> Holdings:
        return holdings_logic.holdings(self._store.open(ledger_id).load()[0], ledger_id, today)

    def _patterns(self, ledger_id: str, kind: str, account: str | None, depth: int, today: dt.date) -> Patterns:
        ledger = self._store.open(ledger_id)
        if account is not None and not any(a.name == account or a.name.startswith(account + ":") for a in ledger.accounts()):
            raise RecipeError(f"no account or group {account!r}")
        found = {"anomalies": patterns.anomalies, "trends": patterns.trends, "seasonality": patterns.seasonality}.get(kind)
        if found is None:
            raise RecipeError(f"unknown kind {kind!r}: use anomalies, trends or seasonality")
        return found(ledger.transactions(), ledger_id, today, account, depth)

    def _tax_summary(self, ledger_id: str, year: str | None, today: dt.date) -> TaxSummary:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        rules = tax.regime(profile.tax_regime)
        year = year or rules.year_of(today)
        # A tax year is `YYYY-YY` whose closing year follows the opening one, and whose two calendar years exist:
        # `0000-01` matches the shape but has no 6 April to start from.
        if (
            not re.fullmatch(r"\d{4}-\d{2}", year)
            or not 1 <= int(year[:4]) <= 9998
            or (int(year[:4]) + 1) % 100 != int(year[5:])
        ):
            raise RecipeError(f"{year!r} is not a tax year: write it like {rules.year_of(today)}")
        return rules.summarise(ledger.load()[0], ledger_id, profile, year)

    def _tax_settings(self, ledger_id: str) -> TaxSettings:
        profile = ProfileStore(self._store.open(ledger_id).root).load()[0]
        return TaxSettings(regime=profile.tax_regime, regimes=tax.info(), marks=profile.tax_marks)

    def _budgets(self, ledger_id: str, today: dt.date) -> list[BudgetStatus]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        entries = ledger.load()[0]
        order = {"over": 0, "ahead": 1, "ok": 2}
        found = [budget_logic.status(bid, budget, entries, today, self._budget_rates(entries, budget, today)) for bid, budget in profile.budgets.items()]
        return sorted(found, key=lambda s: (order[s.state], s.id))

    def _rates_into(self, entries: list, base: str, currencies: set[str], today: dt.date) -> Rates:
        """What one unit of each currency is worth in `base` today, for references that count several currencies as one.

        The reference rates come first, then the ledger's own price directives. A currency with neither is left out,
        and whoever asked lists its amounts separately.
        """
        quotes = currencies - {base}
        if not quotes:
            return {}
        found: Rates = {currency: (rate, "reference") for currency, rate in self._rates.rates(base, quotes, today).rates.items()}
        price_map = None
        for currency in quotes - found.keys():
            price_map = price_map or prices.build_price_map(entries)
            _, rate = prices.get_price(price_map, (currency, base), today)
            if rate is not None:
                found[currency] = (Decimal(rate), "ledger")
        return found

    def _budget_rates(self, entries: list, budget: Budget, today: dt.date) -> Rates:
        start = budget_logic.period_of(budget, today)[0]
        spent = budget_logic.spent(entries, budget.account, min(start, today - dt.timedelta(days=100)), today)
        return self._rates_into(entries, budget.amount.currency, set(spent), today)

    def _goals(self, ledger_id: str, today: dt.date) -> list[GoalStatus]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        balances = {row.account: {c: Decimal(n) for c, n in row.balances.items()} for row in ledger.balances(today)}
        entries = ledger.load()[0]
        found = []
        for gid, goal in profile.goals.items():
            held = goal_logic.holdings(balances, goal)
            rates = self._rates_into(entries, goal.target.currency, set(held), today)
            found.append(goal_logic.status(gid, goal, balances, today, rates))
        shared = goal_logic.overlapping(profile.goals)
        found = [status.model_copy(update={"overlaps": shared[status.id]}) for status in found]
        order = {"behind": 0, "on_track": 1, "open": 2, "reached": 3}
        return sorted(found, key=lambda s: (order[s.state], s.by or dt.date.max, s.id))

    def _checks(self, ledger_id: str, stale_days: int, today: dt.date) -> list[Finding]:
        ledger = self._store.open(ledger_id)
        entries = ledger.load()[0]
        balances = {row.account: {c: Decimal(n) for c, n in row.balances.items()} for row in ledger.balances(today)}
        return check_logic.checks(entries, ledger.accounts(), balances, ledger.status().errors, today, stale_days)

    def _budget_suggestions(self, ledger_id: str, today: dt.date) -> list[BudgetSuggestion]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        return budget_logic.suggest(ledger.load()[0], profile.budgets, today)

    def _pools(self, ledger_id: str, today: dt.date) -> list[PoolStatus]:
        ledger = self._store.open(ledger_id)
        profile = ProfileStore(ledger.root).load()[0]
        return views.pool_status(ledger.load()[0], profile, today)

    def _financial_position(self, ledger_id: str, interval: str, count: int, today: dt.date) -> FinancialPosition:
        ledger = self._store.open(ledger_id)
        currencies = ledger.operating_currencies()
        if not currencies:
            raise RecipeError("the ledger needs an operating currency for reference valuations")
        base = currencies[0]
        dates = _point_dates(today, interval, count)
        holdings: list[tuple[dt.date, dict[str, Decimal], dict[str, Decimal]]] = []
        quotes: set[str] = set()
        for date in dates:
            held_assets, held_liabilities = _position_totals(ledger.balances(date))
            holdings.append((date, held_assets, held_liabilities))
            quotes |= held_assets.keys() | held_liabilities.keys()
        rate_rows = self._rates.rates_for(base, quotes, dates)
        # A month that has not ended yet is a point like any other, and a provider that has no row for a weekend or a
        # holiday still leaves the day valued: the last known rates stand in, and the point says so.
        rate_rows, inherited = _carried_forward(rate_rows, quotes - {base})
        position_points: list[PositionPoint] = []
        for date, held_assets, held_liabilities in holdings:
            priced = rate_rows[date]
            valuation = priced.status
            if date in inherited:
                valuation = _inherited(valuation, sorted(priced.rates), inherited[date])
            position_points.append(PositionPoint(
                date=date,
                assets=_position_total(held_assets, base, priced.rates),
                liabilities=_position_total(held_liabilities, base, priced.rates),
                net=_position_total(_subtract(held_assets, held_liabilities), base, priced.rates),
                valuation=valuation,
            ))

        current = ledger.balances(today)
        groups: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        for row in current:
            if not row.account.startswith("Assets:"):
                continue
            parts = row.account.split(":")
            group = ":".join(parts[:2])
            for currency, number in row.balances.items():
                groups[group][currency] += Decimal(number)
        today_rates = rate_rows.get(today) or self._rates.rates(base, quotes, today)
        valued = {name: _converted(amounts, base, today_rates.rates) for name, amounts in groups.items()}
        denominator = sum((value for value in valued.values() if value is not None and value > 0), Decimal(0))
        allocation = [
            AllocationItem(
                account=name,
                original=_formatted(amounts),
                reference_value=_reference(valued[name], base),
                share=None if valued[name] is None or denominator == 0 else format((valued[name] / denominator * 100).quantize(Decimal("0.01")), "f"),
            )
            for name, amounts in sorted(groups.items())
        ]
        status = today_rates.status if quotes else self._rates.status()
        return FinancialPosition(
            ledger=ledger_id, ledger_version=ledger.version(), interval=interval, base_currency=base,
            points=position_points, allocation=allocation, valuation=status,
            rates={currency: format(rate, "f") for currency, rate in sorted(today_rates.rates.items())},
        )


def _carried_forward(rate_rows: dict[dt.date, RateResult], needed: set[str]) -> tuple[dict[dt.date, RateResult], dict[dt.date, dt.date]]:
    """Give every day the rates of the last day that had them, so an unfinished month still has a value."""
    merged: dict[str, Decimal] = {}
    filled: dict[dt.date, RateResult] = {}
    inherited: dict[dt.date, dt.date] = {}
    previous: dt.date | None = None
    for date in sorted(rate_rows):
        result = rate_rows[date]
        if not result.rates:
            complete = previous is not None and not (needed - set(merged))
            filled[date] = RateResult(dict(merged), result.status) if complete else result
            if complete:
                inherited[date] = previous
            continue
        merged.update(result.rates)
        complete = not (needed - set(merged))
        filled[date] = RateResult(dict(merged), result.status) if complete else result
        if complete and set(result.rates) != set(merged):
            inherited[date] = previous if previous is not None else date
        previous = date
    return filled, inherited


def _inherited(status: ReferenceRateStatus, covered: list[str], source: dt.date) -> ReferenceRateStatus:
    return ReferenceRateStatus(
        provider=status.provider, enabled=status.enabled, base_currency=status.base_currency,
        observed_on=status.observed_on, fetched_at=status.fetched_at, state="stale",
        covered_currencies=covered, missing_currencies=[],
        message=f"carried forward from {source.isoformat()}",
    )


def _point_dates(today: dt.date, interval: str, count: int) -> list[dt.date]:
    if interval == "week":
        return [today - dt.timedelta(days=7 * offset) for offset in reversed(range(count))]
    dates = []
    year, month = today.year, today.month
    for offset in reversed(range(count)):
        absolute = year * 12 + month - 1 - offset
        point_year, point_month = divmod(absolute, 12)
        if offset == 0:
            dates.append(today)
        else:
            dates.append(dt.date(point_year, point_month + 1, calendar.monthrange(point_year, point_month + 1)[1]))
    return dates


def _position_totals(rows) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    assets: dict[str, Decimal] = defaultdict(Decimal)
    liabilities: dict[str, Decimal] = defaultdict(Decimal)
    for row in rows:
        target = assets if row.account == "Assets" or row.account.startswith("Assets:") else liabilities if row.account == "Liabilities" or row.account.startswith("Liabilities:") else None
        if target is None:
            continue
        for currency, text in row.balances.items():
            number = Decimal(text)
            target[currency] += number if target is assets else -number
    return dict(assets), dict(liabilities)


def _subtract(left: dict[str, Decimal], right: dict[str, Decimal]) -> dict[str, Decimal]:
    return {currency: left.get(currency, Decimal(0)) - right.get(currency, Decimal(0)) for currency in left.keys() | right.keys()}


def _formatted(values: dict[str, Decimal]) -> dict[str, str]:
    return {currency: format(number, "f") for currency, number in sorted(values.items()) if number != 0}


def _converted(values: dict[str, Decimal], base: str, rates: dict[str, Decimal]) -> Decimal | None:
    total = Decimal(0)
    for currency, number in values.items():
        if currency == base:
            total += number
        elif currency in rates:
            total += number * rates[currency]
        else:
            return None
    return total.quantize(Decimal("0.01"))


def _reference(number: Decimal | None, base: str) -> ReferenceValue | None:
    return None if number is None else ReferenceValue(number=format(number, "f"), currency=base)


def _position_total(values: dict[str, Decimal], base: str, rates: dict[str, Decimal]) -> PositionTotal:
    return PositionTotal(original=_formatted(values), reference_value=_reference(_converted(values, base, rates), base))
