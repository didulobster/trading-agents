"""The insider report: classification, derived figures and headline, on rows
built by hand. Figures in comments are worked out by hand."""

from datetime import date
from typing import Any

import pytest

from app.trading.domain.insider import (
    InsiderTransaction,
    TradeKind,
    build_insider_report,
    classify,
    headline,
    is_insider_trade,
    money,
    share_of_holding,
)

AS_OF = date(2026, 12, 12)


def _row(
    code: str = "S",
    shares: float = 100.0,
    price: float | None = 10.0,
    after: float | None = 900.0,
    plan: bool | None = False,
    owner: str = "Doe Jane",
    **kw,
) -> InsiderTransaction:
    fields: dict[str, Any] = dict(
        accession="0000000000-26-000001",
        filed=date(2026, 6, 2),
        owner=owner,
        role="Director",
        trade_date=date(2026, 6, 1),
        code=code,
        derivative=False,
        shares=shares,
        price=price,
        shares_after=after,
        plan=plan,
        footnotes=(),
        remarks=None,
    )
    return InsiderTransaction(**fields | kw)


def _report(rows, amendments=0):
    return build_insider_report("MSFT", AS_OF, rows, amendments)


@pytest.mark.parametrize(
    "code, plan, kind",
    [
        ("P", False, TradeKind.DISCRETIONARY_BUY),
        ("S", False, TradeKind.DISCRETIONARY_SELL),
        ("P", True, TradeKind.PLAN_BUY),
        ("S", True, TradeKind.PLAN_SELL),
        ("S", None, TradeKind.DISCRETIONARY_SELL),
    ],
)
def test_the_10b5_1_box_decides_plan_or_discretionary(code, plan, kind):
    assert classify(_row(code=code, plan=plan)) is kind


@pytest.mark.parametrize("code", ["F", "A", "G", "M", "D", "C"])
def test_other_codes_are_not_insider_trades(code):
    assert not is_insider_trade(_row(code=code))


def test_a_derivative_sale_is_not_an_insider_trade():
    assert not is_insider_trade(_row(code="S", derivative=True))
    assert is_insider_trade(_row(code="S")) and is_insider_trade(_row(code="P"))


def test_share_of_a_sale_is_against_the_holding_before_it():
    # Althoff, 2026-06-01: sold 15,500, held 110,477.434 after, so 125,977.434 before.
    assert share_of_holding(_row(code="S", shares=15500, after=110477.434)) == pytest.approx(
        0.12304, abs=1e-5
    )


def test_share_of_a_buy_is_against_the_holding_before_it():
    # 100 bought, 400 held after: 300 before, a third.
    assert share_of_holding(_row(code="P", shares=100, after=400)) == pytest.approx(1 / 3)


def test_share_of_holding_is_unknown_without_a_holding_before():
    assert share_of_holding(_row(code="P", shares=100, after=100)) is None
    assert share_of_holding(_row(after=None)) is None


def test_value_is_shares_times_price():
    (trade,) = _report([_row(shares=250, price=4.5)]).trades
    assert trade.value == 1125.0


def test_a_trade_without_a_price_has_no_value_and_a_gap():
    report = _report([_row(price=None, accession="0000000000-26-000009")])

    assert report.trades[0].value is None
    assert report.gaps == [
        "Doe Jane discretionary sell of 2026-06-01 (0000000000-26-000009): no price, value unknown"
    ]


def test_headline_totals_the_trades_that_have_a_price():
    report = _report([_row(price=None), _row(shares=100, price=10)])
    assert "2 discretionary sells ($1.0K) by 1 insider" in headline(report)


def test_other_rows_are_counted_not_listed():
    rows = [_row(code="S"), _row(code="F"), _row(code="A"), _row(code="S", derivative=True)]
    report = _report(rows)

    assert len(report.trades) == 1
    assert report.other_transactions == 3


def test_trades_are_listed_newest_trade_first():
    old, new = _row(trade_date=date(2026, 1, 5)), _row(trade_date=date(2026, 9, 5))
    assert [t.transaction for t in _report([old, new]).trades] == [new, old]


def test_headline_counts_dollars_and_distinct_insiders():
    rows = [
        _row(code="P", shares=1000, price=400, owner="A"),  # $400K
        _row(code="P", shares=2000, price=1500, owner="B"),  # $3.0M
        _row(code="S", shares=10, price=50, owner="A"),  # $500
        _row(code="S", shares=1e6, price=500, plan=True, owner="C"),  # $500M
        _row(code="S", shares=3e6, price=500, plan=True, owner="C"),  # $1.5B
        _row(code="F"),
        _row(code="A"),
    ]

    assert headline(_report(rows)) == (
        "2 discretionary buys ($3.4M) by 2 insiders; 1 discretionary sell ($500) by 1 insider; "
        "2 plan sells ($2.0B) by 1 insider; 2 other transactions (grants, tax withholding, gifts, exercises)."
    )


def test_headline_names_empty_kinds_and_shows_plan_buys_only_when_present():
    assert headline(_report([])) == (
        "0 discretionary buys; 0 discretionary sells; 0 plan sells; "
        "0 other transactions (grants, tax withholding, gifts, exercises)."
    )
    assert "1 plan buy ($1.0K) by 1 insider" in headline(_report([_row(code="P", plan=True)]))


def test_trades_from_before_the_checkbox_are_a_gap():
    report = _report([_row(plan=None), _row(plan=None), _row(plan=False)])

    assert report.gaps == [
        "2 trade(s) filed before the 10b5-1 checkbox existed: counted as discretionary; "
        "their footnotes may say they were under a plan"
    ]


def test_skipped_amendments_are_a_gap():
    assert _report([], amendments=3).gaps == ["3 amended Form 4 filing(s) (4/A) not read"]


@pytest.mark.parametrize(
    "amount, text",
    [
        (3_400_000, "$3.4M"),
        (27_200_000, "$27.2M"),
        (1.5e9, "$1.5B"),
        (850_000, "$850.0K"),
        (999, "$999"),
    ],
)
def test_money(amount, text):
    assert money(amount) == text
