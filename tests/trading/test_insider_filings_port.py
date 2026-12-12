"""Selecting Form 4s from SEC's filing list, by filed date, point in time.

The fixture follows the submissions API's shape: "recent" holds the newest
filings and an older page holds the rest, both as one list per field. With
`AS_OF` 2026-12-12 the window runs from 2025-12-12 to 2026-12-12, both ends in.
"""

from datetime import date

from app.trading.infrastructure import insider_filings_port as port

AS_OF = date(2026, 12, 12)


def _page(*rows):
    """A filing-list page from (accession, form, filed) rows."""
    return {
        "accessionNumber": [r[0] for r in rows],
        "form": [r[1] for r in rows],
        "filingDate": [r[2] for r in rows],
        "primaryDocument": [f"xslF345X06/{r[0]}.xml" for r in rows],
    }


RECENT = _page(
    ("after", "4", "2026-12-13"),       # filed the day after as_of
    ("on-as-of", "4", "2026-12-12"),
    ("quarterly", "10-Q", "2026-10-28"),
    ("amended", "4/A", "2026-06-01"),
    ("first-day", "4", "2025-12-12"),   # traded months earlier, filed late
    ("too-old", "4", "2025-12-11"),
)
OLDER = _page(
    ("old-in", "4", "2025-11-20"),
    ("old-out", "4", "2025-01-05"),
)
SUBMISSIONS = {
    "filings": {
        "recent": RECENT,
        "files": [
            {"name": "CIK-001.json", "filingFrom": "2024-06-01", "filingTo": "2025-11-30"},
            {"name": "CIK-002.json", "filingFrom": "2008-01-01", "filingTo": "2024-05-31"},
        ],
    },
}


def _accessions(filings):
    return [f.accession for f in filings]


def test_window_keeps_form_4s_filed_on_or_before_as_of_and_within_a_year():
    filings = port.filings_in_window([RECENT], AS_OF)

    assert _accessions(filings) == ["on-as-of", "first-day"]


def test_a_filing_is_found_from_its_filed_date_not_before():
    assert _accessions(port.filings_in_window([RECENT], date(2025, 12, 11))) == ["too-old"]
    assert "first-day" in _accessions(port.filings_in_window([RECENT], date(2025, 12, 12)))


def test_amendments_are_a_separate_form():
    assert _accessions(port.filings_in_window([RECENT], AS_OF, form="4/A")) == ["amended"]


def test_each_filing_keeps_its_filed_date_and_listed_document():
    newest = port.filings_in_window([RECENT], AS_OF)[0]

    assert newest.filed == date(2026, 12, 12)
    assert newest.document == "xslF345X06/on-as-of.xml"


def test_only_older_pages_the_window_reaches_are_needed():
    assert port.older_pages_needed(SUBMISSIONS, port.window_start(AS_OF)) == []
    assert port.older_pages_needed(SUBMISSIONS, port.window_start(date(2026, 6, 1))) == [
        "CIK-001.json"
    ]


def test_a_window_reaching_past_recent_includes_the_older_page_newest_first():
    as_of = date(2026, 6, 1)  # window starts 2025-06-01

    filings = port.filings_in_window([RECENT, OLDER], as_of)

    assert _accessions(filings) == ["first-day", "too-old", "old-in"]
