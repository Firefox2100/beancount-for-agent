import datetime as dt

import pytest
from beancount import loader

from beancount_mcp.ledger.analytics import breakdown
from beancount_mcp.ledger.errors import RecipeError
from beancount_mcp.models.analytics import BreakdownRequest, Sample

LEDGER = """
option "operating_currency" "GBP"
2024-01-01 open Assets:Bank GBP
2024-01-01 open Expenses:Food GBP
2024-01-01 open Expenses:Fun GBP
2024-01-01 open Income:Pay GBP

2024-11-02 * "Tesco" "shop" #weekly
  Expenses:Food  10.00 GBP
  Assets:Bank
2024-11-28 * "Tesco" "shop"
  Expenses:Food  20.00 GBP
  Assets:Bank
2024-12-03 * "Cinema" "film"
  Expenses:Fun  15.00 GBP
  Assets:Bank
2025-11-05 * "Tesco" "shop" #weekly
  Expenses:Food  30.00 GBP
  Assets:Bank
2025-11-29 * "Aldi" "late shop"
  Expenses:Food  5.00 GBP
  Assets:Bank
2025-11-30 * "Employer" "pay"
  Income:Pay  -1000.00 GBP
  Assets:Bank
"""
TODAY = dt.date(2025, 12, 31)


@pytest.fixture(scope="module")
def entries():
    found, errors, _ = loader.load_string(LEDGER)
    assert not errors
    return found


def run(entries, **body):
    return breakdown(entries, "t", BreakdownRequest(**body), TODAY)


def nums(values):
    return {c: float(n) for c, n in values.items()}


def test_november_of_every_year_by_year(entries):
    result = run(entries, samples=[Sample(months=[11])], group_by="year")
    assert {r.group: nums(r.values["month 11"]) for r in result.rows} == {"2024": {"GBP": 30}, "2025": {"GBP": 35}}
    assert result.samples[0].transactions == 4


def test_first_week_against_last_week_compares_per_day(entries):
    result = run(entries, samples=[Sample(label="first", days=[1, 7]), Sample(label="last", days=[-7, -1])], group_by="none")
    first, last = result.samples
    assert nums(first.totals) == {"GBP": 55} and nums(last.totals) == {"GBP": 25}
    assert (first.days, last.days) == (97, 98) and float(first.per_day["GBP"]) > float(last.per_day["GBP"])


def test_groups_by_account_payee_tag_and_the_rest_is_added_up(entries):
    by_account = run(entries, group_by="account")
    assert [(r.group, float(r.values["all"]["GBP"])) for r in by_account.rows] == [("Expenses:Food", 65), ("Expenses:Fun", 15)]
    by_payee = run(entries, group_by="payee", top=1)
    assert by_payee.rows[0].group == "Tesco" and nums(by_payee.rows[0].values["all"]) == {"GBP": 60}
    assert nums(by_payee.other.values["all"]) == {"GBP": 20} and by_payee.other.group.startswith("other (2")
    tags = run(entries, group_by="tag")
    assert {r.group: float(r.values["all"]["GBP"]) for r in tags.rows} == {"weekly": 40, "(untagged)": 40}
    assert any("several tags" in n for n in tags.notes)


def test_weekday_filters_income_net_and_refusals(entries):
    assert run(entries, measure="income", group_by="none").samples[0].totals == {"GBP": "1000.00"}
    net = run(entries, measure="net", group_by="year")
    assert {r.group: float(r.values["all"]["GBP"]) for r in net.rows} == {"2024": -45, "2025": 965}
    weekend = run(entries, samples=[Sample(weekdays=["sat", "sun"])], group_by="weekday")
    assert [r.group for r in weekend.rows] == ["sat"]
    only_food = run(entries, account="Expenses:Food", text="aldi", group_by="none")
    assert nums(only_food.samples[0].totals) == {"GBP": 5}
    with pytest.raises(RecipeError, match="net can only be grouped by time"):
        run(entries, measure="net", group_by="payee")
    with pytest.raises(RecipeError, match="different label"):
        run(entries, samples=[Sample(label="a"), Sample(label="a")])


def test_a_sample_with_no_data_says_so_and_bad_days_are_refused(entries):
    result = run(entries, samples=[Sample(years=[2019])], group_by="none")
    assert any("matched no entries" in n for n in result.notes)
    with pytest.raises(ValueError, match="days is a range"):
        Sample(days=[3, -1])
    with pytest.raises(ValueError, match="1 to 12"):
        Sample(months=[13])
