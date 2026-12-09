"""Expected balances over the coming days, from the ledger's own history.

Planned items (recurring payments and income) are placed on their dates. What is left, ordinary spending, is projected
from past months by a named method and then simulated many times by resampling past days, so the answer is a range and
a chance, not one number. Everything is deterministic: the same ledger and request give the same forecast.
"""

import calendar
import datetime as dt
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from beancount.core import data

from beancount_mcp.ledger import recurring
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.ledger.stats import ewma, median, quantile, seasonal_indices
from beancount_mcp.messages import say
from beancount_mcp.models.accounts import AccountInfo
from beancount_mcp.models.forecast import Band, Commitment, Forecast, ForecastRequest, GoalCheck, MethodScore, MinBalance, OneOff, Verdict
from beancount_mcp.models.goals import GoalStatus
from beancount_mcp.models.profile import Profile
from beancount_mcp.models.transactions import Transaction

CASH_KINDS = {"checking", "savings", "cash", "ewallet"}
DAYS_PER_MONTH = 365.25 / 12
SEED = 20260101
CHECKPOINT = 7
YEAR_OF_MONTHS = 12
MAX_MONTHS = 36


@dataclass
class History:
    """Ordinary cash movement of the chosen accounts: what is left once planned items are set aside."""

    first_day: dt.date | None = None
    months: list[tuple[int, int]] = field(default_factory=list)
    out: list[float] = field(default_factory=list)
    inflow: list[float] = field(default_factory=list)
    daily_out: list[float] = field(default_factory=list)
    run_days: int = 0
    run_out: float = 0.0


def cash_accounts(accounts: list[AccountInfo], chosen: list[str] | None) -> list[str]:
    if chosen:
        return sorted(a.name for a in accounts if a.close_date is None and any(a.name == c or a.name.startswith(c + ":") for c in chosen))
    return sorted(a.name for a in accounts if a.close_date is None and a.name.startswith("Assets") and (a.type in CASH_KINDS or a.type is None))


def _month_index(day: dt.date) -> int:
    return day.year * 12 + day.month - 1


def _from_index(index: int) -> tuple[int, int]:
    year, month = divmod(index, 12)
    return year, month + 1


def history(transactions: list[Transaction], scope: set[str], currency: str, items: dict[str, recurring.Recurring], today: dt.date) -> History:
    planned = {t.id for rid, item in items.items() for t in recurring.candidates(rid, item, transactions)}
    moves: list[tuple[dt.date, Decimal]] = []
    for t in transactions:
        if t.date > today or t.id in planned or any(p.account.startswith("Equity") for p in t.postings):
            continue  # opening balances are where an account starts, not something spent or earned
        net = sum((p.units.number for p in t.postings if p.account in scope and p.units and p.units.currency == currency), Decimal(0))
        if net != 0:
            moves.append((t.date, net))
    found = History()
    if not moves:
        return found
    found.first_day = min(d for d, _ in moves)
    first, current = _month_index(found.first_day) + 1, _month_index(today)
    months = list(range(max(first, current - MAX_MONTHS), current))
    found.months = [_from_index(i) for i in months]
    out, inflow = defaultdict(float), defaultdict(float)
    per_day: dict[dt.date, float] = defaultdict(float)
    for day, net in moves:
        index = _month_index(day)
        if index in months:
            (inflow if net > 0 else out)[index] += float(abs(net))
            if net < 0:
                per_day[day] += float(-net)
    found.out = [out[i] for i in months]
    found.inflow = [inflow[i] for i in months]
    if months:
        window = months[-12:]
        start = dt.date(*_from_index(window[0]), 1)
        end = dt.date(*_from_index(months[-1]), calendar.monthrange(*_from_index(months[-1]))[1])
        found.daily_out = [per_day.get(start + dt.timedelta(days=n), 0.0) for n in range((end - start).days + 1)]
    else:
        found.run_days = max(1, (today - found.first_day).days + 1)
        found.run_out = sum(float(-n) for d, n in moves if n < 0)
        found.daily_out = [sum(float(-n) for d, n in moves if d == found.first_day + dt.timedelta(days=k) and n < 0) for k in range(found.run_days)]
    return found


def _predict(method: str, series: list[float]) -> float:
    if method == "median":
        return float(median(series[-12:]))
    if method == "ewma":
        return ewma(series[-12:])
    raise ValueError(method)


def backtest(series: list[float]) -> list[tuple[str, int, float]]:
    """Predict each of the last months from the months before it, with each method, and average the misses."""
    scores = []
    for method in ("median", "ewma"):
        errors = [abs(_predict(method, series[:t]) - series[t]) for t in range(max(3, len(series) - 6), len(series))]
        if errors:
            scores.append((method, len(errors), statistics.fmean(errors)))
    indices_ok = len(series) >= 26
    if indices_ok:
        errors = []
        for t in range(max(24, len(series) - 6), len(series)):
            idx = seasonal_indices(series[:t])
            if idx:
                level = statistics.fmean(series[t - 12:t])
                errors.append(abs(level * idx[t % 12] - series[t]))
        if errors:
            scores.append(("seasonal", len(errors), statistics.fmean(errors)))
    return scores


def _budget_monthly(profile: Profile, currency: str) -> float | None:
    per_month = {"week": 52 / 12, "month": 1.0, "year": 1 / 12}
    amounts = [float(b.amount.number) * per_month[b.every] for b in profile.budgets.values() if b.amount.currency == currency]
    return sum(amounts) if amounts else None


def choose(h: History, method: str, profile: Profile, currency: str) -> tuple[str, str, bool]:
    """The method used, why, and whether it is a low-confidence one."""
    n = len(h.out)
    budget = _budget_monthly(profile, currency)
    if method == "seasonal" and n < 24:
        raise RecipeError(say("the seasonal method needs 24 whole months of history and there are %(n)s: use auto, median or ewma", n=n))
    if method == "budget" and budget is None:
        raise RecipeError(say("the budget method needs budgets in %(currency)s: the user can set them in the web interface, or use auto", currency=currency))
    if method == "run_rate" and not h.first_day:
        raise RecipeError(say("there is no history to take a run rate from"))
    if method in ("median", "ewma") and n < 1:
        raise RecipeError(say("the %(method)s method needs at least one whole month of history and there is none yet: use run_rate until a month has passed, or auto", method=method))
    if method != "auto":
        return method, say("chosen by the caller"), method in ("run_rate", "budget") or n < 3
    if n >= 3:
        scores = backtest(h.out)
        if scores:
            best = min(scores, key=lambda s: (s[2], s[0] != "median"))[0]
            return best, say("lowest average miss when tested on the last months (%(n)s whole months of history)", n=n), False
        return "median", say("only %(n)s whole months of history, so the typical month is used with low confidence", n=n), True
    if n >= 1:
        return "median", say("only %(n)s whole month(s) of history, so the typical month is used with low confidence", n=n), True
    days = (h.run_days or 0)
    if days >= 14:
        return "run_rate", say("no whole month of history yet: spending so far over %(days)s days is extended, with low confidence", days=days), True
    if budget is not None:
        return "budget", say("no whole month of history yet: the user's budgets stand in for ordinary spending"), True
    raise RecipeError(say("there is not enough history to forecast ordinary spending (%(days)s day(s) so far, and a few days of rent or a big purchase would be mistaken for a habit): wait until there are two weeks of entries, or ask the user to set budgets, and set recurring items for planned payments", days=days))


def monthly_rates(method: str, h: History, profile: Profile, currency: str, days: list[dt.date]) -> list[float]:
    """Ordinary spending expected on each future day."""
    if method == "run_rate":
        return [h.run_out / h.run_days] * len(days)
    if method == "seasonal":
        idx = seasonal_indices(h.out)
        if idx is None:
            raise RecipeError(say("the seasonal method needs 24 whole months with spending in each of them and there are %(n)s: use auto, median or ewma", n=len(h.out)))
        level = statistics.fmean(h.out[-12:])
        start = _month_index(dt.date(*h.months[0], 1))
        return [level * idx[(_month_index(d) - start) % 12] / calendar.monthrange(d.year, d.month)[1] for d in days]
    monthly = _budget_monthly(profile, currency) if method == "budget" else _predict(method, h.out)
    return [(monthly or 0.0) / DAYS_PER_MONTH] * len(days)


def planned_flows(transactions: list[Transaction], items: dict[str, recurring.Recurring], scope: set[str], currency: str, today: dt.date, horizon: int) -> tuple[list[Commitment], list[str]]:
    found, notes = [], []
    for rid, item in items.items():
        inside_from, inside_to = item.from_account in scope, item.to_account in scope
        if inside_from == inside_to:
            continue
        if item.amount.currency != currency:
            notes.append(say("%(title)s is in %(item_currency)s and is not part of this %(currency)s forecast", title=item.title, item_currency=item.amount.currency, currency=currency))
            continue
        status = recurring.status(rid, item, transactions, today, horizon, recurring.DEFAULT_LOOKBACK_DAYS)
        sign = -1 if inside_from else 1
        for occurrence in status.occurrences:
            day = max(occurrence.date, today + dt.timedelta(days=1))
            if day <= today + dt.timedelta(days=horizon):
                found.append(Commitment(date=day, title=item.title, amount=format(item.amount.number * sign, "f")))
    return sorted(found, key=lambda c: (c.date, c.title)), notes


def _min_block(per_path_min: list[float], middle_path: list[float], days: list[dt.date], buffer: float) -> MinBalance:
    ordered = sorted(per_path_min)
    lowest = min(range(len(middle_path)), key=lambda i: middle_path[i])
    return MinBalance(
        low=_fmt(quantile(ordered, 0.1)), middle=_fmt(quantile(ordered, 0.5)), high=_fmt(quantile(ordered, 0.9)),
        date_of_middle_low=days[lowest], chance_below_buffer=_fmt(100 * sum(1 for m in per_path_min if m < buffer) / len(per_path_min)),
    )


def _fmt(value: float) -> str:
    return format(Decimal(value).quantize(Decimal("0.01")), "f")


def _simulate(cumulative_spend: list[list[float]], planned: list[float], start: float, irregular: float, horizon: int) -> tuple[list[list[float]], list[float]]:
    """Balance on every day of every future, and the lowest each future reaches."""
    steps = []
    running = 0.0
    for day in range(horizon):
        running += planned[day] + irregular
        steps.append(running)
    paths, minimums = [], []
    for spend in cumulative_spend:
        balance = [start + steps[d] - spend[d] for d in range(horizon)]
        paths.append(balance)
        minimums.append(min(min(balance), start))
    return paths, minimums


def _middle(paths: list[list[float]], horizon: int) -> list[float]:
    return [quantile(sorted(path[d] for path in paths), 0.5) for d in range(horizon)]


def _planned_array(commitments: list[Commitment], one_offs: list[OneOff], today: dt.date, horizon: int, currency: str) -> list[float]:
    flows = [0.0] * horizon
    for c in commitments:
        flows[(c.date - today).days - 1] += float(c.amount)
    for o in one_offs:
        if o.amount.currency != currency:
            raise RecipeError(say("the test amount is in %(amount_currency)s but the forecast is in %(currency)s: give it in %(currency)s", amount_currency=o.amount.currency, currency=currency))
        if not today < o.date <= today + dt.timedelta(days=horizon):
            raise RecipeError(say("the test date %(date)s is outside the forecast, which covers %(start)s to %(end)s", date=o.date, start=today + dt.timedelta(days=1), end=today + dt.timedelta(days=horizon)))
        flows[(o.date - today).days - 1] += float(o.amount.number) * (-1 if o.direction == "out" else 1)
    return flows


def forecast(
    ledger: str, entries: list, transactions: list[Transaction], accounts: list[AccountInfo], profile: Profile, request: ForecastRequest,
    today: dt.date, goals: list[GoalStatus] | None = None,
) -> Forecast:
    from beancount_mcp.ledger import read

    scope_names = cash_accounts(accounts, request.accounts)
    if not scope_names:
        raise RecipeError(say("no cash accounts to forecast: name some with `accounts`, or give the checking and savings accounts a type"))
    scope = set(scope_names)
    held: dict[str, Decimal] = defaultdict(Decimal)
    for balance in read.balances(entries, today):
        if balance.account in scope:
            for c, n in balance.balances.items():
                held[c] += Decimal(n)
    currency = (request.currency or (max(held, key=lambda c: abs(held[c])) if held else "GBP")).upper()
    start_balance = float(held.get(currency, Decimal(0)))
    horizon = request.horizon_days
    days = [today + dt.timedelta(days=n) for n in range(1, horizon + 1)]
    buffer = float(Decimal(request.buffer))

    h = history(transactions, scope, currency, profile.recurring, today)
    method, reason, low = choose(h, request.method, profile, currency)
    rates = monthly_rates(method, h, profile, currency, days)
    commitments, notes = planned_flows(transactions, profile.recurring, scope, currency, today, horizon)
    irregular = (median(h.inflow[-12:]) / DAYS_PER_MONTH) if request.include_irregular_income and h.inflow else 0.0

    pool = h.daily_out or [0.0]
    mean = statistics.fmean(pool)
    scale = [(r / mean) if mean > 0 else 0.0 for r in rates]
    rng = random.Random(SEED)
    cumulative = []
    for _ in range(request.paths):
        running, row = 0.0, []
        for d, draw in enumerate(rng.choices(pool, k=horizon)):
            running += draw * scale[d]
            row.append(running)
        cumulative.append(row)

    planned = _planned_array(commitments, [], today, horizon, currency)
    paths, minimums = _simulate(cumulative, planned, start_balance, irregular, horizon)
    middle_path = _middle(paths, horizon)
    committed_line, running = [], start_balance
    for d in range(horizon):
        running += planned[d] + irregular
        committed_line.append(running)

    def band(d: int) -> Band:
        values = sorted(path[d] for path in paths)
        return Band(date=days[d], low=_fmt(quantile(values, 0.1)), middle=_fmt(quantile(values, 0.5)), high=_fmt(quantile(values, 0.9)), committed_only=_fmt(committed_line[d]))

    marks = sorted({d for d in range(CHECKPOINT - 1, horizon, CHECKPOINT)} | {horizon - 1})
    lowest = _min_block(minimums, middle_path, days, buffer)

    scenario = None
    if request.one_offs:
        planned_with = _planned_array(commitments, request.one_offs, today, horizon, currency)
        paths2, minimums2 = _simulate(cumulative, planned_with, start_balance, irregular, horizon)
        middle2 = _middle(paths2, horizon)
        with_block = _min_block(minimums2, middle2, days, buffer)
        p10, p50 = float(with_block.low), float(with_block.middle)
        label = ", ".join(o.label or f"{o.amount.number} {o.amount.currency}" for o in request.one_offs)
        if p10 >= buffer:
            answer, why = "yes", say("even in a bad case (1 future in 10) the balance stays above %(buffer)s; the lowest it reaches is about %(middle)s in a typical case", buffer=_fmt(buffer), middle=with_block.middle)
        elif p50 >= buffer:
            answer, why = "tight", say("a typical future stays above %(buffer)s (lowest about %(middle)s) but 1 in 10 drops to %(low)s or below", buffer=_fmt(buffer), middle=with_block.middle, low=with_block.low)
        else:
            answer, why = "no", say("a typical future drops below %(buffer)s (lowest about %(middle)s), and %(chance)s%% of futures do at some point", buffer=_fmt(buffer), middle=with_block.middle, chance=with_block.chance_below_buffer)
        scenario = Verdict(answer=answer, explanation=say("%(label)s: %(why)s", label=label, why=why), with_scenario=with_block, without_scenario=lowest)

    surplus = (float(middle_path[-1]) - start_balance) / (horizon / DAYS_PER_MONTH)
    checks = []
    if horizon >= 30:
        for status in goals or []:
            if status.needed_monthly is not None and status.target.currency == currency and not status.reached:
                checks.append(GoalCheck(
                    goal=status.title, needed_monthly=status.needed_monthly, expected_surplus=_fmt(surplus),
                    verdict=say("affordable") if surplus >= float(status.needed_monthly) else say("not at this pace"),
                ))

    monthly = _fmt(sum(rates) / horizon * DAYS_PER_MONTH)
    assumptions = [
        say("planned items (recurring payments and income that have not been recorded yet) happen on their due dates and for their stated amounts"),
        say("ordinary spending averages %(monthly)s %(currency)s a month by the %(method)s method, and each day's amount is drawn from the past days of the chosen accounts", monthly=monthly, currency=currency, method=method),
        say("days are treated as independent, so a run of expensive days is rarer in the simulation than in life"),
        say("only the chosen cash accounts are counted: cards are counted when they are paid from them, and investments are left out"),
        say("%(paths)s simulated futures with a fixed seed, so the same question gets the same answer", paths=request.paths),
    ]
    if not request.include_irregular_income:
        assumptions.append(say("unplanned income is not expected, which is the cautious choice"))
    if low:
        notes.append(say("this rests on little history, so treat the range as a rough guide; it narrows as more months are recorded"))
    if commitments == [] and profile.recurring == {}:
        notes.append(say("no recurring items are set up, so salary, rent and bills are not placed on dates: add them to improve this"))
    scores = [MethodScore(method=m, months_tested=n, mean_abs_error=_fmt(e)) for m, n, e in backtest(h.out)] if len(h.out) >= 3 else []
    return Forecast(
        ledger=ledger, start=today, end=days[-1], currency=currency, accounts=scope_names, starting_balance=_fmt(start_balance), method=method, method_reason=reason,
        months_of_history=len(h.out), confidence="low" if low else "ordinary", monthly_spending=monthly, scores=scores, commitments=commitments,
        bands=[band(d) for d in marks], lowest=lowest, ending=band(horizon - 1), scenario=scenario, goals=checks, assumptions=assumptions, notes=notes,
    )
