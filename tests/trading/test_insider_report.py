"""The insider report: classification, grouping, derived figures and headline,
on rows built by hand. Figures in comments are worked out by hand.

Each row is its own filing unless a test gives rows the same accession."""

from datetime import date
from itertools import count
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
FILING = "0000000000-26-999999"
_accessions = count(1)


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
        accession=f"0000000000-26-{next(_accessions):06d}",
        filed=date(2026, 6, 2),
        owner=owner,
        role="Director",
        trade_date=date(2026, 6, 1),
        code=code,
        derivative=False,
        acquired=code in ("P", "A", "M"),
        security="Common Stock",
        ownership="direct",
        unchanged_holdings=(),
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


def test_rows_of_one_filing_and_kind_are_one_trade():
    rows = [
        _row(shares=100, price=10, after=900, accession=FILING, trade_date=date(2026, 6, 1)),
        _row(shares=300, price=20, after=600, accession=FILING, trade_date=date(2026, 6, 2)),
    ]
    (trade,) = _report(rows).trades

    # 100 x 10 + 300 x 20 = 7,000 for 400 shares: average 17.5.
    assert (trade.shares, trade.value, trade.average_price) == (400, 7000, 17.5)
    assert (trade.first_date, trade.last_date) == (date(2026, 6, 1), date(2026, 6, 2))
    assert trade.rows == tuple(rows)


def test_a_buy_and_a_sale_in_one_filing_are_two_trades():
    rows = [_row(code="P", accession=FILING), _row(code="S", accession=FILING)]
    kinds = [t.kind for t in _report(rows).trades]
    assert sorted(kinds) == [TradeKind.DISCRETIONARY_BUY, TradeKind.DISCRETIONARY_SELL]


def _share(rows, filing=None):
    """share_of_holding for a trade whose filing has only its own rows, or `filing`."""
    return share_of_holding(rows, filing or rows)


def test_share_of_a_sale_is_against_the_holding_before_it():
    # Althoff, 2026-06-01: sold 15,500, held 110,477.434 after, so 125,977.434 before.
    assert _share([_row(code="S", shares=15500, after=110477.434)]) == pytest.approx(
        0.12304, abs=1e-5
    )


def test_share_of_a_buy_is_against_the_holding_before_it():
    # 100 bought, 400 held after: 300 before, a third.
    assert _share([_row(code="P", shares=100, after=400)]) == pytest.approx(1 / 3)


def test_share_of_several_rows_is_against_the_holding_before_the_first():
    # 1,000 before; sold 100 then 200, leaving 900 then 700: 300 of 1,000.
    rows = [_row(shares=100, after=900), _row(shares=200, after=700)]
    assert _share(rows) == pytest.approx(0.3)


def test_share_of_holding_is_unknown_without_a_holding_before():
    assert _share([_row(code="P", shares=100, after=100)]) is None
    assert _share([_row(after=None)]) is None


def test_an_indirect_holding_listed_unchanged_counts_toward_the_holdings():
    """D23, Stanton's buy of 2026-03: 5,000 bought, 83,905 held directly after,
    and 3,622 in a family trust: 5,000 of 82,527 before is 6.06%, not the 6.34%
    of the direct holding alone."""
    trust = (("Common Stock", "By Family Trust", 3622.0),)
    buy = _row(code="P", shares=5000, after=83905, unchanged_holdings=trust)
    assert _share([buy]) == pytest.approx(5000 / 82527)


def test_two_unchanged_holdings_of_one_name_both_count():
    trusts = (("Common Stock", "By Trust", 400.0), ("Common Stock", "By Trust", 600.0))
    # 100 sold of 1,000 direct + 1,000 in the two trusts.
    assert _share([_row(shares=100, after=900, unchanged_holdings=trusts)]) == pytest.approx(0.05)


def test_a_holding_of_another_security_does_not_count():
    other = (("Class B Common Stock", "By Trust", 1e6),)
    assert _share([_row(shares=100, after=900, unchanged_holdings=other)]) == pytest.approx(0.1)


def test_a_transaction_in_another_security_does_not_count():
    sale = _row(shares=100, after=900, accession=FILING)
    other = _row(
        code="G", shares=10, after=5000, security="Class B", ownership="By Trust", accession=FILING
    )
    (trade,) = _report([other, sale]).trades
    assert trade.share_of_holding == pytest.approx(0.1)


def test_rows_from_several_holdings_are_measured_against_all_of_them():
    # Sold 100 directly (1,000 before) and 50 from a trust (5,000 before): 150 of 6,000.
    rows = [
        _row(shares=100, after=900, accession=FILING),
        _row(shares=50, after=4950, ownership="By Trust", accession=FILING),
    ]
    (trade,) = _report(rows).trades
    assert trade.share_of_holding == pytest.approx(150 / 6000)


def test_other_rows_of_the_filing_set_each_holdings_amount_before_the_trade():
    """A grant before the sale counts at its holding after; a gift from a trust
    after the sale counts at the trust's holding before the gift."""
    grant = _row(code="A", shares=500, after=1500, accession=FILING)
    sale = _row(code="S", shares=300, after=1200, accession=FILING)
    gift = _row(code="G", shares=40, after=960, ownership="By Trust", accession=FILING)
    (trade,) = _report([grant, sale, gift]).trades
    # Before the sale: 1,500 direct + 1,000 in the trust. 300 of 2,500.
    assert trade.share_of_holding == pytest.approx(300 / 2500)


def test_an_unknown_amount_in_any_holding_makes_the_share_unknown():
    unknown = (("Common Stock", "By GRAT", None),)
    assert _share([_row(unchanged_holdings=unknown)]) is None


@pytest.mark.parametrize(
    "footnote",
    [
        "This acquisition was broker initiated without the reporting person's direction.",
        "Broker-initiated sale.",
        "Sold without the reporting person's knowledge.",
        "Shares were sold through automatic transactions to cover withholding taxes due upon vesting.",
        "Sold to cover tax obligations.",
    ],
)
def test_a_footnote_saying_the_insider_did_not_decide_makes_the_trade_undirected(footnote):
    """D22: the phrase list, case aside, on the row's own footnotes."""
    assert classify(_row(code="S", footnotes=(footnote,))) is TradeKind.UNDIRECTED_SELL
    assert classify(_row(code="P", footnotes=(footnote.upper(),))) is TradeKind.UNDIRECTED_BUY


def test_undirected_wins_over_a_ticked_plan_box():
    assert classify(_row(plan=True, footnotes=("Broker initiated.",))) is TradeKind.UNDIRECTED_SELL


def test_the_phrase_in_the_filings_remarks_alone_does_not_make_a_row_undirected():
    row = _row(
        remarks="The broker initiated these trades without the reporting person's direction."
    )
    assert classify(row) is TradeKind.DISCRETIONARY_SELL


def test_smiths_rows_are_undirected_and_the_headline_shows_them_apart():
    """The user's hand check of MSFT: Smith's broker buy and both broker sells."""
    note = ("broker initiated without the reporting person's direction, approval, or knowledge",)
    rows = [
        _row(code="P", shares=3842, price=377.465, owner="Smith", footnotes=note, accession=FILING),
        _row(code="S", shares=30, price=390.5729, owner="Smith", footnotes=note, accession=FILING),
        _row(
            code="S", shares=3812, price=438.8197, owner="Smith", footnotes=note, accession=FILING
        ),
        _row(code="P", shares=5000, price=400, owner="Stanton"),
    ]
    assert headline(_report(rows)) == (
        "1 discretionary buy ($2.0M) by 1 insider; 0 discretionary sells; 0 plan sells; "
        "1 undirected buy ($1.5M) by 1 insider; 1 undirected sell ($1.7M) by 1 insider; "
        "0 other transactions (grants, tax withholding, gifts, exercises)."
    )


@pytest.mark.parametrize(
    "traded, filed, late",
    [
        (date(2026, 6, 1), date(2026, 6, 3), False),  # Monday, filed Wednesday
        (date(2026, 6, 1), date(2026, 6, 4), True),  # Thursday: three business days
        (date(2026, 6, 5), date(2026, 6, 9), False),  # Friday, filed Tuesday
        (date(2026, 6, 5), date(2026, 6, 10), True),
    ],
)
def test_a_filing_more_than_two_business_days_after_the_trade_is_late(traded, filed, late):
    (trade,) = _report([_row(trade_date=traded, filed=filed)]).trades
    assert trade.filed_late is late
    assert trade.days_to_file == (filed - traded).days


def test_lateness_runs_from_the_first_trade_date():
    rows = [
        _row(trade_date=date(2026, 6, 1), filed=date(2026, 6, 5), accession=FILING),
        _row(trade_date=date(2026, 6, 4), filed=date(2026, 6, 5), accession=FILING),
    ]
    (trade,) = _report(rows).trades
    assert (trade.filed_late, trade.days_to_file) == (True, 4)


@pytest.mark.parametrize(
    "where", [{"footnotes": ("Matchable under Section 16(b).",)}, {"remarks": "short-swing profit"}]
)
def test_a_section_16b_mention_in_a_footnote_or_the_remarks_is_flagged(where):
    (trade,) = _report([_row(**where)]).trades
    assert trade.mentions_section_16b and trade.to_check


def test_trades_to_check_by_hand_are_a_gap():
    late = _row(trade_date=date(2025, 4, 23), filed=date(2025, 12, 12))
    report = _report([late, _row(remarks="Section 16(b)"), _row()])
    assert report.gaps == [
        "2 trade(s) to check by hand: filed over 2 business days after the trade or mention Section 16(b); marked on their lines"
    ]


def test_value_is_shares_times_price():
    (trade,) = _report([_row(shares=250, price=4.5)]).trades
    assert trade.value == 1125.0


def test_a_trade_with_a_row_without_a_price_has_no_value_and_a_gap():
    rows = [_row(price=None, accession=FILING), _row(price=10, accession=FILING)]
    report = _report(rows)

    assert (report.trades[0].value, report.trades[0].average_price) == (None, None)
    assert report.gaps == [
        f"Doe Jane discretionary sell of 2026-06-01 ({FILING}): a row has no price, value unknown"
    ]


def test_headline_totals_the_trades_that_have_a_price():
    report = _report([_row(price=None), _row(shares=100, price=10)])
    assert "2 discretionary sells ($1.0K) by 1 insider" in headline(report)


def test_headline_counts_trades_not_rows():
    rows = [_row(accession=FILING) for _ in range(18)]
    assert headline(_report(rows)).startswith("0 discretionary buys; 1 discretionary sell ($18.0K)")


def test_other_rows_are_counted_not_listed():
    rows = [
        _row(code="S", accession=FILING),
        _row(code="S", accession=FILING),
        _row(code="F"),
        _row(code="A"),
        _row(code="S", derivative=True),
    ]
    report = _report(rows)

    assert len(report.trades) == 1
    assert report.other_transactions == 3


def test_trades_are_listed_newest_trade_first():
    old, new = _row(trade_date=date(2026, 1, 5)), _row(trade_date=date(2026, 9, 5))
    span = [
        _row(trade_date=date(2025, 12, 1), accession=FILING),
        _row(trade_date=date(2026, 5, 1), accession=FILING),
    ]
    order = [t.rows for t in _report([old, *span, new]).trades]
    assert order == [(new,), tuple(span), (old,)]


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
