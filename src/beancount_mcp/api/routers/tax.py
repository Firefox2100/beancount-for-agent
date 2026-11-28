"""Tax: a reference summary of a tax year and how accounts are marked for it. Only a user changes the marks and the regime."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel

from beancount_mcp.api.deps import CallerDep, ProfileServiceDep, ViewServiceDep
from beancount_mcp.models import ProfileView
from beancount_mcp.models.common import AccountName
from beancount_mcp.models.tax import TaxMark, TaxSettings, TaxSummary

router = APIRouter(prefix="/ledgers/{ledger_id}", tags=["tax"])


class RegimeChoice(BaseModel):
    regime: str


@router.get("/tax/summary")
async def tax_summary(
    ledger_id: str, service: ViewServiceDep, year: Annotated[str | None, Query(description="The tax year, such as 2026-27. Defaults to the current one.")] = None,
    today: dt.date | None = None,
) -> TaxSummary:
    """Income by kind, tax already paid, an estimate of the tax and allowance use for one tax year. Reference only."""
    return await service.tax_summary(ledger_id, year, today)


@router.get("/tax/settings")
async def tax_settings(ledger_id: str, service: ViewServiceDep) -> TaxSettings:
    """The regime in use, the regimes there are, and how accounts are marked."""
    return await service.tax_settings(ledger_id)


@router.put("/tax/regime")
async def set_regime(ledger_id: str, choice: RegimeChoice, profiles: ProfileServiceDep, caller: CallerDep) -> ProfileView:
    return await profiles.set_tax_regime(ledger_id, choice.regime, caller)


@router.put("/tax/marks/{account}")
async def set_mark(ledger_id: str, account: AccountName, mark: TaxMark, profiles: ProfileServiceDep, caller: CallerDep) -> ProfileView:
    return await profiles.set_tax_mark(ledger_id, account, mark, caller)


@router.delete("/tax/marks/{account}", status_code=status.HTTP_204_NO_CONTENT)
async def clear_mark(ledger_id: str, account: AccountName, profiles: ProfileServiceDep, caller: CallerDep) -> Response:
    await profiles.set_tax_mark(ledger_id, account, None, caller)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
