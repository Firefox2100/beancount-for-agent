"""What is unusual, changing or seasonal in spending. Each finding names its method and the entries behind it."""

import datetime as dt
import statistics
from collections import defaultdict
from decimal import Decimal

from beancount_mcp.ledger.stats import median, robust_z, seasonal_indices, theil_sen
from beancount_mcp.messages import say
from beancount_mcp.models.forecast import PatternItem, Patterns
from beancount_mcp.models.transactions import Transaction

MIN_ENTRIES = 8
Z_LIMIT = 3.5
MIN_MONTHS = 6
SLOPE_LIMIT = 3.0
SHIFT_LIMIT = 25.0


def _group(account: str, depth: int) -> str:
    return ":".join(account.split(":")[:depth])


def _spending(transactions: list[Transaction], today: dt.date, prefix: str | None, depth: int, currency: str | None) -> dict[str, dict[str, list[tuple[Transaction, Decimal]]]]:
    """Per group and currency: each transaction with what it spent there."""
    found: dict[str, dict[str, list[tuple[Transaction, Decimal]]]] = defaultdict(lambda: defaultdict(list))
    for t in transactions:
        if t.date > today:
            continue
        per_group: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for p in t.postings:
            if p.units and p.account.startswith("Expenses") and (prefix is None or p.account == prefix or p.account.startswith(prefix + ":")):
                if currency is None or p.units.currency == currency:
                    per_group[(_group(p.account, depth), p.units.currency)] += p.units.number
        for (group, cur), amount in per_group.items():
            found[group][cur].append((t, amount))
    return found


def anomalies(transactions: list[Transaction], ledger: str, today: dt.date, prefix: str | None, depth: int) -> Patterns:
    items = []
    for group, by_currency in _spending(transactions, today, prefix, depth, None).items():
        for currency, rows in by_currency.items():
            amounts = [float(a) for _, a in rows if a > 0]
            if len(amounts) < MIN_ENTRIES:
                continue
            centre = float(median(amounts))
            for t, amount in rows:
                value = float(amount)
                z = robust_z(value, amounts)
                flagged = (z is not None and z > Z_LIMIT) or (z is None and value > 2 * centre > 0)
                if flagged and value > centre:
                    items.append((value / centre if centre else 0.0, PatternItem(
                        group=group, summary=say("%(date)s %(what)s: %(value)s %(currency)s against a usual %(usual)s", date=t.date, what=t.payee or t.narration or "", value=f"{value:.2f}", currency=currency, usual=f"{centre:.2f}").replace("  ", " "),
                        figures={"amount": f"{value:.2f}", "usual": f"{centre:.2f}", "currency": currency, "robust_z": "n/a" if z is None else f"{z:.1f}"}, entries=[t.id],
                    )))
    items.sort(key=lambda row: -row[0])
    notes = [say("only groups with at least %(n)s entries are checked, and only unusually large ones are listed", n=MIN_ENTRIES)]
    return Patterns(ledger=ledger, kind="anomalies", method=say("robust z-score from the median and MAD, flagged above %(limit)s", limit=Z_LIMIT), months_of_history=_months(transactions, today), items=[i for _, i in items[:25]], notes=notes)


def _monthly(rows: list[tuple[Transaction, Decimal]], first: int, last: int) -> list[float]:
    totals: dict[int, float] = defaultdict(float)
    for t, amount in rows:
        totals[t.date.year * 12 + t.date.month - 1] += float(amount)
    return [totals.get(i, 0.0) for i in range(first, last + 1)]


def _months(transactions: list[Transaction], today: dt.date) -> int:
    days = [t.date for t in transactions if t.date <= today and any(p.account.startswith(("Income", "Expenses")) for p in t.postings)]
    if not days:
        return 0
    return max(0, (today.year * 12 + today.month - 1) - (min(days).year * 12 + min(days).month - 1))


def trends(transactions: list[Transaction], ledger: str, today: dt.date, prefix: str | None, depth: int) -> Patterns:
    current = today.year * 12 + today.month - 1
    items = []
    n_months = _months(transactions, today)
    for group, by_currency in _spending(transactions, today, prefix, depth, None).items():
        for currency, rows in by_currency.items():
            first = min(t.date for t, _ in rows)
            start = max(first.year * 12 + first.month, current - 12)
            series = _monthly(rows, start, current - 1)
            if len(series) < MIN_MONTHS:
                continue
            level = float(median(series))
            if level <= 0:
                continue
            slope = theil_sen(series)
            relative = 100 * slope / level
            recent, before = statistics.fmean(series[-3:]), statistics.fmean(series[:-3])
            shift = 100 * (recent - before) / before if before > 0 else 0.0
            if abs(relative) >= SLOPE_LIMIT or abs(shift) >= SHIFT_LIMIT:
                direction = say("rising") if relative > 0 else say("falling")
                items.append((abs(shift) + abs(relative), PatternItem(
                    group=group,
                    summary=say("%(direction)s about %(relative)s%% a month; the last 3 months average %(recent)s %(currency)s against %(before)s before (%(shift)s%%)", direction=direction, relative=f"{abs(relative):.1f}", recent=f"{recent:.2f}", currency=currency, before=f"{before:.2f}", shift=f"{shift:+.0f}"),
                    figures={"currency": currency, "typical_month": f"{level:.2f}", "trend_per_month": f"{slope:+.2f}", "trend_percent": f"{relative:+.1f}", "last_3_months": f"{recent:.2f}", "before": f"{before:.2f}", "shift_percent": f"{shift:+.0f}"},
                )))
    items.sort(key=lambda row: -row[0])
    notes = [say("needs at least %(months)s whole months in a group; shown when the trend is at least %(slope)s%% a month or the last 3 months moved %(shift)s%% or more", months=MIN_MONTHS, slope=f"{SLOPE_LIMIT:.0f}", shift=f"{SHIFT_LIMIT:.0f}")]
    if n_months < MIN_MONTHS:
        notes.append(say("the ledger has %(n)s whole month(s) of history, so nothing can be said about trends yet", n=n_months))
    return Patterns(ledger=ledger, kind="trends", method=say("Theil-Sen slope of monthly totals, and a comparison of the last 3 months with the earlier ones"), months_of_history=n_months, items=[i for _, i in items[:25]], notes=notes)


def seasonality(transactions: list[Transaction], ledger: str, today: dt.date, prefix: str | None, depth: int) -> Patterns:
    n_months = _months(transactions, today)
    current = today.year * 12 + today.month - 1
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    items = []
    if n_months >= 24:
        for group, by_currency in _spending(transactions, today, prefix, depth, None).items():
            for currency, rows in by_currency.items():
                first = min(t.date for t, _ in rows)
                start = max(first.year * 12 + first.month - 1, current - 36)
                series = _monthly(rows, start, current - 1)
                indices = seasonal_indices(series)
                if indices is None or median(series) <= 0:
                    continue
                spread = max(indices) - min(indices)
                if spread >= 0.3:
                    ordered = sorted(range(12), key=lambda m: -indices[m])
                    peak, low = ordered[0], ordered[-1]
                    calendar_peak, calendar_low = names[(start + peak) % 12 % 12], names[(start + low) % 12 % 12]
                    items.append((spread, PatternItem(
                        group=group, summary=say("highest in %(peak)s (%(peak_index)s times a typical month), lowest in %(low)s (%(low_index)s)", peak=say(calendar_peak), peak_index=f"{indices[peak]:.2f}", low=say(calendar_low), low_index=f"{indices[low]:.2f}"),
                        figures={"currency": currency, **{names[(start + m) % 12]: f"{indices[m]:.2f}" for m in range(12)}},
                    )))
    items.sort(key=lambda row: -row[0])
    notes = [] if n_months >= 24 else [say("seasonality needs 24 whole months of history and the ledger has %(n)s, so nothing can be said yet", n=n_months)]
    return Patterns(ledger=ledger, kind="seasonality", method=say("ratio to a centred 12-month average, per calendar month; listed when the busiest and quietest months differ by 0.3 or more"), months_of_history=n_months, items=[i for _, i in items[:25]], notes=notes)
