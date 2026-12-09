"""Categorical and sampled totals over the entries: pure functions, no I/O and no conversion between currencies."""

import calendar
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from beancount.core import data

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.messages import say
from beancount_mcp.models.analytics import Breakdown, BreakdownRequest, BreakdownRow, Sample, SampleSummary

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
TIME_GROUPS = ("year", "month", "week", "weekday")


def in_sample(sample: Sample, day: dt.date, start: dt.date, end: dt.date) -> bool:
    if not start <= day <= end:
        return False
    if sample.years is not None and day.year not in sample.years:
        return False
    if sample.months is not None and day.month not in sample.months:
        return False
    if sample.weekdays is not None and WEEKDAYS[day.weekday()] not in sample.weekdays:
        return False
    if sample.days is not None:
        last = calendar.monthrange(day.year, day.month)[1]
        low, high = (n if n > 0 else last + 1 + n for n in sample.days)
        if not low <= day.day <= high:
            return False
    return True


def _span(sample: Sample, first: dt.date, today: dt.date) -> tuple[dt.date, dt.date]:
    return sample.start or first, sample.end or today


def _days(sample: Sample, start: dt.date, end: dt.date) -> int:
    return sum(1 for n in range((end - start).days + 1) if in_sample(sample, start + dt.timedelta(days=n), start, end))


def _key(group_by: str, day: dt.date, account: str, depth: int, entry: data.Transaction) -> list[str]:
    match group_by:
        case "account":
            return [":".join(account.split(":")[:depth])]
        case "payee":
            return [entry.payee or "(no payee)"]
        case "tag":
            return sorted(entry.tags) or ["(untagged)"]
        case "year":
            return [str(day.year)]
        case "month":
            return [f"{day.year}-{day.month:02d}"]
        case "week":
            return [(day - dt.timedelta(days=day.weekday())).isoformat()]
        case "weekday":
            return [WEEKDAYS[day.weekday()]]
        case _:
            return ["total"]


def _format(totals: dict[str, Decimal]) -> dict[str, str]:
    return {c: format(n, "f") for c, n in sorted(totals.items()) if n != 0}


def _magnitude(row: dict[str, dict[str, Decimal]]) -> Decimal:
    return sum((sum(by_currency.values(), Decimal(0)) for by_currency in row.values()), Decimal(0))


def breakdown(entries: list, ledger: str, request: BreakdownRequest, today: dt.date) -> Breakdown:
    if request.measure == "net" and request.group_by in ("account", "payee", "tag"):
        raise RecipeError(say("net can only be grouped by time (year, month, week, weekday) or none: income and spending belong to different accounts, so use measure spending or income to group by account, payee or tag"))
    if not request.samples:
        raise RecipeError(say("give at least one sample, or leave samples out for everything"))
    labels = [s.name() for s in request.samples]
    if len(set(labels)) != len(labels):
        raise RecipeError(say("give each sample a different label"))
    transactions = [e for e in entries if isinstance(e, data.Transaction)]
    # History starts with the first thing earned or spent: an opening balance is only where the books begin
    first = min((t.date for t in transactions if any(p.account.split(":", 1)[0] in ("Income", "Expenses") for p in t.postings)), default=today)
    spans = [_span(s, first, today) for s in request.samples]

    cells: dict[str, dict[str, dict[str, Decimal]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(Decimal)))
    totals = [defaultdict(Decimal) for _ in request.samples]
    counted: list[set[int]] = [set() for _ in request.samples]
    seen_days: list[list[dt.date]] = [[] for _ in request.samples]
    needle = request.text.lower() if request.text else None
    for entry in transactions:
        if needle and needle not in f"{entry.payee or ''} {entry.narration or ''}".lower():
            continue
        if request.tag and request.tag.lstrip("#") not in entry.tags:
            continue
        for index, sample in enumerate(request.samples):
            start, end = spans[index]
            if not in_sample(sample, entry.date, start, end):
                continue
            for posting in entry.postings:
                if posting.units is None or posting.units.number is None:
                    continue
                root = posting.account.split(":", 1)[0]
                if root not in ("Income", "Expenses"):
                    continue
                if request.account and not (posting.account == request.account or posting.account.startswith(request.account + ":")):
                    continue
                if request.measure == "spending" and root != "Expenses" or request.measure == "income" and root != "Income":
                    continue
                value = -posting.units.number if root == "Income" else posting.units.number
                if request.measure == "net" and root == "Expenses":
                    value = -value
                for key in _key(request.group_by, entry.date, posting.account, request.depth, entry):
                    cells[key][labels[index]][posting.units.currency] += value
                totals[index][posting.units.currency] += value
                counted[index].add(id(entry))
                seen_days[index].append(entry.date)

    summaries = []
    for index, sample in enumerate(request.samples):
        start, end = spans[index]
        days = _days(sample, start, end)
        per_day = {c: (n / days).quantize(Decimal("0.01")) for c, n in totals[index].items()} if days else {}
        dates = seen_days[index]
        summaries.append(SampleSummary(
            label=labels[index], first_day=min(dates, default=None), last_day=max(dates, default=None), days=days,
            transactions=len(counted[index]), totals=_format(totals[index]), per_day=_format(per_day),
        ))

    rows = [BreakdownRow(group=g, values={label: _format(by.get(label, {})) for label in labels if by.get(label)}) for g, by in cells.items()]
    other = None
    if request.group_by in TIME_GROUPS:
        order = {w: i for i, w in enumerate(WEEKDAYS)}
        rows.sort(key=lambda r: order.get(r.group, 0) if request.group_by == "weekday" else r.group)
    else:
        rows.sort(key=lambda r: (-_magnitude({k: {c: Decimal(v) for c, v in by.items()} for k, by in r.values.items()}), r.group))
        if request.top and len(rows) > request.top:
            rest = rows[request.top:]
            rows = rows[:request.top]
            merged: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
            for row in rest:
                for label, by in row.values.items():
                    for currency, number in by.items():
                        merged[label][currency] += Decimal(number)
            other = BreakdownRow(group=say("other (%(n)s more)", n=len(rest)), values={label: _format(by) for label, by in merged.items()})

    notes = []
    for summary in summaries:
        if summary.transactions == 0:
            notes.append(say("%(label)r matched no entries: the ledger may not reach those days, or the filters are too narrow", label=summary.label))
    if request.group_by == "tag":
        notes.append(say("an entry with several tags is counted under each, so the groups can add up to more than the total"))
    covered = [s for s in summaries if s.days]
    if len(covered) > 1 and len({s.days for s in covered}) > 1:
        notes.append(say("the samples cover different numbers of days: compare per_day, not the totals"))
    return Breakdown(ledger=ledger, measure=request.measure, group_by=request.group_by, samples=summaries, rows=rows, other=other, notes=notes)
