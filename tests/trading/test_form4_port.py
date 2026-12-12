"""Reading Form 4 rows, on real MSFT filings saved as fixtures.

- broker-initiated-buy: Brad Smith, 0000789019-25-000120, filed 8 months late;
  a buy and two sells his broker made without him.
- plan-sale: Amy Hood, two sales under a 10b5-1 plan.
- discretionary-sale: Judson Althoff, one sale outside any plan.
- tax-withholding: Amy Hood, shares withheld for tax (code F).
- director-award: Emma Walmsley, restricted stock units (a derivative row).
- holding-only: Kathleen Hogan, a holding reported with no transaction.
"""

from datetime import date
from pathlib import Path

import pytest

from app.trading.domain.insider import Form4Filing
from app.trading.infrastructure import form4_port as port

FIXTURES = Path(__file__).parent / "fixtures" / "form4"
FILING = Form4Filing("0000789019-26-000232", date(2026, 11, 10), "xslF345X06/form4.xml")


def _rows(name: str, xml: str | None = None):
    return port.parse_form4(xml or (FIXTURES / f"{name}.xml").read_text(), FILING)


def test_a_sale_row_carries_what_the_filing_reports():
    (row,) = _rows("discretionary-sale")

    assert (row.owner, row.role) == ("Althoff Judson", "CEO Microsoft Commercial")
    assert (row.trade_date, row.code, row.derivative) == (date(2026, 6, 1), "S", False)
    assert (row.shares, row.price, row.shares_after) == (15500, 460.988, 110477.434)
    assert row.plan is False
    assert row.footnotes[0].startswith("This transaction was executed in multiple trades")


def test_each_row_carries_its_filing():
    (row,) = _rows("discretionary-sale")

    assert (row.accession, row.filed) == (FILING.accession, FILING.filed)


def test_the_10b5_1_checkbox_marks_plan_sales():
    rows = _rows("plan-sale")

    assert [(r.code, r.plan, r.shares) for r in rows] == [("S", True, 5912), ("S", True, 1393)]
    assert rows[0].footnotes != rows[1].footnotes


def test_a_filing_without_the_checkbox_has_no_plan_answer():
    xml = (FIXTURES / "discretionary-sale.xml").read_text()

    (row,) = _rows("", xml.replace("<aff10b5One>0</aff10b5One>", ""))

    assert row.plan is None


def test_footnotes_and_remarks_explain_a_broker_initiated_late_filing():
    buy, *sells = _rows("broker-initiated-buy")

    assert (buy.code, buy.shares, buy.price) == ("P", 3842, 377.465)
    assert [s.code for s in sells] == ["S", "S"]
    assert buy.footnotes == (
        "This acquisition was broker initiated without the reporting person's "
        "direction, approval, or knowledge.",
    )
    assert buy.remarks is not None
    assert buy.remarks.startswith("This Form 4 is being filed late")


def test_a_filing_without_remarks_has_none():
    (row,) = _rows("tax-withholding")

    assert row.remarks is None
    assert (row.code, row.shares, row.price) == ("F", 4789.714, 392.74)


def test_derivative_rows_are_kept_and_marked():
    (row,) = _rows("director-award")

    assert (row.role, row.code, row.derivative) == ("Director", "A", True)
    assert (row.shares, row.price, row.shares_after) == (145.251, 0, 1107.168)


def test_a_footnote_cited_twice_in_a_row_is_listed_once():
    (row,) = _rows("director-award")

    assert len(row.footnotes) == 2
    assert row.footnotes[0].startswith("Each restricted stock unit")


def test_a_holding_with_no_transaction_gives_no_rows():
    assert _rows("holding-only") == []


def test_a_row_without_a_price_has_none():
    xml = (FIXTURES / "discretionary-sale.xml").read_text()

    (row,) = _rows("", xml.replace("<value>460.988</value>", ""))

    assert row.price is None


def test_joint_filers_are_all_named_with_their_roles():
    xml = (FIXTURES / "discretionary-sale.xml").read_text()
    start, end = (
        xml.index("<reportingOwner>"),
        xml.index("</reportingOwner>") + len("</reportingOwner>"),
    )
    second = (
        xml[start:end]
        .replace("Althoff Judson", "Althoff Family Trust")
        .replace("<isOfficer>1</isOfficer>", "<isOfficer>0</isOfficer>")
        .replace("<isOther>0</isOther>", "<isOther>1</isOther><otherText>Family trust</otherText>")
    )

    (row,) = _rows("", xml[:end] + second + xml[end:])

    assert row.owner == "Althoff Judson / Althoff Family Trust"
    assert row.role == "CEO Microsoft Commercial / Family trust"


def test_the_url_reads_the_raw_xml_not_the_rendered_page():
    assert port.filing_url(789019, FILING) == (
        "https://www.sec.gov/Archives/edgar/data/789019/000078901926000232/form4.xml"
    )


def test_a_filing_missing_a_required_field_names_it():
    """The schema requires the owner's name. Without it the parse failed with
    "sequence item 0: expected str instance, NoneType found"."""
    xml = (FIXTURES / "discretionary-sale.xml").read_text()

    with pytest.raises(ValueError, match="reportingOwnerId/rptOwnerName"):
        _rows("", xml.replace("<rptOwnerName>Althoff Judson</rptOwnerName>", ""))
