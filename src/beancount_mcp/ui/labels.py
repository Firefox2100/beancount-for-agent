"""Words the services return as plain values (a state, a status, an interval) and the interface shows as they are.

Listing them here makes them part of the catalogue; the `label` template filter translates a value that is listed
and leaves any other as it is.
"""

from beancount_mcp.ui.i18n import gettext_


def _N(message: str) -> str:
    """Marks a string for extraction without translating it where it stands."""
    return message


WORDS = (
    # proposal and statement lines
    _N("pending"), _N("approved"), _N("rejected"), _N("withdrawn"), _N("imported"), _N("new"), _N("possible duplicate"),
    # budgets and goals
    _N("over"), _N("ahead"), _N("ok"), _N("reached"), _N("on track"), _N("behind"), _N("open"),
    # recurring and checks
    _N("overdue"), _N("due"), _N("upcoming"), _N("recorded"), _N("warning"), _N("info"), _N("error"),
    # intervals
    _N("day"), _N("week"), _N("month"), _N("year"), _N("weekday"),
    # analytics measures and groupings
    _N("spending"), _N("income"), _N("net"), _N("account"), _N("payee"), _N("tag"), _N("none"),
    # where a proposal came from
    _N("recipe"), _N("import"), _N("recurring"), _N("reconciliation"), _N("setup"), _N("receipt"),
    # reference rates, forecast and debt
    # tax income kinds
    _N("tax advantaged savings"), _N("tax paid"), _N("employment"), _N("employment net"), _N("self employment"), _N("interest"), _N("dividends"), _N("property"), _N("pension"), _N("other"), _N("exempt"),
    # account types, how a gain was matched, where a debt's figures came from
    _N("checking"), _N("savings"), _N("cash"), _N("ewallet"), _N("credit card"), _N("loan"), _N("receivable"), _N("payable"), _N("brokerage"),
    _N("same day"), _N("30 day"), _N("section 104"), _N("request"), _N("profile"), _N("assumed"),
    _N("fresh"), _N("stale"), _N("off"), _N("low"), _N("medium"), _N("high"), _N("yes"), _N("tight"), _N("no"),
)


def label(value) -> str:
    """The translation of a listed word. The words use spaces where a service value uses underscores."""
    text = str(value)
    return gettext_(text.replace("_", " ")) if text.replace("_", " ") in WORDS else text


def cadence(every, interval) -> str:
    """"every month", "every 2 weeks": the unit and the count of a recurring item, as a sentence part."""
    n = int(interval)
    one = {"day": _N("every day"), "week": _N("every week"), "month": _N("every month"), "year": _N("every year")}
    many = {"day": _N("every %(n)s days"), "week": _N("every %(n)s weeks"), "month": _N("every %(n)s months"), "year": _N("every %(n)s years")}
    if every not in one:
        return f"{every} × {n}"
    return gettext_(one[every]) if n == 1 else gettext_(many[every]) % {"n": n}
