import asyncio
from collections.abc import Callable

from beancount_mcp.ledger.engine import Ledger
from beancount_mcp.ledger import profile_items
from beancount_mcp.ledger.errors import ApprovalRequired, RecipeError
from beancount_mcp.ledger.profile import ProfileStore
from beancount_mcp.ledger.store import LedgerStore
from beancount_mcp.models import Caller, Profile, ProfileView
from beancount_mcp import tax
from beancount_mcp.models.budgets import Budget
from beancount_mcp.models.tax import TaxMark
from beancount_mcp.models.goals import Goal
from beancount_mcp.models.recurring import Recurring
from beancount_mcp.models.declarative import RecipeDefinition
from beancount_mcp.recipes import declarative
from beancount_mcp.recipes.registry import RecipeRegistry

# "The version the profile was loaded at"; distinct from None, which a caller uses to mean "do not check".
_LOADED = object()


def _replaced[T](items: dict[str, T], key: str, value: T | None) -> dict[str, T]:
    """`items` without `key`, plus `value` when one was given: one item set or removed, the rest untouched."""
    rest = {name: item for name, item in items.items() if name != key}
    if value is not None:
        rest[key] = value
    return rest


class ProfileService:
    def __init__(self, store: LedgerStore, registry: RecipeRegistry):
        self._store = store
        self._registry = registry

    async def get(self, ledger_id: str) -> ProfileView:
        return await asyncio.to_thread(self._view, ledger_id)

    async def put(
        self, ledger_id: str, profile: Profile, caller: Caller, expected_version: str | None
    ) -> ProfileView:
        if caller.actor == "agent":
            raise ApprovalRequired("the profile can only be changed by the user")
        return await asyncio.to_thread(self._put, ledger_id, profile, expected_version)

    async def set_recurring(self, ledger_id: str, rid: str, item: Recurring | None, caller: Caller) -> ProfileView:
        """Add, replace or (with `None`) remove one recurring item. For users only, like the rest of the profile."""
        if caller.actor == "agent":
            raise ApprovalRequired("recurring items are set by the user")
        return await asyncio.to_thread(
            self._change,
            ledger_id,
            lambda profile: profile.model_copy(
                update={"recurring": _replaced(profile.recurring, rid, item)}
            ),
        )

    async def set_budget(self, ledger_id: str, bid: str, budget: Budget | None, caller: Caller) -> ProfileView:
        """Add, replace or (with `None`) remove one budget. For users only, like the rest of the profile."""
        if caller.actor == "agent":
            raise ApprovalRequired("budgets are set by the user")
        return await asyncio.to_thread(
            self._change,
            ledger_id,
            lambda profile: profile.model_copy(update={"budgets": _replaced(profile.budgets, bid, budget)}),
        )

    async def set_item(self, ledger_id: str, item: str, item_id: str, value: dict | None, caller: Caller) -> ProfileView:
        """Add, replace or (with `None`) remove one profile item, validated exactly as an approved proposal would be. Users only."""
        if caller.actor == "agent":
            raise ApprovalRequired(f"{item} items are set by the user; an agent proposes them")
        try:
            parsed = profile_items.parse(item, item_id, value)
        except ValueError as error:
            raise RecipeError(str(error)) from None
        return await asyncio.to_thread(
            self._change,
            ledger_id,
            lambda profile: profile_items.apply(profile, item, item_id, parsed),
        )

    async def set_tax_mark(self, ledger_id: str, account: str, mark: TaxMark | None, caller: Caller) -> ProfileView:
        """Mark an account for the tax summary, or (with `None`) clear it. An agent proposes this through the setup flow instead."""
        if caller.actor == "agent":
            raise ApprovalRequired("tax marks are set by the user")
        return await asyncio.to_thread(
            self._change,
            ledger_id,
            lambda profile: profile.model_copy(update={"tax_marks": _replaced(profile.tax_marks, account, mark)}),
        )

    async def set_tax_regime(self, ledger_id: str, regime: str, caller: Caller) -> ProfileView:
        """Choose which tax rules the summary follows. For users only."""
        if caller.actor == "agent":
            raise ApprovalRequired("the tax regime is chosen by the user")
        tax.regime(regime)
        return await asyncio.to_thread(self._change, ledger_id, lambda profile: profile.model_copy(update={"tax_regime": regime}))

    async def set_recipe(self, ledger_id: str, rid: str, definition: RecipeDefinition | None, caller: Caller) -> ProfileView:
        """Add, replace or (with `None`) remove one recipe defined as data. For users only: it changes what agents can do."""
        if caller.actor == "agent":
            raise ApprovalRequired("recipes are defined by the user")
        if definition is not None:
            found = declarative.problems(definition, {r.id for r in self._registry.all()}, rid)
            if found:
                raise RecipeError(f"recipe {rid} cannot be saved: " + "; ".join(found))
        return await asyncio.to_thread(self._change, ledger_id, lambda profile: profile_items.apply(profile, "recipe", rid, definition))

    async def set_goal(self, ledger_id: str, gid: str, goal: Goal | None, caller: Caller) -> ProfileView:
        """Add, replace or (with `None`) remove one goal. For users only, like the rest of the profile."""
        if caller.actor == "agent":
            raise ApprovalRequired("goals are set by the user")
        return await asyncio.to_thread(
            self._change,
            ledger_id,
            lambda profile: profile.model_copy(update={"goals": _replaced(profile.goals, gid, goal)}),
        )

    def _put(self, ledger_id: str, profile: Profile, expected_version: str | None) -> ProfileView:
        return self._change(ledger_id, lambda _: profile, expected_version)

    def _change(
        self, ledger_id: str, change: Callable[[Profile], Profile], expected_version: str | None | object = _LOADED
    ) -> ProfileView:
        """Load, change and save the profile while holding the ledger's lock.

        A profile write races the same way a ledger write does: the change service saves profiles under this lock when
        it approves a proposal, so a plain save from a form would overwrite that approval.
        """
        ledger = self._store.open(ledger_id)
        with ledger.lock:
            store = ProfileStore(ledger.root)
            profile, version = store.load()
            store.save(change(profile), version if expected_version is _LOADED else expected_version)
        return self._view(ledger_id)

    def _view(self, ledger_id: str) -> ProfileView:
        ledger = self._store.open(ledger_id)
        profile, version = ProfileStore(ledger.root).load()
        return ProfileView(profile=profile, version=version, warnings=self._warnings(ledger, profile))

    def _warnings(self, ledger: Ledger, profile: Profile) -> list[str]:
        open_accounts = {info.name for info in ledger.accounts() if info.close_date is None}
        known_recipes = {recipe.id for recipe in self._registry.all()}
        warnings = []
        for name, account in profile.accounts.items():
            if name not in open_accounts:
                warnings.append(f"{name}: account is not open")
            for referenced in (
                account.autopay_from,
                account.unbilled_account,
                account.interest_account,
                account.cash_account,
                account.gains_account,
            ):
                if referenced and referenced not in open_accounts:
                    warnings.append(f"{name}: {referenced} is not open")
            if account.pool and account.pool not in profile.pools:
                warnings.append(f"{name}: pool {account.pool} is not defined")
            for recipe in account.recipes or []:
                if recipe not in known_recipes:
                    warnings.append(f"{name}: unknown recipe {recipe}")
        for rid, item in profile.recurring.items():
            for referenced in (item.from_account, item.to_account):
                if referenced not in open_accounts:
                    warnings.append(f"recurring {rid}: {referenced} is not open")
        for bid, budget in profile.budgets.items():
            if not any(name == budget.account or name.startswith(budget.account + ":") for name in open_accounts):
                warnings.append(f"budget {bid}: no open account under {budget.account}")
        for rid, definition in profile.recipes.items():
            for message in declarative.problems(definition, {r.id for r in self._registry.all()}, rid):
                warnings.append(f"recipe {rid}: {message}")
            for posting in definition.postings:
                if posting.account.startswith(("Assets", "Liabilities", "Equity", "Income", "Expenses")) and posting.account not in open_accounts:
                    warnings.append(f"recipe {rid}: {posting.account} is not open")
        for gid, goal in profile.goals.items():
            for name in goal.accounts:
                if not any(open_name == name or open_name.startswith(name + ":") for open_name in open_accounts):
                    warnings.append(f"goal {gid}: no open account under {name}")
        return warnings
