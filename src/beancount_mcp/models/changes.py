import datetime as dt
from enum import StrEnum
from typing import Literal

from typing import Any

from pydantic import Field, BaseModel, model_validator

from beancount_mcp.models.common import AccountName, Amount, Text
from beancount_mcp.models.operations import Operation


class ChangeStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class Caller(BaseModel):
    """Who is making a request.

    The actor is declared by the client, so the server decides what that declaration may do: an "agent" may propose,
    amend and withdraw its own proposals but never approve one, and a request may call itself "user" only when it
    carries the approval token (see `BEANCOUNT_MCP_APPROVAL_TOKEN`) if one is configured. Nothing defaults to "user":
    a caller that says nothing is treated as a program.
    """

    actor: Literal["user", "agent"]
    client_id: str | None = None
    session_id: str | None = None


class ActionRequest(BaseModel):
    account: AccountName
    recipe: str
    params: dict[str, Any] = {}


class Provenance(BaseModel):
    """Where a proposal came from, so it can be explained: which statement line, which recurring item, which recipe."""

    kind: Literal["recipe", "import", "recurring", "reconciliation", "setup", "receipt", "manual"]
    ref: str | None = Field(default=None, description="The recipe id, statement id, recurring item id and so on.")
    detail: str | None = Field(default=None, description="For example the statement lines it covers.")
    receipts: list[str] = Field(default_factory=list, description="Stored receipts attached to it.")


class SplitLine(BaseModel):
    """One part of a split expense: what was spent on this account."""

    account: AccountName
    amount: Amount


class PendingChange(BaseModel):
    id: str
    ledger_id: str
    operation: Operation
    base_version: str
    status: ChangeStatus
    caller: Caller
    note: Text | None = None
    created_at: dt.datetime
    resolved_at: dt.datetime | None = None
    resolution_note: Text | None = None
    result_version: str | None = None
    target_fingerprint: str | None = None
    source: ActionRequest | None = None
    provenance: Provenance | None = None
    phase: Literal["proposed", "applying"] = Field(
        default="proposed",
        description="`applying` while a person's approval is being written to the ledger: a change left in that phase by a crash is settled on the next read instead of being applied twice.",
    )
    before_version: str | None = Field(
        default=None,
        description="The ledger version the approval started from, so an interrupted approval can tell whether the ledger was written.",
    )
    profile_version: str | None = Field(
        default=None,
        description="The profile's version an approval started from: a profile item changes no ledger file, so it needs its own witness.",
    )


class NewAccount(BaseModel):
    """An account the proposed entry needs, opened in the same proposal so the user approves both at once."""

    account: AccountName
    type: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,31}$", description="Such as checking, credit_card or savings. Leave out for expense and income accounts.")
    currencies: list[str] = Field(default_factory=list, description="Leave empty to allow any currency.")
    date: dt.date | None = Field(default=None, description="When it opens. Leave out for the day of the entry.")


class SubmitChangeRequest(BaseModel):
    """Either a concrete operation or a recipe action to compile into one."""

    operation: Operation | None = None
    action: ActionRequest | None = None
    note: Text | None = None
    provenance: Provenance | None = Field(default=None, description="Where this came from, when the caller knows it.")
    receipts: list[str] = Field(default_factory=list, description="Stored receipts to attach to the transaction this records, by path.")
    splits: list[SplitLine] = Field(default_factory=list, description="Spread the expense over these accounts instead of the one the action names.")
    open_accounts: list[NewAccount] = Field(default_factory=list, max_length=10, description="Accounts the entry needs that are not open yet: opened first, in the same change.")

    @model_validator(mode="after")
    def _exactly_one(self):
        if (self.operation is None) == (self.action is None):
            raise ValueError("provide exactly one of operation or action")
        return self


class AmendChangeRequest(BaseModel):
    operation: Operation


class ResolveChangeRequest(BaseModel):
    note: Text | None = None
