"""Positions, returns and UK-style capital gains from the trades in the ledger. Pure functions over entries."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from beancount.core import data, prices

from beancount_mcp.messages import say
from beancount_mcp.models.holdings import Disposal, Holding, Holdings

ZERO = Decimal(0)
CENT = Decimal("0.01")


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def _traded(entries: list):
    """Every posting that buys or sells units at a cost, with its date."""
    for entry in entries:
        if not isinstance(entry, data.Transaction):
            continue
        for posting in entry.postings:
            if posting.units is None or posting.units.number is None or posting.cost is None or posting.cost.number is None:
                continue
            if posting.account.split(":", 1)[0] != "Assets":
                continue
            yield entry.date, posting


def xirr(flows: list[tuple[dt.date, Decimal]]) -> Decimal | None:
    """The annual rate that makes the dated flows net to zero, by bisection. None when it has no sign change to solve."""
    if len(flows) < 2 or not any(n > 0 for _, n in flows) or not any(n < 0 for _, n in flows):
        return None
    first = min(d for d, _ in flows)

    def value(rate: float) -> float:
        return sum(float(n) / (1 + rate) ** ((d - first).days / 365) for d, n in flows)

    low, high = -0.9999, 1000.0
    if value(low) * value(high) > 0:
        return None
    for _ in range(200):
        mid = (low + high) / 2
        if value(low) * value(mid) <= 0:
            high = mid
        else:
            low = mid
    return Decimal(str((low + high) / 2))


def holdings(entries: list, ledger: str, as_of: dt.date) -> Holdings:
    units: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    cost: dict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    flows: dict[str, list[tuple[dt.date, Decimal]]] = defaultdict(list)
    for day, posting in _traded(entries):
        if day > as_of:
            continue
        key = (posting.account, posting.units.currency, posting.cost.currency)
        units[key] += posting.units.number
        cost[key] += posting.units.number * posting.cost.number
        # A purchase is money out at its cost; a sale is money in at the price it fetched (the cost when no price was recorded).
        per_unit = posting.price.number if posting.price is not None and posting.price.number is not None else posting.cost.number
        flows[posting.cost.currency].append((day, -posting.units.number * (posting.cost.number if posting.units.number > 0 else per_unit)))
    price_map = prices.build_price_map([e for e in entries if isinstance(e, data.Price) and e.date <= as_of])
    rows, totals, notes = [], defaultdict(lambda: {"cost": ZERO, "value": ZERO}), []
    for (account, commodity, currency), held in sorted(units.items()):
        if held == 0:
            continue
        total_cost = cost[(account, commodity, currency)]
        found = prices.get_latest_price(price_map, (commodity, currency))
        price_date, price = found if found and found[1] is not None else (None, None)
        row = Holding(account=account, commodity=commodity, units=format(held.normalize(), "f"), cost=str(_round(total_cost)), average_cost=str(_round(total_cost / held)), cost_currency=currency)
        if price is not None:
            value = held * price
            row.price, row.price_date, row.value, row.gain = format(price.normalize(), "f"), price_date, str(_round(value)), str(_round(value - total_cost))
            totals[currency]["cost"] += total_cost
            totals[currency]["value"] += value
            flows[currency].append((as_of, value))
        else:
            notes.append(say("no price is recorded for %(commodity)s in %(currency)s, so %(account)s has no value or return", commodity=commodity, currency=currency, account=account))
        rows.append(row)
    annual = {}
    for currency, found_flows in flows.items():
        if currency not in totals:
            continue
        rate = xirr(found_flows)
        if rate is not None:
            annual[currency] = str((rate * 100).quantize(Decimal("0.1"), ROUND_HALF_UP))
        else:
            notes.append(say("no annual return can be worked out for %(currency)s: it needs a purchase and a later value", currency=currency))
    if annual:
        notes.append(say("the annual return counts purchases, sales and today's value only: dividends and fees are not included"))
    return Holdings(
        ledger=ledger, as_of=as_of, holdings=rows,
        totals={c: {"cost": str(_round(t["cost"])), "value": str(_round(t["value"])), "gain": str(_round(t["value"] - t["cost"]))} for c, t in totals.items()},
        annual_return=annual, notes=notes,
    )


@dataclass
class _Lot:
    day: dt.date
    units: Decimal
    cost: Decimal  # per unit


@dataclass
class _Sale:
    day: dt.date
    units: Decimal
    proceeds: Decimal  # per unit
    matched: list


def uk_disposals(entries: list, currency: str, excluded: set[str]) -> tuple[list[Disposal], list[str]]:
    """Disposals in `currency` matched to their cost by the UK rules: same day, then the next 30 days, then the section 104 pool."""
    buys: dict[str, list[_Lot]] = defaultdict(list)
    sales: dict[str, list[_Sale]] = defaultdict(list)
    notes: list[str] = []
    for day, posting in _traded(entries):
        if posting.account in excluded or posting.cost.currency != currency:
            continue
        commodity, number = posting.units.currency, posting.units.number
        if number > 0:
            buys[commodity].append(_Lot(day, number, posting.cost.number))
        elif posting.price is not None and posting.price.number is not None and posting.price.currency == currency:
            sales[commodity].append(_Sale(day, -number, posting.price.number, []))
        else:
            notes.append(say("a sale of %(commodity)s on %(day)s has no price recorded, so it is not counted", commodity=commodity, day=day))
    out: list[Disposal] = []
    for commodity, sold in sales.items():
        lots = sorted(buys[commodity], key=lambda lot: lot.day)
        remaining = {id(lot): lot.units for lot in lots}
        sold.sort(key=lambda s: s.day)
        for sale in sold:
            left = sale.units
            for rule, window in (("same day", lambda lot, s=sale: lot.day == s.day), ("30 day", lambda lot, s=sale: s.day < lot.day <= s.day + dt.timedelta(days=30))):
                for lot in lots:
                    take = min(left, remaining[id(lot)]) if window(lot) else ZERO
                    if take > 0:
                        remaining[id(lot)] -= take
                        left -= take
                        sale.matched.append((rule, take, lot.cost))
            sale.units_left = left  # type: ignore[attr-defined]
        pool_units, pool_cost, position = ZERO, ZERO, 0
        for sale in sold:
            while position < len(lots) and lots[position].day <= sale.day:
                lot = lots[position]
                pool_units += remaining[id(lot)]
                pool_cost += remaining[id(lot)] * lot.cost
                position += 1
            left = sale.units_left  # type: ignore[attr-defined]
            if left > 0:
                if pool_units < left:
                    notes.append(say("%(commodity)s: sold %(units)s units on %(day)s that the ledger has no purchase for; the shortfall is left out", commodity=commodity, units=left, day=sale.day))
                    left = pool_units
                if left > 0:
                    average = pool_cost / pool_units
                    sale.matched.append(("section 104", left, average))
                    pool_units -= left
                    pool_cost -= left * average
            for rule, take, unit_cost in sale.matched:
                proceeds, basis = take * sale.proceeds, take * unit_cost
                out.append(Disposal(date=sale.day, commodity=commodity, units=format(take.normalize(), "f"), proceeds=str(_round(proceeds)), cost=str(_round(basis)), gain=str(_round(proceeds - basis)), rule=rule))
    # A sale booked against several lots arrives as several postings: one line per day, commodity and rule is what a person reads
    merged: dict[tuple, list[Decimal]] = {}
    for d in out:
        row = merged.setdefault((d.date, d.commodity, d.rule), [ZERO, ZERO, ZERO])
        row[0] += Decimal(d.units)
        row[1] += Decimal(d.proceeds)
        row[2] += Decimal(d.cost)
    found = [Disposal(date=day, commodity=c, units=format(u.normalize(), "f"), proceeds=str(_round(p)), cost=str(_round(k)), gain=str(_round(p - k)), rule=r) for (day, c, r), (u, p, k) in merged.items()]
    return sorted(found, key=lambda d: (d.date, d.commodity)), sorted(set(notes))
