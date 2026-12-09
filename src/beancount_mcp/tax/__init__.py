"""Tax rules, as selectable regimes. The output is a reference summary of the ledger, never advice or a return.

A regime says which accounts count as which kind of income, turns a tax year's entries into a summary, and carries
its own rates as data. To add one (another country, or something the UK regime does not do), write a module with a
`Regime` and register it in `REGIMES` below: no plugin loading, the code is reviewed in this repository.
"""

import datetime as dt
from typing import Protocol

from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.messages import say
from beancount_mcp.models.profile import Profile
from beancount_mcp.models.tax import TaxRegimeInfo, TaxSummary


class Regime(Protocol):
    id: str
    title: str
    currency: str
    kinds: tuple[str, ...]

    def years(self) -> list[str]: ...

    def year_of(self, day: dt.date) -> str: ...

    def summarise(self, entries: list, ledger: str, profile: Profile, year: str) -> TaxSummary: ...


def _registered() -> dict[str, Regime]:
    from beancount_mcp.tax.uk import UK

    return {regime.id: regime for regime in (UK,)}


def regimes() -> dict[str, Regime]:
    return _registered()


def regime(regime_id: str) -> Regime:
    found = _registered()
    if regime_id not in found:
        raise RecipeError(say("unknown tax regime %(regime)r; the regimes are %(regimes)s", regime=regime_id, regimes=", ".join(sorted(found))))
    return found[regime_id]


def info() -> list[TaxRegimeInfo]:
    return [TaxRegimeInfo(id=r.id, title=r.title, currency=r.currency, years=r.years(), kinds=list(r.kinds)) for r in _registered().values()]
