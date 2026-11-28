import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Measure = Literal["spending", "income", "net"]
GroupBy = Literal["account", "payee", "tag", "year", "month", "week", "weekday", "none"]


class Sample(BaseModel):
    """Which days to look at. Everything given must hold, so the sample is the days that satisfy all of it.

    Examples: `{"months": [11]}` is November of every year; `{"days": [1, 7]}` is the first week of every month and
    `{"days": [-7, -1]}` the last seven days of every month; `{"weekdays": ["sat", "sun"]}` is weekends.
    """

    label: str | None = Field(default=None, description="A name for the column. One is made from the rest when left out.")
    start: dt.date | None = Field(default=None, description="First day. Leave out for the start of the ledger.")
    end: dt.date | None = Field(default=None, description="Last day. Leave out for today.")
    years: list[int] | None = Field(default=None, description="Only these years.")
    months: list[int] | None = Field(default=None, description="Only these months of the year, 1 to 12, in every year.")
    days: list[int] | None = Field(default=None, description="A range of days of the month, [from, to]. Negative counts from the end: [-7, -1] is the last seven days.")
    weekdays: list[Weekday] | None = None

    @model_validator(mode="after")
    def _check(self) -> "Sample":
        if self.months is not None and not all(1 <= m <= 12 for m in self.months):
            raise ValueError("months are numbers from 1 to 12")
        if self.days is not None:
            if len(self.days) != 2 or 0 in self.days or (self.days[0] > 0) != (self.days[1] > 0):
                raise ValueError("days is a range [from, to] with both positive (from the start of the month) or both negative (from the end), such as [1, 7] or [-7, -1]")
            if self.days[0] > self.days[1]:
                raise ValueError("days must run from the smaller to the larger, such as [1, 7] or [-7, -1]")
        if self.start and self.end and self.start > self.end:
            raise ValueError("the sample starts after it ends")
        return self

    def name(self) -> str:
        if self.label:
            return self.label
        parts = []
        if self.start or self.end:
            parts.append(f"{self.start or 'start'} to {self.end or 'today'}")
        if self.years:
            parts.append("year " + ",".join(str(y) for y in self.years))
        if self.months:
            parts.append("month " + ",".join(str(m) for m in self.months))
        if self.days:
            parts.append(f"days {self.days[0]} to {self.days[1]}")
        if self.weekdays:
            parts.append(",".join(self.weekdays))
        return "; ".join(parts) or "all"


class BreakdownRequest(BaseModel):
    measure: Measure = "spending"
    samples: list[Sample] = Field(default_factory=lambda: [Sample()])
    group_by: GroupBy = "account"
    depth: int = Field(default=2, ge=1, le=8, description="With group_by account: how many name segments to keep, such as Expenses:Food.")
    account: str | None = Field(default=None, description="Only this account or group, such as Expenses:Food.")
    text: str | None = Field(default=None, description="Only entries whose payee or narration contains this.")
    tag: str | None = None
    top: int | None = Field(default=15, ge=1, le=200, description="Keep this many groups and add up the rest as `other`. Not applied to time groups.")


class SampleSummary(BaseModel):
    label: str
    first_day: dt.date | None
    last_day: dt.date | None
    days: int = Field(description="Calendar days that fall in the sample, so periods of different length can be compared fairly.")
    transactions: int
    totals: dict[str, str] = Field(description="Per currency, in the measure asked for.")
    per_day: dict[str, str] = Field(description="The total divided by `days`, per currency.")


class BreakdownRow(BaseModel):
    group: str
    values: dict[str, dict[str, str]] = Field(description="Per sample label, then per currency.")


class Breakdown(BaseModel):
    """Totals over chosen days, grouped, in the currencies they were booked in. Nothing is converted."""

    ledger: str
    measure: Measure
    group_by: GroupBy
    samples: list[SampleSummary]
    rows: list[BreakdownRow]
    other: BreakdownRow | None = None
    notes: list[str] = Field(default_factory=list, description="What to keep in mind when reading this, such as a sample with no data.")
