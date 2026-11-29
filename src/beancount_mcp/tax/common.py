"""What every regime needs: finding which marks apply to an account and adding up a year's entries by kind."""

import datetime as dt
from collections import defaultdict
from decimal import Decimal

from beancount.core import data

from beancount_mcp.models.tax import TaxMark

INCOME_KINDS = ("employment", "employment_net", "self_employment", "interest", "dividends", "property", "pension", "other")

# Only ever a suggestion for an unmarked account: nothing is counted until a person marks it.
_GUESSES = (
    ("employment", ("salary", "wage", "payroll", "bonus", "employer")),
    ("self_employment", ("freelance", "consult", "selfemploy", "self-employ", "invoice")),
    ("interest", ("interest",)),
    ("dividends", ("dividend",)),
    ("property", ("rent", "property", "lettings")),
    ("pension", ("pension", "annuity")),
)


def mark_for(account: str, marks: dict[str, TaxMark]) -> TaxMark | None:
    """The mark of the account itself, or of the nearest group above it."""
    parts = account.split(":")
    for size in range(len(parts), 0, -1):
        found = marks.get(":".join(parts[:size]))
        if found is not None:
            return found
    return None


def guess(account: str) -> str | None:
    name = account.lower()
    for kind, words in _GUESSES:
        if any(word in name for word in words):
            return kind
    return None


def in_year(day: dt.date, start: dt.date, end: dt.date) -> bool:
    return start <= day <= end


class Collected:
    """A year's income by kind, tax paid, and income that has no mark, per currency."""

    def __init__(self) -> None:
        self.income: dict[str, dict[str, dict[str, Decimal]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(Decimal)))  # kind -> account -> currency
        self.paid: dict[str, Decimal] = defaultdict(Decimal)
        self.unmarked: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        self.contributions: dict[str, Decimal] = defaultdict(Decimal)


def collect(entries: list, marks: dict[str, TaxMark], start: dt.date, end: dt.date) -> Collected:
    found = Collected()
    wrappers = {a for a in {p.account for e in entries if isinstance(e, data.Transaction) for p in e.postings} if (m := mark_for(a, marks)) and m.kind == "tax_advantaged_savings"}
    for entry in entries:
        if not isinstance(entry, data.Transaction) or not in_year(entry.date, start, end):
            continue
        inflow: dict[str, Decimal] = defaultdict(Decimal)
        outflow: dict[str, Decimal] = defaultdict(Decimal)
        for posting in entry.postings:
            if posting.units is None or posting.units.number is None:
                continue
            account, currency, number = posting.account, posting.units.currency, posting.units.number
            root = account.split(":", 1)[0]
            mark = mark_for(account, marks)
            if root == "Income":
                amount = -number
                if mark is None:
                    found.unmarked[account][currency] += amount
                elif mark.kind in INCOME_KINDS:
                    found.income[mark.kind][account][currency] += amount
            elif root == "Expenses" and mark is not None and mark.kind == "tax_paid":
                found.paid[currency] += number
            elif root in ("Assets", "Liabilities"):
                if account in wrappers:
                    if number > 0:
                        inflow[currency] += number
                else:
                    if number < 0:
                        outflow[currency] += -number
        for currency, amount in inflow.items():
            # Only money that came from outside a wrapper is a contribution: interest and moves between wrappers are not.
            found.contributions[currency] += min(amount, outflow.get(currency, Decimal(0)))
    return found
