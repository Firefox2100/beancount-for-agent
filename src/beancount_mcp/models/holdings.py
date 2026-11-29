import datetime as dt

from pydantic import BaseModel, Field


class Holding(BaseModel):
    account: str
    commodity: str
    units: str
    cost: str = Field(description="What the units cost in total, in the cost currency.")
    average_cost: str
    cost_currency: str
    price: str | None = Field(default=None, description="The latest price directive, per unit.")
    price_date: dt.date | None = None
    value: str | None = Field(default=None, description="Units times the latest price. Absent when no price is on file.")
    gain: str | None = Field(default=None, description="Value less cost: unrealised, so nothing has been sold.")


class Holdings(BaseModel):
    """What is held in the investment accounts, at cost and at the latest recorded prices."""

    ledger: str
    as_of: dt.date
    holdings: list[Holding]
    totals: dict[str, dict[str, str]] = Field(default_factory=dict, description="Per cost currency: cost, value and gain, counting only holdings that have a price.")
    annual_return: dict[str, str] = Field(default_factory=dict, description="Per cost currency: the money-weighted annual return (XIRR) of the trades and today's value, in percent.")
    notes: list[str] = Field(default_factory=list)


class Disposal(BaseModel):
    date: dt.date
    commodity: str
    units: str
    proceeds: str
    cost: str
    gain: str
    rule: str = Field(description="same day, 30 day or section 104: how the cost was found.")


class GainsSummary(BaseModel):
    """Capital gains for a tax year, by the matching rules of the regime. Reference only."""

    currency: str
    disposals: list[Disposal]
    total_gains: str
    total_losses: str
    net_gain: str
    annual_exempt_amount: str | None = None
    taxable_gain: str | None = None
    estimated_tax: str | None = None
    notes: list[str] = Field(default_factory=list)
