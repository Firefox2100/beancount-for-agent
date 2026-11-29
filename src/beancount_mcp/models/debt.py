import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from beancount_mcp.models.common import FiniteDecimal

Strategy = Literal["avalanche", "snowball", "minimum"]


class DebtOverride(BaseModel):
    """What the ledger does not know about one debt. Anything left out comes from the profile or a stated assumption."""

    account: str = Field(description="A loan or credit card account.")
    rate: FiniteDecimal | None = Field(default=None, description="Annual interest rate in percent.")
    minimum: FiniteDecimal | None = Field(default=None, description="The smallest payment the lender asks for each month.")


class DebtPlanRequest(BaseModel):
    monthly_budget: FiniteDecimal | None = Field(default=None, description="The most to put towards all debts each month. Leave out to pay only the minimums.")
    strategy: Strategy = Field(default="avalanche", description="avalanche: extra goes to the highest rate (least interest). snowball: extra goes to the smallest balance (fewest debts soonest). minimum: only the minimums.")
    currency: str | None = Field(default=None, description="One currency per plan. Defaults to the currency most debt is in.")
    debts: list[DebtOverride] = Field(default_factory=list)
    start: dt.date | None = Field(default=None, description="First payment month. Defaults to the month after today.")


class DebtLine(BaseModel):
    account: str
    balance: str
    rate: str = Field(description="Annual percent.")
    rate_source: Literal["request", "profile", "assumed"]
    minimum: str
    minimum_source: Literal["request", "assumed"]
    paid_off: dt.date | None = Field(default=None, description="Absent when it is not cleared within the plan.")
    months: int | None = None
    interest: str = Field(description="Interest paid until it is cleared.")


class DebtStep(BaseModel):
    month: dt.date
    paid: str
    remaining: str


class DebtPlan(BaseModel):
    """A month-by-month payoff plan. A reference calculation from balances and rates, not an offer or a promise."""

    ledger: str
    currency: str
    strategy: Strategy
    monthly_budget: str
    total_owed: str
    debts: list[DebtLine]
    debt_free: dt.date | None = Field(default=None, description="When the last debt is cleared. Absent when the plan never clears them.")
    total_interest: str
    baseline_interest: str | None = Field(default=None, description="Interest if only the minimums were paid, for comparison.")
    interest_saved: str | None = None
    schedule: list[DebtStep] = Field(default_factory=list, description="Yearly checkpoints of what is left.")
    assumptions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
