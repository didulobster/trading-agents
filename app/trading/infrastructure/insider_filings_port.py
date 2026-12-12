"""The Form 4s filed in the 12 months up to `as_of`, from SEC's filing list.

`fetch_filing_pages` is the only network call. The filing list keeps about a
year or 1,000 filings in "recent" and the rest in older pages, each listed
with the date range it covers; only the pages the window reaches are fetched.
Both kinds of page hold the same columns, one list per field.

Inclusion goes by the FILED date, never the trade date: a Form 4 filed late
stays invisible until it was public (D15).
"""

from __future__ import annotations

from datetime import date, timedelta

from app.trading.domain.insider import Form4Filing
from app.trading.infrastructure.sec_client import get_json, lookup_cik, sec_client

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
OLDER_PAGE_URL = "https://data.sec.gov/submissions/{name}"
WINDOW = timedelta(days=365)


def window_start(as_of: date) -> date:
    """The first filed date in the window; both ends are included."""
    return as_of - WINDOW


async def fetch_filing_pages(ticker: str, user_agent: str, as_of: date) -> tuple[int, list[dict]]:
    """The issuer's CIK and the filing-list pages the window reaches."""
    async with sec_client(user_agent) as client:
        cik = await lookup_cik(client, ticker)
        submissions = await get_json(client, SUBMISSIONS_URL.format(cik=str(cik).zfill(10)))
        pages = [submissions["filings"]["recent"]]
        for name in older_pages_needed(submissions, window_start(as_of)):
            pages.append(await get_json(client, OLDER_PAGE_URL.format(name=name)))
    return cik, pages


def older_pages_needed(submissions: dict, since: date) -> list[str]:
    """Names of the older pages holding any filing on or after `since`."""
    return [
        page["name"]
        for page in submissions["filings"]["files"]
        if date.fromisoformat(page["filingTo"]) >= since
    ]


def filings_in_window(pages: list[dict], as_of: date, form: str = "4") -> list[Form4Filing]:
    """Filings of exactly `form` filed in the window, newest first. A 4/A is
    a different form, so asking for "4" leaves amendments out."""
    since = window_start(as_of)
    found = [
        Form4Filing(page["accessionNumber"][i], filed, page["primaryDocument"][i])
        for page in pages
        for i, filed in enumerate(map(date.fromisoformat, page["filingDate"]))
        if page["form"][i] == form and since <= filed <= as_of
    ]
    return sorted(found, key=lambda f: f.filed, reverse=True)
