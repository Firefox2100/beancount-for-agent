import datetime as dt
from decimal import Decimal

import pytest
from beancount import loader

from beancount_mcp.ledger import forecast as fc
from beancount_mcp.ledger import patterns, read, stats
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models import AccountInfo, Profile
from beancount_mcp.models.budgets import Budget
from beancount_mcp.models.common import Amount
from beancount_mcp.models.forecast import ForecastRequest, OneOff
from beancount_mcp.models.recurring import Recurring

TODAY = dt.date(2026, 9, 15)


def ledger_text(first_month=1, last_month=8, groceries=25, odd=None):
    lines = ["2025-01-01 open Assets:Bank GBP", "2025-01-01 open Income:Salary GBP", "2025-01-01 open Expenses:Food GBP", "2025-01-01 open Expenses:Rent GBP", ""]
    for month in range(first_month, last_month + 1):
        lines += [f'2026-{month:02d}-01 * "Landlord" "rent"', "  Expenses:Rent  800.00 GBP", "  Assets:Bank", "",
                  f'2026-{month:02d}-25 * "Employer" "pay"', "  Income:Salary  -2000.00 GBP", "  Assets:Bank", ""]
        for day in range(2, 26, 3):
            amount = groceries + (day % 5) * 2
            if odd and (month, day) == odd[0]:
                amount = odd[1]
            lines += [f'2026-{month:02d}-{day:02d} * "Tesco" "shop"', f"  Expenses:Food  {amount:.2f} GBP", "  Assets:Bank", ""]
    return "\n".join(lines)


def build(text, profile=None, request=None, today=TODAY):
    entries, errors, _ = loader.load_string(text)
    assert not errors, errors
    transactions = read.list_transactions(entries)
    accounts = [AccountInfo(name="Assets:Bank", open_date=dt.date(2025, 1, 1), type="checking")]
    profile = profile or Profile(recurring={
        "salary": Recurring(title="Salary", from_account="Income:Salary", to_account="Assets:Bank", amount=Amount(number=Decimal("2000"), currency="GBP"), start=dt.date(2026, 1, 25)),
        "rent": Recurring(title="Rent", from_account="Assets:Bank", to_account="Expenses:Rent", amount=Amount(number=Decimal("800"), currency="GBP"), start=dt.date(2026, 1, 1)),
    })
    return fc.forecast("t", entries, transactions, accounts, profile, request or ForecastRequest(), today)


def test_planned_items_are_placed_on_their_dates_and_the_range_is_ordered():
    result = build(ledger_text())
    dated = {(c.date.isoformat(), c.title): c.amount for c in result.commitments}
    assert dated[("2026-09-25", "Salary")] == "2000" and dated[("2026-10-01", "Rent")] == "-800"
    assert dated[("2026-09-16", "Rent")] == "-800", "September's rent was never recorded, so it is expected tomorrow"
    assert result.currency == "GBP" and result.accounts == ["Assets:Bank"]
    assert result.months_of_history >= 6 and result.confidence == "ordinary" and result.method in ("median", "ewma")
    assert 200 < float(result.monthly_spending) < 330, "eight groceries a month of about 25 to 33 pounds"
    for band in result.bands:
        assert float(band.low) <= float(band.middle) <= float(band.high)
    assert result.bands[-1].date == result.end == TODAY + dt.timedelta(days=90)
    # three salaries in, four rents out (September's is still owed), and about three months of ordinary spending
    expected = float(result.starting_balance) + 3 * 2000 - 4 * 800 - 3 * float(result.monthly_spending)
    assert abs(float(result.ending.middle) - expected) < 120


def test_the_same_question_gets_the_same_answer():
    first = build(ledger_text()).model_dump()
    second = build(ledger_text()).model_dump()
    assert first == second


def test_a_payment_that_does_not_fit_is_a_no_and_a_small_one_a_yes():
    big = build(ledger_text(), request=ForecastRequest(one_offs=[OneOff(date=TODAY + dt.timedelta(days=5), amount=Amount(number=Decimal("100000"), currency="GBP"), label="a car")]))
    assert big.scenario.answer == "no" and "a car" in big.scenario.explanation and float(big.scenario.with_scenario.middle) < float(big.scenario.without_scenario.middle)
    small = build(ledger_text(), request=ForecastRequest(one_offs=[OneOff(date=TODAY + dt.timedelta(days=5), amount=Amount(number=Decimal("10"), currency="GBP"))]))
    assert small.scenario.answer == "yes"
    with pytest.raises(RecipeError, match="outside the forecast"):
        build(ledger_text(), request=ForecastRequest(one_offs=[OneOff(date=TODAY - dt.timedelta(days=1), amount=Amount(number=Decimal("1"), currency="GBP"))]))
    with pytest.raises(RecipeError, match="give it in GBP"):
        build(ledger_text(), request=ForecastRequest(one_offs=[OneOff(date=TODAY + dt.timedelta(days=2), amount=Amount(number=Decimal("1"), currency="USD"))]))


def test_a_young_ledger_uses_the_run_rate_and_says_it_is_low_confidence():
    result = build(ledger_text(9, 9), today=dt.date(2026, 9, 26))
    assert result.method == "run_rate" and result.confidence == "low" and result.months_of_history == 0
    assert any("little history" in n for n in result.notes)


def test_methods_that_cannot_run_are_refused_with_what_to_do():
    with pytest.raises(RecipeError, match="24 whole months"):
        build(ledger_text(), request=ForecastRequest(method="seasonal"))
    with pytest.raises(RecipeError, match="needs budgets in GBP"):
        build(ledger_text(), request=ForecastRequest(method="budget"))
    budgets = Profile(budgets={"food": Budget(account="Expenses:Food", amount=Amount(number=Decimal("300"), currency="GBP"), every="month")})
    assert abs(float(build(ledger_text(9, 9), profile=budgets, request=ForecastRequest(method="budget"), today=dt.date(2026, 9, 8)).monthly_spending) - 300) < 0.01
    with pytest.raises(RecipeError, match="no cash accounts"):
        entries, _, _ = loader.load_string(ledger_text())
        fc.forecast("t", entries, [], [], Profile(), ForecastRequest(), TODAY)


def test_the_backtest_scores_each_method_on_months_it_had_not_seen():
    result = build(ledger_text())
    assert {s.method for s in result.scores} >= {"median", "ewma"} and all(s.months_tested >= 3 for s in result.scores)
    best = min(result.scores, key=lambda s: (float(s.mean_abs_error), s.method != "median")).method
    assert result.method == best


def test_statistics_helpers():
    assert stats.ewma([10.0, 20.0], 0.5) == 15.0
    assert stats.theil_sen([1.0, 2.0, 3.0, 4.0, 100.0]) == 1.0, "one wild month does not move the trend"
    values = [10.0, 11.0, 9.0, 10.0, 10.0, 11.0, 9.0, 10.0]
    assert stats.robust_z(40.0, values) > 3.5 and stats.robust_z(10.0, [5.0, 5.0, 5.0]) is None
    pattern = [1.0, 0.8, 0.9, 1.0, 1.0, 1.1, 1.2, 1.0, 0.9, 1.0, 1.3, 1.8]
    series = [100 * p for p in pattern * 3]
    indices = stats.seasonal_indices(series)
    assert indices is not None and abs(sum(indices) - 12) < 1e-9 and indices.index(max(indices)) == 11 and indices.index(min(indices)) == 1
    assert stats.seasonal_indices(series[:23]) is None
    assert stats.quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0 and stats.quantile([1.0, 2.0], 0.5) == 1.5


def test_patterns_find_unusual_entries_trends_and_say_when_history_is_short():
    entries, _, _ = loader.load_string(ledger_text(odd=((5, 14), 400)))
    transactions = read.list_transactions(entries)
    found = patterns.anomalies(transactions, "t", TODAY, None, 2)
    assert len(found.items) == 1 and found.items[0].group == "Expenses:Food" and found.items[0].figures["amount"] == "400.00" and found.items[0].entries
    rising = []
    for month in range(1, 9):
        rising += [f'2026-{month:02d}-10 * "Shop" "x"', f"  Expenses:Food  {100 + month * 20:.2f} GBP", "  Assets:Bank", ""]
    entries, errors, _ = loader.load_string("2025-01-01 open Assets:Bank GBP\n2025-01-01 open Expenses:Food GBP\n" + "\n".join(rising))
    assert not errors
    grown = patterns.trends(read.list_transactions(entries), "t", TODAY, None, 2)
    assert grown.items and "rising" in grown.items[0].summary
    short = patterns.seasonality(read.list_transactions(entries), "t", TODAY, None, 2)
    assert short.items == [] and any("24 whole months" in n for n in short.notes)


def test_an_opening_balance_is_not_the_start_of_history():
    text = ledger_text(9, 9) + '\n2025-01-01 open Equity:Opening GBP\n2026-01-01 * "Opening"\n  Assets:Bank  5000.00 GBP\n  Equity:Opening\n'
    result = build(text, profile=Profile(), today=dt.date(2026, 9, 26))
    assert result.months_of_history == 0 and result.method == "run_rate" and float(result.monthly_spending) > 0, "nine empty months must not count as history"
    from beancount_mcp.ledger.analytics import breakdown
    from beancount_mcp.models.analytics import BreakdownRequest

    entries, _, _ = loader.load_string(text)
    summary = breakdown(entries, "t", BreakdownRequest(), dt.date(2026, 9, 26)).samples[0]
    assert summary.days == 26, "days run from the first spending, 1 to 26 September"


def test_a_few_days_of_history_are_not_extended_into_a_month():
    with pytest.raises(RecipeError, match="not enough history"):
        build(ledger_text(9, 9), profile=Profile(), today=dt.date(2026, 9, 5))

def test_a_young_ledger_with_exactly_three_months_still_forecasts():
    result = build(ledger_text(5, 8))
    assert result.months_of_history == 3, "the month a ledger starts in is partial, so June, July and August are the whole ones"
    assert result.method == "median" and result.confidence == "low", "three months cannot be back-tested, so the typical month stands in"
    assert float(result.monthly_spending) > 0


def test_explicit_methods_that_have_no_history_are_refused_not_crashed():
    with pytest.raises(RecipeError, match="at least one whole month"):
        build(ledger_text(9, 9), request=ForecastRequest(method="median"), today=dt.date(2026, 9, 8))
    with pytest.raises(RecipeError, match="at least one whole month"):
        build(ledger_text(1, 0), request=ForecastRequest(method="ewma"), today=dt.date(2026, 1, 3))


def test_seasonal_needs_a_window_for_every_month_not_only_two_whole_years():
    h = fc.History(
        first_day=dt.date(2024, 1, 1),
        months=[(2024 + n // 12, 1 + n % 12) for n in range(24)],
        out=[0.0] * 13 + [100.0] * 11,
        inflow=[0.0] * 24,
        daily_out=[1.0],
        run_days=10,
        run_out=10.0,
    )
    with pytest.raises(RecipeError, match="24 whole months with spending"):
        fc.monthly_rates("seasonal", h, Profile(), "GBP", [dt.date(2026, 1, 1)])
