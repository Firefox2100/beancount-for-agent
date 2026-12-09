"""Debt payoff plans: balances of loans and cards, and a month-by-month simulation. Pure functions, no I/O."""

import datetime as dt
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from beancount.core import data

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.messages import say
from beancount_mcp.models.accounts import AccountInfo
from beancount_mcp.models.debt import DebtLine, DebtPlan, DebtPlanRequest, DebtStep

DEBT_TYPES = ("loan", "credit_card")
MAX_MONTHS = 600
CENT = Decimal("0.01")
MINIMUM_SHARE = Decimal("0.01")  # of the balance, on top of the month's interest, when the lender's minimum is not known


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def _add_month(day: dt.date) -> dt.date:
    return dt.date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def balances(entries: list, accounts: list[AccountInfo]) -> dict[str, dict[str, Decimal]]:
    """What is owed on each loan or card, per currency. Sub-accounts such as an unbilled one count with their card."""
    owners = sorted((a.name for a in accounts if a.type in DEBT_TYPES and a.close_date is None), key=len, reverse=True)
    owed: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for entry in entries:
        if not isinstance(entry, data.Transaction):
            continue
        for posting in entry.postings:
            if posting.units is None or posting.units.number is None:
                continue
            owner = next((o for o in owners if posting.account == o or posting.account.startswith(o + ":")), None)
            if owner is not None:
                owed[owner][posting.units.currency] -= posting.units.number
    return {a: {c: n for c, n in by.items() if n > 0} for a, by in owed.items() if any(n > 0 for n in by.values())}


def _simulate(debts: list[dict], budget: Decimal, order, start: dt.date) -> tuple[dict[str, dict], list[tuple[dt.date, Decimal, Decimal]]]:
    state = {d["account"]: {"balance": d["balance"], "interest": Decimal(0), "months": None, "paid_off": None} for d in debts}
    track = []
    month = start
    for number in range(1, MAX_MONTHS + 1):
        live = [d for d in debts if state[d["account"]]["balance"] > 0]
        if not live:
            break
        paid_total = Decimal(0)
        for d in live:
            s = state[d["account"]]
            interest = _cents(s["balance"] * d["rate"] / 1200)
            s["balance"] += interest
            s["interest"] += interest
        spare = max(Decimal(0), budget - sum((min(d["minimum"], state[d["account"]]["balance"]) for d in live), Decimal(0)))
        for d in live:
            s = state[d["account"]]
            pay = min(d["minimum"], s["balance"])
            s["balance"] -= pay
            paid_total += pay
        for d in sorted(live, key=order):
            s = state[d["account"]]
            pay = min(spare, s["balance"])
            s["balance"] -= pay
            spare -= pay
            paid_total += pay
        for d in live:
            s = state[d["account"]]
            if s["balance"] <= 0 and s["paid_off"] is None:
                s["paid_off"], s["months"] = month, number
        track.append((month, paid_total, sum((s["balance"] for s in state.values()), Decimal(0))))
        month = _add_month(month)
    return state, track


def plan(entries: list, ledger: str, accounts: list[AccountInfo], rates: dict[str, Decimal], request: DebtPlanRequest, today: dt.date) -> DebtPlan:
    owed = balances(entries, accounts)
    if not owed:
        raise RecipeError(say("no loan or credit card account has a balance owed, so there is nothing to plan"))
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for by in owed.values():
        for currency, number in by.items():
            totals[currency] += number
    currency = request.currency or max(totals, key=lambda c: totals[c])
    notes = []
    if len(totals) > 1:
        notes.append(say("debts in other currencies are left out of this plan: %(debts)s", debts=", ".join(f"{c} {n:.2f}" for c, n in sorted(totals.items()) if c != currency)))
    overrides = {o.account: o for o in request.debts}
    unknown = [a for a in overrides if a not in owed]
    if unknown:
        raise RecipeError(say("no debt with a balance on %(unknown)s; the debts are %(debts)s", unknown=", ".join(unknown), debts=", ".join(sorted(owed))))
    assumptions, debts = [], []
    for account, by in sorted(owed.items()):
        if currency not in by:
            continue
        override = overrides.get(account)
        if override and override.rate is not None:
            rate, rate_source = Decimal(override.rate), "request"
        elif account in rates:
            rate, rate_source = rates[account], "profile"
        else:
            rate, rate_source = Decimal(0), "assumed"
            assumptions.append(say("%(account)s: no interest rate is known, so it is planned at 0%%. Give its rate for a real figure", account=account))
        balance = by[currency]
        if override and override.minimum is not None:
            minimum, minimum_source = Decimal(override.minimum), "request"
        else:
            minimum, minimum_source = _cents(balance * rate / 1200 + balance * MINIMUM_SHARE), "assumed"
        debts.append({"account": account, "balance": balance, "rate": rate, "rate_source": rate_source, "minimum": minimum, "minimum_source": minimum_source})
    if any(d["minimum_source"] == "assumed" for d in debts):
        assumptions.append(say("where a lender's minimum is not given it is taken as the month's interest plus 1%% of the balance"))
    minimums = sum((d["minimum"] for d in debts), Decimal(0))
    budget = Decimal(request.monthly_budget) if request.monthly_budget is not None else minimums
    if request.strategy == "minimum":
        budget = minimums
    elif budget < minimums:
        notes.append(say("the monthly budget %(budget)s is below the minimums %(minimums)s: the minimums are paid anyway", budget=f"{budget:.2f}", minimums=f"{minimums:.2f}"))
        budget = minimums
    order = {"avalanche": lambda d: (-d["rate"], d["balance"]), "snowball": lambda d: (d["balance"], -d["rate"]), "minimum": lambda d: (d["balance"],)}[request.strategy]
    start = request.start or _add_month(today.replace(day=1))
    state, track = _simulate(debts, budget, order, start)
    base_state, _ = _simulate(debts, minimums, order, start)
    cleared = all(s["paid_off"] for s in state.values())
    total_interest = sum((s["interest"] for s in state.values()), Decimal(0))
    base_interest = sum((s["interest"] for s in base_state.values()), Decimal(0))
    base_cleared = all(s["paid_off"] for s in base_state.values())
    if not cleared:
        notes.append(say("the debts are not cleared within %(years)s years at this budget: it may not cover the interest", years=MAX_MONTHS // 12))
    lines = [DebtLine(
        account=d["account"], balance=str(_cents(d["balance"])), rate=format(d["rate"].normalize(), "f"), rate_source=d["rate_source"],
        minimum=str(d["minimum"]), minimum_source=d["minimum_source"], paid_off=state[d["account"]]["paid_off"], months=state[d["account"]]["months"],
        interest=str(_cents(state[d["account"]]["interest"])),
    ) for d in debts]
    schedule = [DebtStep(month=m, paid=str(_cents(p)), remaining=str(_cents(r))) for i, (m, p, r) in enumerate(track) if i % 12 == 11 or i == len(track) - 1]
    return DebtPlan(
        ledger=ledger, currency=currency, strategy=request.strategy, monthly_budget=str(_cents(budget)), total_owed=str(_cents(sum((d["balance"] for d in debts), Decimal(0)))),
        debts=lines, debt_free=max((s["paid_off"] for s in state.values()), default=None) if cleared else None, total_interest=str(_cents(total_interest)),
        baseline_interest=str(_cents(base_interest)) if base_cleared else None, interest_saved=str(_cents(base_interest - total_interest)) if base_cleared and cleared else None,
        schedule=schedule, assumptions=assumptions, notes=notes,
    )
