"""Opening the accounts a new entry needs in the same change as the entry, so a person approves both at once.

Without this an agent proposes the account, waits for the approval and only then can propose the entry, because a
proposal is validated against the ledger as it is. Grouping them keeps that rule: the batch is one change, validated and
applied atomically, and nothing depends on another pending proposal.
"""

import datetime as dt
from collections.abc import Sequence

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models import AccountInfo
from beancount_mcp.models.changes import NewAccount
from beancount_mcp.models.operations import AddDirective, AddTransaction, Batch, CloseAccount, OpenAccount, Operation, Reconcile

_ADDITIONS = (AddTransaction, AddDirective, Reconcile, OpenAccount, CloseAccount)


def as_infos(opening: Sequence[NewAccount], today: dt.date) -> list[AccountInfo]:
    """The accounts about to be opened, as recipes and the resolver see an open account."""
    return [AccountInfo(name=n.account, open_date=n.date or today, currencies=list(n.currencies), type=n.type) for n in opening]


def check(opening: Sequence[NewAccount], existing: Sequence[AccountInfo]) -> None:
    names = [n.account for n in opening]
    if len(set(names)) != len(names):
        raise RecipeError("an account is listed twice in open_accounts")
    known = {a.name for a in existing if a.close_date is None}
    already = [name for name in names if name in known]
    if already:
        raise RecipeError(f"{', '.join(already)} is already open: leave it out of open_accounts")


def _date_of(member) -> dt.date | None:
    if isinstance(member, AddTransaction):
        return member.transaction.date
    if isinstance(member, AddDirective):
        return getattr(member.directive, "date", None)
    return getattr(member, "date", None)


def open_first(operation: Operation, opening: Sequence[NewAccount]) -> Operation:
    """One batch: the accounts first, on the day of the earliest entry unless a date is given, then the entries."""
    if not opening:
        return operation
    members = list(operation.operations) if isinstance(operation, Batch) else [operation]
    if not all(isinstance(member, _ADDITIONS) for member in members):
        raise RecipeError("accounts can be opened together with new entries only, not with a change to an existing one: open them on their own")
    first = min((d for d in map(_date_of, members) if d is not None), default=dt.date.today())
    opens = []
    for new in opening:
        day = new.date or first
        if day > first:
            raise RecipeError(f"{new.account} would open on {day}, after the entry that uses it ({first}): leave its date out or make it earlier")
        opens.append(OpenAccount(account=new.account, date=day, currencies=list(new.currencies), type=new.type))
    return Batch(operations=[*opens, *members])
