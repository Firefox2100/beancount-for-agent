import datetime as dt
from decimal import Decimal as D

import pytest
from beancount import loader

from beancount_mcp.models import Profile
from beancount_mcp.models.tax import TaxMark
from beancount_mcp.tax import regime, regimes, uk

RATES = uk._table()["2026-27"]


def tax(ns=0, sv=0, dv=0, paid=0, rates=RATES):
    return uk.estimate(rates, D(ns), D(sv), D(dv), D(paid))


def test_the_tax_year_runs_from_6_april_to_5_april():
    assert uk.tax_year(dt.date(2026, 4, 5)) == "2025-26" and uk.tax_year(dt.date(2026, 4, 6)) == "2026-27"
    assert uk.tax_year(dt.date(2027, 1, 1)) == "2026-27" and uk.bounds("2026-27") == (dt.date(2026, 4, 6), dt.date(2027, 4, 5))
    assert uk.tax_year(dt.date(2099, 12, 31)) == "2099-00"


@pytest.mark.parametrize(("ns", "sv", "dv", "expected"), [
    (12570, 0, 0, "0.00"),
    (30000, 0, 0, "3486.00"),                      # (30000 - 12570) at 20%
    (60000, 0, 0, "11432.00"),                     # 37700 at 20% and 9730 at 40%
    (30000, 1500, 0, "3586.00"),                   # 1000 of savings is free (basic rate), 500 at 20%
    (60000, 1500, 0, "11832.00"),                  # higher-rate payer: 500 allowance, so 1000 of savings at 40%
    (30000, 0, 2000, "3647.25"),                   # 500 free, 1500 at 10.75%
    (110000, 0, 0, None),                          # allowance tapers to 7570
    (20000, 4000, 0, "2086.00"),                   # no starting band (pay is over it); 1000 free, 3000 at 20% = 600
    (14000, 4000, 0, "286.00"),                    # starting band 3570 plus 430 of PSA cover all the savings
])
def test_estimates_match_hand_worked_figures(ns, sv, dv, expected):
    result = tax(ns, sv, dv)
    if expected is None:
        assert result.personal_allowance == "7570.00" and result.total_tax == str((D("37700") * D("0.2") + (D("110000") - D("7570") - D("37700")) * D("0.4")).quantize(D("0.01")))
    else:
        assert result.total_tax == expected


def test_savings_in_the_starting_band_use_up_the_band_but_are_not_taxed():
    assert [(l.label, l.tax) for l in tax(14000, 4000).lines] == [("Income at the basic rate", "286.00")]
    # 16,000 of pay: 3,430 taxable, so 1,570 of the band is left and the PSA (1,000) covers the next 1,000 of 3,000
    result = tax(16000, 3000)
    assert next(l for l in result.lines if l.label.startswith("Savings")).tax == "86.00" and result.total_tax == "772.00"


def test_dividends_push_the_savings_allowance_into_the_higher_band():
    # £60,000 of dividends on top of £30,000 of interest is £90,000 of income: the higher rate applies, so the savings
    # allowance is £500 rather than £1,000, even though the non-dividend income alone stays inside the basic band.
    savings = next(l for l in tax(0, 30000, 60000).lines if l.label.startswith("Savings"))
    assert (savings.taxable, savings.tax) == ("11930.00", "2386.00")
    alone = next(l for l in tax(0, 30000).lines if l.label.startswith("Savings"))
    assert (alone.taxable, alone.tax) == ("11430.00", "2286.00")  # £1,000 of allowance, not £500


def test_dividends_sit_on_top_of_other_income_and_a_higher_band_pays_more():
    result = tax(60000, 0, 10000)
    assert [l.label for l in result.lines] == ["Income at the basic rate", "Income at the higher rate", "Dividends at the higher rate"]
    assert next(l for l in result.lines if l.label.startswith("Dividends")).tax == str((D("9500") * D("0.3575")).quantize(D("0.01")))


def test_the_balance_is_tax_less_what_was_paid_and_may_be_a_refund():
    assert tax(30000, paid=4000).balance == "-514.00" and tax(30000, paid=0).balance == "3486.00"


def test_old_year_rates_are_flagged_and_unknown_years_have_none():
    older = uk._table()["2025-26"]
    assert older.isa_limit is None and any("ISA limit" in n for n in older.unverified) and older.dividend_rates["basic"] == D("0.0875")
    assert "2027-28" not in uk._table()
    assert regime("uk") is uk.UK and set(regimes()) == {"uk"}
    with pytest.raises(Exception, match="unknown tax regime"):
        regime("fr")


LEDGER = """
2026-01-01 open Assets:Bank
2026-01-01 open Assets:ISA GBP
2026-01-01 open Assets:ISA2 GBP
2026-01-01 open Income:Salary GBP
2026-01-01 open Income:Interest:Bond GBP
2026-01-01 open Income:Interest:ISA GBP
2026-01-01 open Income:Gifts GBP
2026-01-01 open Income:Side GBP
2026-01-01 open Income:Dividends GBP
2026-01-01 open Expenses:Tax:PAYE GBP
2026-01-01 open Income:Foreign USD

2026-05-01 * "Employer" "May pay"
  Income:Salary  -30000.00 GBP
  Expenses:Tax:PAYE  3000.00 GBP
  Assets:Bank  27000.00 GBP
2026-06-01 * "Bond interest"
  Income:Interest:Bond  -1500.00 GBP
  Assets:Bank
2026-06-02 * "ISA interest"
  Income:Interest:ISA  -200.00 GBP
  Assets:ISA
2026-07-01 * "Pay into ISA"
  Assets:Bank  -5000.00 GBP
  Assets:ISA
2026-07-02 * "Move between ISAs"
  Assets:ISA  -1000.00 GBP
  Assets:ISA2
2026-08-01 * "Gift"
  Income:Gifts  -100.00 GBP
  Assets:Bank
2026-08-02 * "Side job"
  Income:Side  -400.00 GBP
  Assets:Bank
2026-09-01 * "Dividend"
  Income:Dividends  -2000.00 GBP
  Assets:Bank
2026-09-02 * "Old year"
  Income:Salary  -999.00 GBP
  Assets:Bank
2026-03-01 * "Previous tax year"
  Income:Salary  -5000.00 GBP
  Assets:Bank
2026-10-01 * "Dollar income"
  Income:Foreign  -50.00 USD
  Assets:Bank  50.00 USD
"""


def summary(marks):
    entries, errors, _ = loader.load_string(LEDGER)
    assert not errors, errors
    return uk.UK.summarise(entries, "t", Profile(tax_marks={k: TaxMark(kind=v) for k, v in marks.items()}), "2026-27")


def test_the_summary_counts_only_marked_accounts_in_the_year_and_flags_the_rest():
    marks = {"Income:Salary": "employment", "Income:Interest:Bond": "interest", "Income:Interest:ISA": "exempt", "Income:Gifts": "exempt",
             "Income:Dividends": "dividends", "Expenses:Tax": "tax_paid", "Assets:ISA": "tax_advantaged_savings", "Assets:ISA2": "tax_advantaged_savings", "Income:Foreign": "other"}
    result = summary(marks)
    got = {line.kind: line.amount for line in result.income}
    assert got == {"employment": "30999.00", "interest": "1500.00", "dividends": "2000.00"}
    assert [u.account for u in result.unmarked] == ["Income:Side"] and result.unmarked[0].suggestion is None
    assert result.other_currencies == {"USD": "50.00"} and result.tax_paid == "3000.00"
    isa = next(a for a in result.allowances if a.name == "ISA subscriptions")
    assert (isa.used, isa.limit, isa.remaining) == ("5000.00", "20000", "15000.00"), "interest and moves between ISAs are not subscriptions"
    assert result.estimate.balance == str((D(result.estimate.total_tax) - 3000).quantize(D("0.01")))
    assert any("no tax mark" in n for n in result.notes) and "not tax advice" in result.disclaimer


def test_marks_apply_to_sub_accounts_and_an_unmarked_ledger_says_so():
    result = summary({"Income:Interest": "interest", "Income:Salary": "employment"})
    assert next(l for l in result.income if l.kind == "interest").amount == "1700.00"
    empty = summary({})
    assert empty.income == [] and any("nothing is counted" in n for n in empty.notes)
    assert {u.account: u.suggestion for u in empty.unmarked}["Income:Salary"] == "employment"
    assert {u.account: u.suggestion for u in empty.unmarked}["Income:Interest:Bond"] == "interest"

def test_rates_read_as_percentages_never_in_exponent_form():
    rates = [(l.label, l.rate) for l in tax(0, 30000, 0).lines]
    assert rates == [("Savings at the basic rate", "20")]
    assert [l.rate for l in tax(0, 0, 60000).lines] == ["10.75", "35.75"]


def test_pay_received_after_tax_is_listed_but_not_taxed_again():
    result = summary({"Income:Salary": "employment_net"})
    assert [line.kind for line in result.income] == ["employment_net"]
    assert result.estimate.total_tax == "0.00"
    assert any("not taxed again" in note for note in result.notes)
