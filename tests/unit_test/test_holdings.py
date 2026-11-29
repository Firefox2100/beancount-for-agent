import datetime as dt
from decimal import Decimal

from beancount import loader

from beancount_mcp.ledger import holdings
from beancount_mcp.models.profile import Profile
from beancount_mcp.models.tax import TaxMark
from beancount_mcp.tax import uk

BOOK = """
option "booking_method" "FIFO"
2026-01-01 open Assets:Broker STOCK
2026-01-01 open Assets:Broker:Cash GBP
2026-01-01 open Assets:Isa STOCK
2026-01-01 open Assets:Isa:Cash GBP
2026-01-01 open Equity:Open
2026-01-01 open Income:Gains
2026-04-10 * "buy"
  Assets:Broker  100 STOCK {10 GBP}
  Equity:Open
2026-05-10 * "buy"
  Assets:Broker  100 STOCK {14 GBP}
  Equity:Open
2026-06-10 * "sell from the pool"
  Assets:Broker  -150 STOCK {} @ 15 GBP
  Assets:Broker:Cash  2250.00 GBP
  Income:Gains
2026-07-20 * "buy same day"
  Assets:Broker  50 STOCK {11 GBP}
  Equity:Open
2026-07-20 * "sell same day"
  Assets:Broker  -50 STOCK {} @ 13 GBP
  Assets:Broker:Cash  650.00 GBP
  Income:Gains
2026-08-01 * "sell"
  Assets:Broker  -40 STOCK {} @ 16 GBP
  Assets:Broker:Cash  640.00 GBP
  Income:Gains
2026-08-15 * "buy back within 30 days"
  Assets:Broker  40 STOCK {12 GBP}
  Equity:Open
2026-09-01 * "in an ISA"
  Assets:Isa  10 STOCK {1 GBP}
  Equity:Open
2026-09-02 * "sold in an ISA"
  Assets:Isa  -10 STOCK {} @ 50 GBP
  Assets:Isa:Cash  500.00 GBP
  Income:Gains
2026-11-01 price STOCK 20 GBP
"""


def entries(text=BOOK):
    found, errors, _ = loader.load_string(text)
    assert not errors, errors
    return found


def disposals(excluded=frozenset()):
    return holdings.uk_disposals(entries(), "GBP", set(excluded))[0]


def test_each_sale_is_matched_by_the_same_day_then_30_day_then_pool_rule():
    got = {(d.date.isoformat(), d.rule): (d.units, d.proceeds, d.cost, d.gain) for d in disposals({"Assets:Isa"})}
    # pool of 100 at 10 and 100 at 14 averages 12: 150 units cost 1800 and fetch 2250
    assert got[("2026-06-10", "section 104")] == ("150", "2250.00", "1800.00", "450.00")
    assert got[("2026-07-20", "same day")] == ("50", "650.00", "550.00", "100.00")
    assert got[("2026-08-01", "30 day")] == ("40", "640.00", "480.00", "160.00")
    assert len(got) == 3


def test_an_isa_is_left_out_of_capital_gains():
    assert {d.date for d in disposals({"Assets:Isa"})} == {dt.date(2026, 6, 10), dt.date(2026, 7, 20), dt.date(2026, 8, 1)}
    assert dt.date(2026, 9, 2) in {d.date for d in disposals()}


def test_the_year_summary_applies_the_exempt_amount_and_rates():
    marks = {"Assets:Isa": TaxMark(kind="tax_advantaged_savings")}
    summary = uk.UK.summarise(entries(), "t", Profile(tax_marks=marks), "2026-27")
    gains = summary.gains
    assert (gains.total_gains, gains.net_gain, gains.annual_exempt_amount, gains.taxable_gain) == ("710.00", "710.00", "3000", "0.00")
    assert gains.estimated_tax == "0.00"


def test_gains_over_the_exempt_amount_are_taxed_at_the_basic_rate_inside_the_band():
    big = BOOK.replace("@ 15 GBP\n  Assets:Broker:Cash  2250.00 GBP", "@ 45 GBP\n  Assets:Broker:Cash  6750.00 GBP")
    summary = uk.UK.summarise(entries(big), "t", Profile(tax_marks={"Assets:Isa": TaxMark(kind="tax_advantaged_savings")}), "2026-27")
    # the pool sale now gains 6750 - 1800 = 4950, with 260 more: (5210 - 3000) at 18% inside the empty basic band
    assert summary.gains.taxable_gain == "2210.00" and summary.gains.estimated_tax == "397.80"


def test_holdings_are_valued_at_the_latest_price_with_an_annual_return():
    got = holdings.holdings(entries("2026-01-01 open Assets:B STOCK\n2026-01-01 open Equity:O\n2026-01-01 * \"b\"\n  Assets:B  10 STOCK {100 GBP}\n  Equity:O\n2027-01-01 price STOCK 120 GBP\n"), "t", dt.date(2027, 1, 1))
    row = got.holdings[0]
    assert (row.units, row.cost, row.value, row.gain) == ("10", "1000.00", "1200.00", "200.00")
    assert got.annual_return == {"GBP": "20.0"} and got.totals["GBP"]["gain"] == "200.00"


def test_the_annual_return_solves_for_dated_flows():
    rate = holdings.xirr([(dt.date(2026, 1, 1), Decimal(-1000)), (dt.date(2027, 1, 1), Decimal(1100))])
    assert abs(rate - Decimal("0.1")) < Decimal("0.0001")
    assert holdings.xirr([(dt.date(2026, 1, 1), Decimal(-1000))]) is None
