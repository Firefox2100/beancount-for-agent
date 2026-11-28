import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from beancount_mcp.models.common import Amount

Method = Literal["auto", "median", "ewma", "seasonal", "budget", "run_rate"]


class OneOff(BaseModel):
    """A single payment or receipt to test: "what if I spend this on that day"."""

    date: dt.date
    amount: Amount = Field(description="Positive.")
    direction: Literal["out", "in"] = "out"
    label: str | None = None


class ForecastRequest(BaseModel):
    horizon_days: int = Field(default=90, ge=1, le=365)
    currency: str | None = Field(default=None, description="One currency per forecast. Defaults to the currency the cash accounts hold most of.")
    accounts: list[str] | None = Field(default=None, description="Cash accounts or groups to include. Defaults to every open checking, savings, cash and wallet account.")
    method: Method = Field(default="auto", description="How ordinary spending is projected. auto picks from the history and a backtest.")
    one_offs: list[OneOff] = Field(default_factory=list, description="Payments or receipts to test.")
    buffer: str = Field(default="0", description="The lowest balance you want to stay above.")
    include_irregular_income: bool = Field(default=False, description="Also expect the usual amount of unplanned income. Off by default: only planned income counts.")
    paths: int = Field(default=1000, ge=100, le=5000, description="How many simulated futures.")


class Commitment(BaseModel):
    date: dt.date
    title: str
    amount: str = Field(description="Signed: negative leaves the accounts.")
    source: str = "recurring"


class MethodScore(BaseModel):
    method: str
    months_tested: int
    mean_abs_error: str = Field(description="Average miss of the monthly spending, in the forecast's currency, testing each method on months it had not seen.")


class Band(BaseModel):
    date: dt.date
    low: str = Field(description="1 in 10 futures end below this.")
    middle: str = Field(description="Half end below this.")
    high: str = Field(description="9 in 10 end below this.")
    committed_only: str = Field(description="With planned items only and no ordinary spending.")


class MinBalance(BaseModel):
    low: str
    middle: str
    high: str
    date_of_middle_low: dt.date = Field(description="The day the middle path is at its lowest.")
    chance_below_buffer: str = Field(description="Percent of futures that dip below the buffer at some point.")


class Verdict(BaseModel):
    answer: Literal["yes", "tight", "no"]
    explanation: str
    with_scenario: MinBalance
    without_scenario: MinBalance


class GoalCheck(BaseModel):
    goal: str
    needed_monthly: str
    expected_surplus: str = Field(description="What is expected to be left each month, from the middle path.")
    verdict: Literal["affordable", "not at this pace"]


class Forecast(BaseModel):
    """Expected balances over the coming days. A projection from the ledger's own history, not a promise."""

    ledger: str
    start: dt.date
    end: dt.date
    currency: str
    accounts: list[str]
    starting_balance: str
    method: str
    method_reason: str
    months_of_history: int
    confidence: Literal["ordinary", "low"]
    monthly_spending: str = Field(description="What ordinary spending is expected to be per month: not counting planned items.")
    scores: list[MethodScore] = Field(default_factory=list)
    commitments: list[Commitment]
    bands: list[Band]
    lowest: MinBalance
    ending: Band
    scenario: Verdict | None = None
    goals: list[GoalCheck] = Field(default_factory=list)
    assumptions: list[str]
    notes: list[str] = Field(default_factory=list)


class PatternItem(BaseModel):
    group: str
    summary: str
    figures: dict[str, str] = Field(default_factory=dict)
    entries: list[str] = Field(default_factory=list, description="Ids of the transactions behind it.")


class Patterns(BaseModel):
    ledger: str
    kind: Literal["anomalies", "trends", "seasonality"]
    method: str
    months_of_history: int
    items: list[PatternItem]
    notes: list[str] = Field(default_factory=list)
