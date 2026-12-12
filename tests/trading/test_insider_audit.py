"""Steps 2.5 and 2.6: the insider report as pack text, one line per trade (a
filing's rows of one kind), every line traceable to its Form 4."""

import re
from datetime import date
from pathlib import Path
from typing import Any

from app.trading.domain.insider import Form4Filing, InsiderTransaction, build_insider_report
from app.trading.domain.insider_audit import render_insider
from app.trading.infrastructure.form4_port import parse_form4

AS_OF = date(2026, 12, 12)
FIXTURES = Path(__file__).parent / "fixtures" / "form4"


def _row(
    code: str = "S", plan: bool | None = False, accession: str = "0000000000-26-000001", **kw
) -> InsiderTransaction:
    fields: dict[str, Any] = dict(
        accession=accession,
        filed=date(2026, 6, 2),
        owner="Doe Jane",
        role="EVP, Strategy",
        trade_date=date(2026, 6, 1),
        code=code,
        derivative=False,
        acquired=code in ("P", "A", "M"),
        security="Common Stock",
        ownership="direct",
        unchanged_holdings=(),
        shares=15500.0,
        price=460.988,
        shares_after=110477.434,
        plan=plan,
        footnotes=(),
        remarks=None,
    )
    return InsiderTransaction(**fields | kw)


def _text(rows, amendments=0):
    return render_insider(build_insider_report("MSFT", AS_OF, rows, amendments))


def _lines(text, prefix):
    return [line.strip() for line in text.splitlines() if line.lstrip().startswith(prefix)]


def test_a_trade_row_reads_as_filed_with_its_derived_figures():
    # 15,500 x $460.988 = $7,145,314; held 125,977.434 before, so 12.3%.
    assert (
        "  2026-06-01 | Doe Jane (EVP, Strategy) | discretionary sell | 15,500 @ $460.988 = $7.1M | "
        "12.3% of holdings | filed 2026-06-02, 0000000000-26-000001"
    ) in _text([_row()]).splitlines()


def test_the_text_opens_with_ticker_date_and_headline():
    lines = _text([_row(), _row(code="F")]).splitlines()

    assert lines[0] == "INSIDER: MSFT as of 2026-12-12"
    assert lines[2].startswith("0 discretionary buys; 1 discretionary sell ($7.1M) by 1 insider;")
    assert lines[2].endswith("1 other transactions (grants, tax withholding, gifts, exercises).")


def test_fractional_shares_and_prices_print_to_four_places_without_trailing_zeros():
    text = _text([_row(shares=4810.353, price=531.0, shares_after=1.0)])
    assert "| 4,810.353 @ $531 = $2.6M |" in text


def test_buys_and_discretionary_sales_show_footnotes_plan_sales_do_not():
    rows = [
        _row(code="P", footnotes=("buy note",)),
        _row(code="S", footnotes=("sale note",)),
        _row(code="S", plan=True, footnotes=("weighted average",)),
    ]
    assert _lines(_text(rows), "Footnote:") == ["Footnote: buy note", "Footnote: sale note"]


def test_plan_sales_show_their_filings_remarks():
    text = _text([_row(plan=True, remarks="10b5-1 plan adopted June 10")])
    assert _lines(text, "Remarks:") == ["Remarks: 10b5-1 plan adopted June 10"]


def test_a_filings_remarks_appear_once_across_its_trades():
    rows = [_row(code="P", remarks="filed late"), _row(code="S", remarks="filed late")]
    assert _lines(_text(rows), "Remarks:") == ["Remarks: filed late"]


def test_a_trade_of_several_rows_shows_totals_average_and_the_rows_price_range():
    rows = [
        _row(shares=100, price=10, shares_after=900, trade_date=date(2026, 6, 1)),
        _row(shares=300, price=20, shares_after=600, trade_date=date(2026, 6, 2)),
    ]
    # 7,000 for 400 shares: average 17.50; 400 of the 1,000 held before.
    assert (
        "  2026-06-01 to 2026-06-02 | Doe Jane (EVP, Strategy) | discretionary sell | "
        "400 @ avg $17.50 (row prices $10 to $20, 2 rows) = $7.0K | 40.0% of holdings | "
        "filed 2026-06-02, 0000000000-26-000001"
    ) in _text(rows).splitlines()


def test_the_price_range_is_the_trades_own_from_the_range_footnotes():
    """D24: each row's price is already an average; Hood's sale of 2026-11-09
    ran $543.78 to $545.20 while its two rows averaged $544.2359 and $544.9467."""
    ranged = "executed in multiple trades at prices ranging from ${} to ${}. Weighted average."
    rows = [
        _row(price=544.2359, footnotes=(ranged.format("543.78", "544.77"),)),
        _row(price=544.9467, footnotes=(ranged.format("544.79", "545.20"),)),
    ]
    assert "(trades $543.78 to $545.2, 2 rows)" in _text(rows)


def test_one_row_shows_its_trades_range_beside_the_price_as_filed():
    note = "at prices ranging from $1,438.8169 to $1,438.8201, inclusive"
    assert "@ $460.988 (trades $1,438.8169 to $1,438.8201) =" in _text([_row(footnotes=(note,))])


def test_without_a_range_footnote_on_every_row_the_rows_prices_are_labelled_as_such():
    rows = [
        _row(price=10, footnotes=("prices ranging from $9 to $11",)),
        _row(price=20),
    ]
    assert "(row prices $10 to $20, 2 rows)" in _text(rows)


def test_rows_at_one_price_show_no_range():
    assert "@ avg $460.99 (2 rows) =" in _text([_row(), _row()])


def test_a_late_filing_and_a_section_16b_mention_ask_for_a_check_by_hand():
    late = _row(trade_date=date(2025, 4, 23), filed=date(2025, 12, 12), remarks="Section 16(b)")
    (line,) = _lines(_text([late]), "2025-04-23")
    assert line.endswith(
        "| check by hand: filed 233 days after the trade (deadline 2 business days); mentions Section 16(b)"
    )


def test_a_trade_filed_on_time_has_no_check_mark():
    (line,) = _lines(_text([_row()]), "2026-06-01")
    assert line.endswith("| filed 2026-06-02, 0000000000-26-000001")


def test_footnotes_differing_only_in_figures_are_shown_once_with_a_count():
    rows = [
        _row(footnotes=("Sold at prices from $1.00 to $2.00.", "Includes 10 RSUs.")),
        _row(footnotes=("Sold at prices from $3.10 to $4.00.", "Includes 10 RSUs.")),
        _row(footnotes=("Sold at prices from $5.00 to $6,000.25.", "Sold by the trustee.")),
    ]
    assert _lines(_text(rows), "Footnote") == [
        "Footnote (x3, figures differ): Sold at prices from $1.00 to $2.00.",
        "Footnote: Includes 10 RSUs.",
        "Footnote: Sold by the trustee.",
    ]


def test_unknown_price_and_holding_are_said_not_guessed():
    text = _text([_row(price=None, shares_after=None)])
    assert "| 15,500 @ no price = value unknown | holdings before unknown |" in text


def test_a_tiny_share_of_holding_is_not_shown_as_zero():
    assert "| <0.1% of holdings |" in _text([_row(shares=30, shares_after=455408.7633)])


def test_every_trade_row_names_its_filed_date_and_accession():
    rows = [
        _row(accession=f"0000000000-26-00000{i}", trade_date=date(2026, 1, i)) for i in range(1, 6)
    ]
    trade_rows = [
        line for line in _text(rows).splitlines() if re.match(r"  \d{4}-\d\d-\d\d \|", line)
    ]

    assert len(trade_rows) == 5
    assert all(
        re.search(r"\| filed \d{4}-\d\d-\d\d, \d{10}-\d\d-\d{6}( \|.*)?$", line)
        for line in trade_rows
    )


def test_without_trades_there_is_no_trade_list_but_gaps_are_shown():
    text = _text([_row(code="A")], amendments=2)

    assert "Trades, newest first" not in text
    assert text.endswith("Gaps:\n- 2 amended Form 4 filing(s) (4/A) not read")


def test_smiths_filing_shows_who_directed_the_trades():
    """D14 and D22 exist for this filing: only its footnotes and remarks say
    the broker traded without him."""
    filing = Form4Filing("0000789019-25-000120", date(2025, 12, 12), "xslF345X06/form4.xml")
    rows = parse_form4((FIXTURES / "broker-initiated-buy.xml").read_text(), filing)
    text = render_insider(build_insider_report("MSFT", date(2025, 12, 12), rows, 0))

    assert "| undirected buy | 3,842 @ $377.465 = $1.5M" in text
    # Two sales, 30 @ 390.5729 and 3,812 @ 438.8197, of the 455,438.7633 held before;
    # only the second has a range footnote, so the rows' prices are shown.
    assert (
        "| undirected sell | 3,842 @ avg $438.44 (row prices $390.5729 to $438.8197, 2 rows) "
        "= $1.7M | 0.8% of holdings" in text
    )
    assert (
        "check by hand: filed 233 days after the trade (deadline 2 business days); mentions Section 16(b)"
        in text
    )
    assert (
        "Footnote: This acquisition was broker initiated without the reporting person's direction"
        in text
    )
    assert len(_lines(text, "Remarks: This Form 4 is being filed late")) == 1
