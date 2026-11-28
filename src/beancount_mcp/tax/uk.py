"""UK income tax for England, Wales and Northern Ireland, from rates held in `uk_rates.toml`.

This is an estimate for reference. It leaves out National Insurance, the Scottish rates, gift aid, pension reliefs,
the marriage allowance, benefits in kind and capital gains. Savings and dividends are stacked on top of other income,
as the rules require.
"""

import datetime as dt
import tomllib
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from functools import cache
from pathlib import Path

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models.profile import Profile
from beancount_mcp.models.tax import AllowanceUse, TaxAccount, TaxEstimate, TaxIncomeLine, TaxLine, TaxSummary, UnmarkedIncome
from beancount_mcp.tax import common

ZERO = Decimal(0)
LABELS = {
    "employment": "Employment", "self_employment": "Self-employment", "interest": "Savings interest", "dividends": "Dividends",
    "property": "Property", "pension": "Pensions", "other": "Other income",
}


@dataclass(frozen=True)
class Rates:
    year: str
    personal_allowance: Decimal
    taper_threshold: Decimal
    taper_rate: Decimal
    basic_band: Decimal
    additional_threshold: Decimal
    starting_savings_band: Decimal
    psa: dict[str, Decimal]
    dividend_allowance: Decimal
    rates: dict[str, Decimal]
    savings_rates: dict[str, Decimal]
    dividend_rates: dict[str, Decimal]
    isa_limit: Decimal | None
    unverified: list[str]
    sources: list[str]


def _dec(value) -> Decimal:
    return Decimal(str(value))


@cache
def _table() -> dict[str, Rates]:
    raw = tomllib.loads((Path(__file__).parent / "uk_rates.toml").read_text(encoding="utf-8"))["years"]
    tables: dict[str, Rates] = {}
    for year, row in raw.items():
        tables[year] = Rates(
            year=year, personal_allowance=_dec(row["personal_allowance"]), taper_threshold=_dec(row["taper_threshold"]), taper_rate=_dec(row["taper_rate"]),
            basic_band=_dec(row["basic_band"]), additional_threshold=_dec(row["additional_threshold"]), starting_savings_band=_dec(row["starting_savings_band"]),
            psa={k: _dec(v) for k, v in row["psa"].items()}, dividend_allowance=_dec(row["dividend_allowance"]),
            rates={k: _dec(v) for k, v in row["rates"].items()}, savings_rates={k: _dec(v) for k, v in row["savings_rates"].items()},
            dividend_rates={k: _dec(v) for k, v in row["dividend_rates"].items()},
            isa_limit=_dec(row["isa_limit"]) if "isa_limit" in row else None, unverified=list(row.get("unverified", [])), sources=list(row.get("sources", [])),
        )
    return tables


def tax_year(day: dt.date) -> str:
    """The tax year a day falls in: it runs from 6 April to 5 April."""
    start = day.year if (day.month, day.day) >= (4, 6) else day.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def bounds(year: str) -> tuple[dt.date, dt.date]:
    first = int(year[:4])
    return dt.date(first, 4, 6), dt.date(first + 1, 4, 5)


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def _percent(rate: Decimal) -> str:
    """A rate as a percentage a person reads, never in exponent form (`20`, `10.75`)."""
    return format(rate * 100, "f").rstrip("0").rstrip(".") or "0"


def _stack(start: Decimal, amount: Decimal, rates: Rates) -> list[tuple[str, Decimal]]:
    """Split a slice of income that sits on top of `start` of taxable income between the bands."""
    edges = [("basic", rates.basic_band), ("higher", rates.additional_threshold), ("additional", None)]
    parts, position, left = [], start, amount
    for name, top in edges:
        if left <= 0:
            break
        room = left if top is None else max(ZERO, top - position)
        take = min(left, room)
        if take > 0:
            parts.append((name, take))
            position += take
            left -= take
    return parts


def _taxed(parts: list[tuple[str, Decimal]], free: Decimal, table: dict[str, Decimal]) -> list[tuple[str, Decimal, Decimal]]:
    """Take `free` off the lowest parts (they are taxed at nil but still fill the band) and tax the rest."""
    out = []
    for name, amount in parts:
        spare = min(amount, free)
        free -= spare
        out.append((name, amount - spare, table[name]))
    return out


def _rate_tier(rates: Rates, taxable: Decimal) -> str:
    """The band the last pound of taxable income falls in; the savings allowance and the rates are keyed on it."""
    if taxable <= rates.basic_band:
        return "basic"
    return "higher" if taxable <= rates.additional_threshold else "additional"


def estimate(rates: Rates, nonsavings: Decimal, savings: Decimal, dividends: Decimal, paid: Decimal) -> TaxEstimate:
    income = nonsavings + savings + dividends
    allowance = max(ZERO, rates.personal_allowance - max(ZERO, income - rates.taper_threshold) * rates.taper_rate)
    left = allowance
    taxable_ns = max(ZERO, nonsavings - left)
    left = max(ZERO, left - nonsavings)
    taxable_sv = max(ZERO, savings - left)
    left = max(ZERO, left - savings)
    taxable_dv = max(ZERO, dividends - left)

    starting = min(taxable_sv, max(ZERO, rates.starting_savings_band - taxable_ns))
    non_dividend = taxable_ns + taxable_sv
    tier = _rate_tier(rates, non_dividend + taxable_dv)
    psa = min(taxable_sv - starting, rates.psa[tier])

    lines: list[TaxLine] = []

    def add(label: str, rows: list[tuple[str, Decimal, Decimal]]) -> None:
        for name, amount, rate in rows:
            if amount > 0:
                lines.append(TaxLine(label=f"{label} at the {name} rate", taxable=str(_round(amount)), rate=_percent(rate), tax=str(_round(amount * rate))))

    add("Income", [(n, a, rates.rates[n]) for n, a in _stack(ZERO, taxable_ns, rates)])
    add("Savings", _taxed(_stack(taxable_ns, taxable_sv, rates), starting + psa, rates.savings_rates))
    add("Dividends", _taxed(_stack(non_dividend, taxable_dv, rates), rates.dividend_allowance, rates.dividend_rates))
    total = sum((Decimal(line.tax) for line in lines), ZERO)
    assumptions = [
        "England, Wales and Northern Ireland rates: Scotland is not included",
        "National Insurance, gift aid, pension relief, the marriage allowance and benefits in kind are not included",
        "income is taken as the ledger records it: record pay before tax, with the tax withheld as an account marked tax paid, or the estimate is too low",
    ]
    if allowance < rates.personal_allowance:
        assumptions.append("the personal allowance is reduced because income is over the taper threshold")
    return TaxEstimate(lines=lines, total_tax=str(_round(total)), tax_paid=str(_round(paid)), balance=str(_round(total - paid)), personal_allowance=str(_round(allowance)), assumptions=assumptions)


class UkRegime:
    id = "uk"
    title = "UK personal income tax (England, Wales and Northern Ireland)"
    currency = "GBP"
    kinds = (*common.INCOME_KINDS, "exempt", "tax_paid", "tax_advantaged_savings")

    def years(self) -> list[str]:
        return sorted(_table(), reverse=True)

    def year_of(self, day: dt.date) -> str:
        return tax_year(day)

    def summarise(self, entries: list, ledger: str, profile: Profile, year: str) -> TaxSummary:
        start, end = bounds(year)
        rates = _table().get(year)
        found = common.collect(entries, profile.tax_marks, start, end)
        lines, totals = [], {}
        for kind in common.INCOME_KINDS:
            accounts = found.income.get(kind, {})
            gbp = {a: by.get(self.currency, ZERO) for a, by in accounts.items() if by.get(self.currency, ZERO) != 0}
            if gbp:
                totals[kind] = sum(gbp.values(), ZERO)
                lines.append(TaxIncomeLine(kind=kind, label=LABELS[kind], amount=str(_round(totals[kind])), accounts=[TaxAccount(account=a, amount=str(_round(n))) for a, n in sorted(gbp.items())]))
        foreign: dict[str, Decimal] = {}
        for accounts in found.income.values():
            for by in accounts.values():
                for currency, number in by.items():
                    if currency != self.currency:
                        foreign[currency] = foreign.get(currency, ZERO) + number
        unmarked = [UnmarkedIncome(account=a, amounts={c: str(n) for c, n in by.items() if n != 0}, suggestion=common.guess(a)) for a, by in sorted(found.unmarked.items()) if any(by.values())]  # type: ignore[arg-type]
        paid = found.paid.get(self.currency, ZERO)
        notes = []
        if unmarked:
            notes.append(f"{len(unmarked)} income account(s) have no tax mark and are not counted: mark them (taxable kind or exempt) so the summary is complete")
        if foreign or any(c != self.currency for by in found.paid.items() for c in [by[0]]):
            notes.append("income in currencies other than GBP is listed but not converted or counted")
        if not profile.tax_marks:
            notes.append("no accounts are marked yet, so nothing is counted")
        summary = TaxSummary(
            ledger=ledger, regime=self.id, regime_title=self.title, year=year, start=start, end=end, currency=self.currency, income=lines, unmarked=unmarked,
            other_currencies={c: str(n) for c, n in foreign.items()}, tax_paid=str(_round(paid)), notes=notes,
        )
        wrapper = found.contributions.get(self.currency, ZERO)
        if rates is None:
            summary.notes.append(f"there are no rates on file for the {year} tax year, so there is no estimate")
            summary.allowances = [AllowanceUse(name="ISA subscriptions", used=str(_round(wrapper)))] if wrapper else []
            return summary
        nonsavings = sum((totals.get(k, ZERO) for k in common.INCOME_KINDS if k not in ("interest", "dividends")), ZERO)
        savings, dividends = totals.get("interest", ZERO), totals.get("dividends", ZERO)
        result = estimate(rates, nonsavings, savings, dividends, paid)
        summary.estimate = result
        summary.sources, summary.unverified = rates.sources, rates.unverified
        allowances = []
        if rates.isa_limit is not None or wrapper:
            allowances.append(AllowanceUse(
                name="ISA subscriptions", used=str(_round(wrapper)), limit=None if rates.isa_limit is None else str(rates.isa_limit),
                remaining=None if rates.isa_limit is None else str(_round(rates.isa_limit - wrapper)),
                note=None if rates.isa_limit is not None else "the limit for this year is not on file",
            ))
        allowances.append(AllowanceUse(name="Dividend allowance", used=str(_round(min(dividends, rates.dividend_allowance))), limit=str(rates.dividend_allowance), remaining=str(_round(max(ZERO, rates.dividend_allowance - dividends)))))
        taxable_total = max(ZERO, nonsavings + savings + dividends - Decimal(result.personal_allowance))
        tier = _rate_tier(rates, taxable_total)
        psa = rates.psa[tier]
        allowances.append(AllowanceUse(name="Personal savings allowance", used=str(_round(min(savings, psa))), limit=str(psa), remaining=str(_round(max(ZERO, psa - savings))), note=f"{tier} rate taxpayer"))
        summary.allowances = allowances
        return summary


UK = UkRegime()
