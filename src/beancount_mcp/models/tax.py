import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from beancount_mcp.messages import say
from beancount_mcp.models.common import AccountName
from beancount_mcp.models.holdings import GainsSummary

TaxKind = Literal[
    "employment", "employment_net", "self_employment", "interest", "dividends", "property", "pension", "other", "exempt",
    "tax_paid", "tax_advantaged_savings",
]

KIND_HELP: dict[str, str] = {
    "employment": say("Income account: pay from a job."),
    "employment_net": say("Income account: pay already received after tax and National Insurance were taken (a net salary). It is listed, but not taxed again."),
    "self_employment": say("Income account: profit from working for yourself."),
    "interest": say("Income account: interest on savings."),
    "dividends": say("Income account: dividends."),
    "property": say("Income account: rent from property."),
    "pension": say("Income account: pension income."),
    "other": say("Income account: taxable income of another kind."),
    "exempt": say("Income account: not taxable (interest inside an ISA, gifts, a refund)."),
    "tax_paid": say("Expenses account: tax already paid or withheld, such as PAYE."),
    "tax_advantaged_savings": say("Assets account: a tax-free wrapper (an ISA in the UK). Money paid in counts towards its annual limit."),
}


class TaxMark(BaseModel):
    """How the tax rules treat one account, and the accounts under it that have no mark of their own."""

    kind: TaxKind
    note: str | None = Field(default=None, max_length=200)


class TaxAccount(BaseModel):
    account: str
    amount: str


class TaxIncomeLine(BaseModel):
    kind: str
    label: str
    amount: str = Field(description="In the regime's currency.")
    accounts: list[TaxAccount]


class UnmarkedIncome(BaseModel):
    account: str
    amounts: dict[str, str]
    suggestion: TaxKind | None = Field(default=None, description="Guessed from the account's name. Only a suggestion: nothing uses it until it is marked.")


class TaxLine(BaseModel):
    label: str
    taxable: str
    rate: str = Field(description="Percent.")
    tax: str


class TaxEstimate(BaseModel):
    lines: list[TaxLine]
    total_tax: str
    tax_paid: str
    balance: str = Field(description="Tax estimated less tax already paid. Positive is still to pay, negative is a possible refund.")
    personal_allowance: str
    assumptions: list[str]


class AllowanceUse(BaseModel):
    name: str
    used: str
    limit: str | None = Field(default=None, description="Absent when this tax year's limit is not on file.")
    remaining: str | None = None
    note: str | None = None


class TaxSummary(BaseModel):
    """A reference summary of one tax year. It is not tax advice and not a return."""

    ledger: str
    regime: str
    regime_title: str
    year: str = Field(description="The tax year, such as 2026-27.")
    start: dt.date
    end: dt.date
    currency: str
    income: list[TaxIncomeLine]
    unmarked: list[UnmarkedIncome] = Field(default_factory=list, description="Income accounts nothing says how to treat. They are NOT counted: mark them.")
    other_currencies: dict[str, str] = Field(default_factory=dict, description="Taxable income in other currencies. Not converted and not counted.")
    tax_paid: str
    estimate: TaxEstimate | None = Field(default=None, description="Absent when this regime has no rates on file for the year.")
    allowances: list[AllowanceUse] = Field(default_factory=list)
    gains: GainsSummary | None = Field(default=None, description="Capital gains on shares and funds sold in the year. Absent when nothing was sold.")
    notes: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    unverified: list[str] = Field(default_factory=list, description="Figures for this year that were not confirmed on an official page.")
    disclaimer: str = say("A reference estimate from the ledger, not tax advice or a tax return. Check the figures with the tax authority or an adviser.")


class TaxRegimeInfo(BaseModel):
    id: str
    title: str
    currency: str
    years: list[str]
    kinds: list[str]


class TaxSettings(BaseModel):
    regime: str
    regimes: list[TaxRegimeInfo]
    marks: dict[str, TaxMark]
