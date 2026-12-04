"""Standing rules and account aliases: the user writes them here, agents read them and may propose more."""

from fastapi import APIRouter, Response, status

from beancount_mcp.api.deps import CallerDep, ProfileServiceDep
from beancount_mcp.models.common import AccountName
from beancount_mcp.models.guidance import AccountAliases, Preference
from beancount_mcp.models.profile import ProfileView

router = APIRouter(prefix="/ledgers/{ledger_id}", tags=["guidance"])


@router.put("/preferences/{preference_id}")
async def set_preference(ledger_id: str, preference_id: str, preference: Preference, profiles: ProfileServiceDep, caller: CallerDep) -> ProfileView:
    """Add or change a standing rule for agents, such as "Pay with the Barclays card unless I say otherwise"."""
    return await profiles.set_item(ledger_id, "preference", preference_id, preference.model_dump(), caller)


@router.delete("/preferences/{preference_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_preference(ledger_id: str, preference_id: str, profiles: ProfileServiceDep, caller: CallerDep) -> Response:
    await profiles.set_item(ledger_id, "preference", preference_id, None, caller)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/aliases/{account}")
async def set_aliases(ledger_id: str, account: AccountName, aliases: AccountAliases, profiles: ProfileServiceDep, caller: CallerDep) -> ProfileView:
    """Other names for an account (BoC, 中国银行, 白金卡). A name may stand for one account only."""
    return await profiles.set_item(ledger_id, "aliases", account, aliases.model_dump(), caller)


@router.delete("/aliases/{account}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_aliases(ledger_id: str, account: AccountName, profiles: ProfileServiceDep, caller: CallerDep) -> Response:
    await profiles.set_item(ledger_id, "aliases", account, None, caller)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
