"""Step 1.5: the audit trail text and the check-sheet CSV.

Same hand-worked company as test_valuation.py, three years: FCF 100,
operating income 200, net income 160, debt 300, cash 100 (USD millions),
100M shares. Current price 20; past years 25 (FY2024) and 30 (FY2023).
"""

import re
from datetime import date

import pytest

import scripts.build_valuation_check_sheet as sheet
from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.price_point import PricePoint
from app.trading.domain.valuation import build_valuation_report
from app.trading.domain.valuation_audit import render_valuation

M = 1e6
AS_OF = date(2025, 12, 1)


def _fact(value, tag="Tag", accn="A", filed=date(2025, 7, 30)):
    return Fact(tag=tag, value=value, accession=accn, filed=filed)


def _year(fy, ni=160 * M):
    filed = date(fy, 7, 30)
    f = lambda v, tag: None if v is None else _fact(v, tag, f"A{fy}", filed)  # noqa: E731
    return AnnualFacts(
        accession=f"A{fy}",
        filed=filed,
        period_end=date(fy, 6, 30),
        operating_cash_flow=f(150 * M, "NetCashProvidedByUsedInOperatingActivities"),
        capital_expenditure=f(50 * M, "PaymentsToAcquirePropertyPlantAndEquipment"),
        operating_income=f(200 * M, "OperatingIncomeLoss"),
        net_income=f(ni, "NetIncomeLoss"),
        total_debt=f(300 * M, "LongTermDebt"),
        cash=f(100 * M, "CashAndCashEquivalentsAtCarryingValue"),
        shares_outstanding=f(100 * M, "EntityCommonStockSharesOutstanding"),
    )


def _price(day, close):
    return PricePoint(requested=day, traded=day, close=close, source="yfinance")


def _report(years):
    return build_valuation_report(
        "TICK",
        AS_OF,
        years,
        price=_price(AS_OF, 20),
        shares=_fact(100 * M, "EntityCommonStockSharesOutstanding", "Q26", date(2025, 10, 29)),
        year_prices={
            date(2024, 6, 30): _price(date(2024, 12, 1), 25),
            date(2023, 6, 30): _price(date(2023, 12, 1), 30),
        },
    )


REPORT = _report([_year(2025), _year(2024), _year(2023)])


# --- audit trail text --------------------------------------------------------


def test_every_input_names_its_tag_filing_and_filed_date():
    text = render_valuation(REPORT)

    assert "Operating income: $200M (OperatingIncomeLoss, A2025, filed 2025-07-30)" in text
    assert "Cash: $100M (CashAndCashEquivalentsAtCarryingValue, A2025, filed 2025-07-30)" in text
    assert (
        "Shares outstanding: 100,000,000 (EntityCommonStockSharesOutstanding, Q26, filed 2025-10-29)"
        in text
    )


def test_every_price_names_its_trading_day_and_source():
    text = render_valuation(REPORT)

    assert "Price: $20.00 close on 2025-12-01 (yfinance)" in text
    assert (
        "Past years, each priced 124 days after its 10-K was filed, as today is after the latest:"
        in text
    )
    assert "FY ending 2024-06-30 (price $25.00 close on 2024-12-01 (yfinance))" in text


def test_multiples_show_current_median_and_band():
    text = render_valuation(REPORT)

    assert "FCF yield: 5.00% | 3.67% | CHEAP" in text
    assert "P/E: 12.5x | 17.2x | CHEAP" in text
    assert "Band against its own history: CHEAP" in text


def test_a_multiple_that_is_not_meaningful_shows_nm_and_the_gap_says_why():
    text = render_valuation(_report([_year(2025, ni=-5 * M), _year(2024), _year(2023)]))

    assert "P/E: n/m | 17.2x | no band" in text
    assert "- current (FY ending 2025-06-30) P/E: net income is zero or negative" in text


def test_no_10k_renders_the_gap_instead_of_figures():
    text = render_valuation(_report([]))

    assert "Band against its own history: none (insufficient data)" in text
    assert "- no US-GAAP 10-K filed on or before as_of" in text
    assert "Latest 10-K" not in text


# --- check sheet -------------------------------------------------------------


def _evaluate(rows: list[list[str]], cell: str) -> float:
    """Evaluate a cell the way a spreadsheet would, for the plain arithmetic
    formulas the sheet uses (cell references and + - * /)."""
    match = re.fullmatch(r"([A-Z]+)(\d+)", cell)
    assert match, cell
    col, line = match.groups()
    index = sum((ord(c) - 64) * 26**i for i, c in enumerate(reversed(col))) - 1
    raw = rows[int(line) - 1][index]
    if not raw.startswith("="):
        return float(raw)
    expression = re.sub(r"[A-Z]+\d+", lambda m: f"({_evaluate(rows, m.group())})", raw[1:])
    assert re.fullmatch(r"[\d.()+\-*/e ]+", expression), expression
    return eval(expression)  # noqa: S307 -- digits and arithmetic only, checked above


def _cell(rows, line, column):
    return f"{sheet._letter(sheet.COLUMNS.index(column))}{line}"


@pytest.mark.parametrize("line", [2, 3, 4])
@pytest.mark.parametrize(
    "formula, reported",
    [
        ("fcf_yield", "report_fcf_yield"),
        ("ev_ebit", "report_ev_ebit"),
        ("pe", "report_pe"),
    ],
)
def test_each_formula_reproduces_the_reports_multiple(line, formula, reported):
    rows = sheet.check_sheet_rows(REPORT)

    assert _evaluate(rows, _cell(rows, line, formula)) == pytest.approx(
        float(rows[line - 1][sheet.COLUMNS.index(reported)])
    )


def test_rows_are_current_then_past_years_with_their_own_price_and_shares():
    rows = sheet.check_sheet_rows(REPORT)
    col = {name: i for i, name in enumerate(sheet.COLUMNS)}

    assert [r[col["row"]] for r in rows[1:4]] == ["current", "past", "past"]
    assert [r[col["price_date"]] for r in rows[1:4]] == ["2025-12-01", "2024-12-01", "2023-12-01"]
    assert [r[col["shares_accession"]] for r in rows[1:4]] == ["Q26", "A2024", "A2023"]


def test_formulas_point_at_their_own_row():
    rows = sheet.check_sheet_rows(REPORT)

    assert rows[2][sheet.COLUMNS.index("market_cap")] == "=F3*G3"


def test_the_sheet_ends_with_medians_bands_and_gaps():
    rows = sheet.check_sheet_rows(_report([_year(2025, ni=-5 * M), _year(2024), _year(2023)]))

    assert ["overall band", "", "CHEAP"] in rows
    assert ["current (FY ending 2025-06-30) P/E: net income is zero or negative"] in rows


@pytest.mark.parametrize(
    "index, letters", [(0, "A"), (25, "Z"), (26, "AA"), (27, "AB"), (701, "ZZ"), (702, "AAA")]
)
def test_column_letters(index, letters):
    assert sheet._letter(index) == letters
