"""Builds an insider report from SEC's filing list and each Form 4's XML.

Network calls: the filing list (and the older pages the window reaches), then
one request per Form 4 filed in the window. Amendments (4/A) are not read,
only counted.
"""

from __future__ import annotations

from datetime import date

from app.trading.domain.insider import InsiderReport, build_insider_report
from app.trading.infrastructure.form4_port import fetch_transactions
from app.trading.infrastructure.insider_filings_port import fetch_filing_pages, filings_in_window


async def get_insider_report(ticker: str, as_of: date, user_agent: str) -> InsiderReport:
    cik, pages = await fetch_filing_pages(ticker, user_agent, as_of)
    filings = filings_in_window(pages, as_of)
    amendments = filings_in_window(pages, as_of, form="4/A")
    rows = await fetch_transactions(cik, filings, user_agent)
    return build_insider_report(ticker, as_of, rows, len(amendments))
