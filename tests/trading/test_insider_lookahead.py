"""Step 2.4: an insider run sees no Form 4 filed after its as_of date.

Brad Smith's broker bought MSFT for him on 2025-04-23; the Form 4 was filed
on 2025-12-12. Until that day the market could not know of the buy, so a run
on 2025-12-11 must not see it, and a run on 2025-12-12 must.

The fakes answer like SEC does "now": the filing list holds every filing,
including ones from after as_of, and the archive serves any filing asked for.
Only the network is faked; the window, the URL and the parser are real.
"""

import asyncio
from datetime import date
from pathlib import Path

import httpx

from app.trading.domain.insider import TradeKind
from app.trading.infrastructure import form4_port, insider_port

FIXTURES = Path(__file__).parent / "fixtures" / "form4"
CIK = 789019
SMITH = "0000789019-25-000120"
SMITH_FILED = date(2025, 12, 12)
DAY_BEFORE = date(2025, 12, 11)

# (accession, form, filed, fixture)
FILINGS = [
    ("0000789019-26-000232", "4", "2026-11-10", "plan-sale"),  # long after both runs
    ("0000789019-25-000121", "4/A", "2025-12-12", None),
    (SMITH, "4", "2025-12-12", "broker-initiated-buy"),
]
ARCHIVE = {
    f"https://www.sec.gov/Archives/edgar/data/{CIK}/{acc.replace('-', '')}/form4.xml": fixture
    for acc, _, _, fixture in FILINGS
    if fixture
}


def _run(monkeypatch, as_of):
    """The report for as_of, and the archive URLs it fetched."""
    fetched = []

    async def fake_pages(ticker, user_agent, as_of):
        page = {
            "accessionNumber": [f[0] for f in FILINGS],
            "form": [f[1] for f in FILINGS],
            "filingDate": [f[2] for f in FILINGS],
            "primaryDocument": ["xslF345X06/form4.xml"] * len(FILINGS),
        }
        return CIK, [page]

    def archive(request):
        fetched.append(str(request.url))
        return httpx.Response(200, text=(FIXTURES / f"{ARCHIVE[str(request.url)]}.xml").read_text())

    monkeypatch.setattr(insider_port, "fetch_filing_pages", fake_pages)
    monkeypatch.setattr(form4_port, "REQUEST_GAP_S", 0)
    monkeypatch.setattr(
        form4_port,
        "sec_client",
        lambda ua: httpx.AsyncClient(transport=httpx.MockTransport(archive)),
    )
    report = asyncio.run(insider_port.get_insider_report("MSFT", as_of, user_agent="test"))
    return report, fetched


def test_the_day_before_the_filing_the_buy_is_invisible(monkeypatch):
    report, fetched = _run(monkeypatch, DAY_BEFORE)

    assert fetched == []
    assert report.trades == [] and report.other_transactions == 0
    assert report.gaps == []


def test_on_the_filing_day_the_buy_and_its_sales_are_seen(monkeypatch):
    report, fetched = _run(monkeypatch, SMITH_FILED)

    assert len(fetched) == 1 and "000078901925000120" in fetched[0]
    assert [(t.first_date, t.last_date, t.kind) for t in report.trades] == [
        (date(2025, 4, 30), date(2025, 5, 5), TradeKind.UNDIRECTED_SELL),
        (date(2025, 4, 23), date(2025, 4, 23), TradeKind.UNDIRECTED_BUY),
    ]
    assert {r.accession for t in report.trades for r in t.rows} == {SMITH}
    assert report.gaps == [
        "2 trade(s) to check by hand: filed over 2 business days after the trade or mention Section 16(b); marked on their lines",
        "1 amended Form 4 filing(s) (4/A) not read",
    ]


def test_nothing_in_the_report_was_filed_after_as_of(monkeypatch):
    for as_of in (DAY_BEFORE, SMITH_FILED):
        report, _ = _run(monkeypatch, as_of)
        assert all(r.filed <= as_of for t in report.trades for r in t.rows)
