import datetime as dt
from decimal import Decimal

import pytest
from beancount import loader

from beancount_mcp.ledger import debt
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models.accounts import AccountInfo
from beancount_mcp.models.debt import DebtOverride, DebtPlanRequest

TODAY = dt.date(2026, 11, 15)
TEXT = """
2026-01-01 open Assets:Bank GBP
2026-01-01 open Liabilities:Card GBP
2026-01-01 open Liabilities:Card:Unbilled GBP
2026-01-01 open Liabilities:Loan GBP
2026-01-01 open Equity:Open
2026-01-02 * "Card"
  Liabilities:Card  -1000.00 GBP
  Equity:Open
2026-01-03 * "Unbilled"
  Liabilities:Card:Unbilled  -200.00 GBP
  Equity:Open
2026-01-04 * "Loan"
  Liabilities:Loan  -3000.00 GBP
  Equity:Open
"""
ACCOUNTS = [AccountInfo(name="Liabilities:Card", open_date=dt.date(2026, 1, 1), type="credit_card"), AccountInfo(name="Liabilities:Loan", open_date=dt.date(2026, 1, 1), type="loan")]
RATES = {"Liabilities:Card": Decimal("24"), "Liabilities:Loan": Decimal("6")}


def entries(text=TEXT):
    found, errors, _ = loader.load_string(text)
    assert not errors, errors
    return found


def plan(request, rates=RATES, text=TEXT):
    return debt.plan(entries(text), "t", ACCOUNTS, rates, request, TODAY)


def test_sub_accounts_count_with_their_card():
    assert debt.balances(entries(), ACCOUNTS) == {"Liabilities:Card": {"GBP": Decimal("1200.00")}, "Liabilities:Loan": {"GBP": Decimal("3000.00")}}


def test_a_single_debt_is_worked_month_by_month():
    book = entries("2026-01-01 open Liabilities:Card GBP\n2026-01-01 open Equity:Open\n2026-01-02 * \"x\"\n  Liabilities:Card  -1000.00 GBP\n  Equity:Open\n")
    request = DebtPlanRequest(monthly_budget=500, debts=[DebtOverride(account="Liabilities:Card", rate=12, minimum=500)])
    got = debt.plan(book, "t", ACCOUNTS[:1], {}, request, TODAY)
    # 1000 at 1% a month, 500 paid: 1010-500=510, 510+5.10-500=15.10, then 15.10+0.15 is cleared
    assert (got.debts[0].months, got.debts[0].interest, got.total_interest, got.debt_free) == (3, "15.25", "15.25", dt.date(2027, 2, 1))


def test_the_avalanche_pays_less_interest_than_the_snowball_and_both_beat_the_minimums():
    base = {"monthly_budget": 400}
    avalanche, snowball = plan(DebtPlanRequest(strategy="avalanche", **base)), plan(DebtPlanRequest(strategy="snowball", **base))
    minimum = plan(DebtPlanRequest(strategy="minimum"))
    assert Decimal(avalanche.total_interest) <= Decimal(snowball.total_interest) < Decimal(minimum.total_interest)
    assert Decimal(avalanche.interest_saved) > 0 and avalanche.debt_free < minimum.debt_free
    assert {d.rate_source for d in avalanche.debts} == {"profile"} and {d.minimum_source for d in avalanche.debts} == {"assumed"}
    assert any("1% of the balance" in a for a in avalanche.assumptions)


def test_a_budget_under_the_minimums_is_lifted_and_said_so():
    got = plan(DebtPlanRequest(monthly_budget=10))
    assert any("below the minimums" in n for n in got.notes) and Decimal(got.monthly_budget) > 10


def test_a_missing_rate_is_assumed_zero_and_named():
    got = plan(DebtPlanRequest(monthly_budget=500), rates={})
    assert got.total_interest == "0.00" and any("planned at 0%" in a for a in got.assumptions)


def test_nothing_owed_or_an_unknown_debt_is_refused():
    with pytest.raises(RecipeError, match="nothing to plan"):
        debt.plan(entries("2026-01-01 open Assets:Bank GBP\n"), "t", ACCOUNTS, {}, DebtPlanRequest(), TODAY)
    with pytest.raises(RecipeError, match="no debt with a balance"):
        plan(DebtPlanRequest(debts=[DebtOverride(account="Liabilities:Nope", rate=1)]))
