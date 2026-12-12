"""Insider step 2.6: print a ticker's insider report as the pipeline will see it.

For checking rows by hand: the pack section, then each Form 4's folder on
SEC's site, where the filing reads as printed. A line's shares, price range,
footnotes and remarks should match its Form 4.

Calls SEC only (the filing list, then each Form 4; sends EDGAR_USER_AGENT).
No LLM. About 150 requests for MSFT, paced under SEC's limit.

    uv run python -m scripts.show_insider_report MSFT --as-of 2026-12-12
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date

from app.shared.config import load_env, require_env

ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/"


async def show(ticker: str, as_of: date, user_agent: str) -> None:
    from app.trading.domain.insider_audit import render_insider
    from app.trading.infrastructure.insider_port import get_insider_report
    from app.trading.infrastructure.sec_client import lookup_cik, sec_client

    report = await get_insider_report(ticker, as_of, user_agent)
    async with sec_client(user_agent) as client:
        cik = await lookup_cik(client, ticker)
    print(render_insider(report))
    print("\nForm 4s on SEC's site:")
    for accession in dict.fromkeys(t.first.accession for t in report.trades):
        print(f"  {accession}: {ARCHIVE_URL.format(cik=cik, folder=accession.replace('-', ''))}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print a ticker's insider report and its Form 4 links."
    )
    parser.add_argument("ticker")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    load_env()
    asyncio.run(show(args.ticker.upper(), args.as_of, require_env("EDGAR_USER_AGENT")))


if __name__ == "__main__":
    main()
