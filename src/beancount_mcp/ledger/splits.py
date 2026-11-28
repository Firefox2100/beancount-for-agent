"""Spreading one expense over several accounts.

A recipe records an expense against one account, with all the work of a card, a currency or a billing cycle done. A
split replaces that one expense line with several, so none of that is repeated: the other side of the entry, and its
amount, are exactly what the recipe made.
"""

from decimal import Decimal

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models import AddTransaction, Batch, Operation, Posting
from beancount_mcp.models.changes import SplitLine
from beancount_mcp.models.common import Amount


def total_of(splits: list[SplitLine]) -> Amount:
    """What the parts add up to, which must be in one currency."""
    currencies = {line.amount.currency for line in splits}
    if len(currencies) != 1:
        raise RecipeError(f"a split is in one currency, but the parts are in {', '.join(sorted(currencies))}")
    return Amount(number=sum((line.amount.number for line in splits), Decimal(0)), currency=currencies.pop())


def apply(operation: Operation, splits: list[SplitLine], primary: str) -> Operation:
    """Replace the single expense posting on `primary` with one posting per part."""
    members = list(operation.operations) if isinstance(operation, Batch) else [operation]
    total = total_of(splits)
    for index, member in enumerate(members):
        if not isinstance(member, AddTransaction):
            continue
        postings = member.transaction.postings
        target = next(
            (i for i, p in enumerate(postings) if p.account == primary and p.units is not None
             and p.units.currency == total.currency and p.units.number == total.number),
            None,
        )
        if target is None:
            continue
        parts = [Posting(account=line.account, units=Amount(number=line.amount.number, currency=line.amount.currency)) for line in splits]
        changed = member.transaction.model_copy(update={"postings": [*postings[:target], *parts, *postings[target + 1:]]})
        members[index] = AddTransaction(transaction=changed)
        return Batch(operations=members) if isinstance(operation, Batch) else members[index]
    raise RecipeError(f"could not spread the expense: no {total.number} {total.currency} posting on {primary} to split")
