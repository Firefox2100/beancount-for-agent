"""Changing one item of the profile: a recipe, a recurring item, a budget or a goal.

The same function serves a person editing directly and an approved proposal, so what an agent proposes and what a
person saves are validated by exactly the same models.
"""

from pydantic import BaseModel, TypeAdapter, ValidationError

from beancount_mcp.models import Profile
from beancount_mcp.models.budgets import Budget, BudgetId
from beancount_mcp.models.declarative import RecipeDefinition
from beancount_mcp.models.common import AccountName
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models.goals import Goal, GoalId
from beancount_mcp.models.guidance import AccountAliases, Preference, PreferenceId, alias_key
from beancount_mcp.models.tax import TaxMark
from beancount_mcp.models.profile import RecipeId
from beancount_mcp.models.recurring import Recurring, RecurringId

ITEMS: dict[str, tuple[type[BaseModel], object, str]] = {
    "recipe": (RecipeDefinition, RecipeId, "recipes"),
    "recurring": (Recurring, RecurringId, "recurring"),
    "budget": (Budget, BudgetId, "budgets"),
    "goal": (Goal, GoalId, "goals"),
    "tax_mark": (TaxMark, AccountName, "tax_marks"),
    "preference": (Preference, PreferenceId, "preferences"),
    "aliases": (AccountAliases, AccountName, "aliases"),
}

#: Items whose id is an account name rather than a slug.
ACCOUNT_KEYED = ("tax_mark", "aliases")


def _reason(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" if e["loc"] else e["msg"] for e in error.errors())


def parse(item: str, item_id: str, value: dict | None) -> BaseModel | None:
    """The item as its model, or `None` to remove it. Raises `ValueError` with every problem, worded for whoever wrote it."""
    model, id_type, _ = ITEMS[item]
    try:
        TypeAdapter(id_type).validate_python(item_id)
    except ValidationError:
        raise ValueError(f"{item_id!r} is not a valid {item} id" + (": an account name such as Income:Salary" if item in ACCOUNT_KEYED else ": lowercase letters, digits and underscores, starting with a letter")) from None
    if value is None:
        return None
    try:
        return model.model_validate(value)
    except ValidationError as error:
        raise ValueError(f"the {item} is not valid: {_reason(error)}") from None


def _check_aliases(profile: Profile, account: str, aliases: AccountAliases) -> None:
    """A name may stand for one account only, and may not be another account's own name."""
    for other, existing in profile.aliases.items():
        if other == account:
            continue
        taken = {alias_key(name) for name in existing.names}
        for name in aliases.names:
            if alias_key(name) in taken:
                raise RecipeError(f"{name!r} already means {other}: remove it there first, or choose another name")
    for name in aliases.names:
        if ":" in name and alias_key(name) != alias_key(account):
            raise RecipeError(f"{name!r} looks like an account name: an alias is a short name such as BoC or 白金卡")


def apply(profile: Profile, item: str, item_id: str, parsed: BaseModel | None) -> Profile:
    collection = ITEMS[item][2]
    if item == "aliases" and parsed is not None:
        _check_aliases(profile, item_id, parsed)  # type: ignore[arg-type]
    items = {key: value for key, value in getattr(profile, collection).items() if key != item_id}
    if parsed is not None:
        items[item_id] = parsed
    return profile.model_copy(update={collection: items})


def current(profile: Profile, item: str, item_id: str) -> BaseModel | None:
    return getattr(profile, ITEMS[item][2]).get(item_id)
