"""Step 2.5: the insider report as pack text, every trade traceable to its Form 4."""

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
        "12.3% of holding | filed 2026-06-02, 0000000000-26-000001"
    ) in _text([_row()]).splitlines()


def test_the_text_opens_with_ticker_date_and_headline():
    lines = _text([_row(), _row(code="F")]).splitlines()

    assert lines[0] == "INSIDER TRADES: MSFT as of 2026-12-12"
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


def test_a_filings_remarks_appear_once_even_for_plan_sales():
    rows = [
        _row(plan=True, remarks="10b5-1 plan adopted June 10", trade_date=date(2026, 6, 1)),
        _row(plan=True, remarks="10b5-1 plan adopted June 10", trade_date=date(2026, 5, 1)),
    ]
    assert _lines(_text(rows), "Remarks:") == ["Remarks: 10b5-1 plan adopted June 10"]


def test_unknown_price_and_holding_are_said_not_guessed():
    text = _text([_row(price=None, shares_after=None)])
    assert "| 15,500 @ no price = value unknown | holding before unknown |" in text


def test_a_tiny_share_of_holding_is_not_shown_as_zero():
    assert "| <0.1% of holding |" in _text([_row(shares=30, shares_after=455408.7633)])


def test_every_trade_row_names_its_filed_date_and_accession():
    rows = [
        _row(accession=f"0000000000-26-00000{i}", trade_date=date(2026, 1, i)) for i in range(1, 6)
    ]
    trade_rows = [
        line for line in _text(rows).splitlines() if re.match(r"  \d{4}-\d\d-\d\d \|", line)
    ]

    assert len(trade_rows) == 5
    assert all(
        re.search(r"\| filed \d{4}-\d\d-\d\d, \d{10}-\d\d-\d{6}$", line) for line in trade_rows
    )


def test_without_trades_there_is_no_trade_list_but_gaps_are_shown():
    text = _text([_row(code="A")], amendments=2)

    assert "Trades, newest first" not in text
    assert text.endswith("Gaps:\n- 2 amended Form 4 filing(s) (4/A) not read")


def test_smiths_filing_shows_who_directed_the_trades():
    """D14 exists for this filing: only its footnotes and remarks say the
    broker traded without him."""
    filing = Form4Filing("0000789019-25-000120", date(2025, 12, 12), "xslF345X06/form4.xml")
    rows = parse_form4((FIXTURES / "broker-initiated-buy.xml").read_text(), filing)
    text = render_insider(build_insider_report("MSFT", date(2025, 12, 12), rows, 0))

    assert "3,842 @ $377.465 = $1.5M" in text
    assert (
        "Footnote: This acquisition was broker initiated without the reporting person's direction"
        in text
    )
    assert len(_lines(text, "Remarks: This Form 4 is being filed late")) == 1
