"""Checking an account against a statement: what the statement confirms, and what it does not."""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class MatchedEntry(BaseModel):
    line: int = Field(description="The statement line.")
    transaction: str = Field(description="The ledger transaction it confirms.")
    date: dt.date
    description: str = ""
    amount: str
    how: Literal["reference", "amount_and_date"] = Field(description="By the bank's own id, or only by amount and nearby date: look at those.")
    cleared: bool = Field(description="The entry already carries a `cleared` note.")


class MissingLine(BaseModel):
    line: int
    date: dt.date
    amount: str
    description: str = ""


class LedgerOnly(BaseModel):
    transaction: str
    date: dt.date
    payee: str | None = None
    narration: str = ""
    amount: str


class Reconciliation(BaseModel):
    """One statement against the ledger, for one account and period."""

    import_id: str
    account: str
    currency: str
    start: dt.date
    end: dt.date
    statement_opening: str | None = None
    statement_closing: str | None = None
    ledger_opening: str = Field(description="What the ledger holds before the period starts.")
    ledger_closing: str = Field(description="What the ledger holds at the end of the period.")
    matched: list[MatchedEntry]
    missing_from_ledger: list[MissingLine] = Field(description="On the statement, not in the ledger: record them (propose_import).")
    not_on_statement: list[LedgerOnly] = Field(description="In the ledger within the period, not on the statement and not cleared before: still pending, wrong, or entered twice.")
    already_cleared: int = Field(description="Entries in the period that an earlier statement cleared.")
    opening_difference: str | None = Field(default=None, description="Statement opening less what the ledger held before. Not zero when earlier entries are not on any statement yet.")
    unexplained: str | None = Field(default=None, description="What the statement closes at, less the ledger's closing balance corrected for the lines above. Zero means every difference is accounted for.")
    can_assert_balance: bool = Field(description="Everything matches and the balances agree, so the closing balance can be asserted.")
    notes: list[str] = Field(default_factory=list)
    to_clear: int = Field(description="Matched entries that completing this would mark cleared.")
