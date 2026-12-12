"""Selecting figures from SEC companyfacts, point in time.

The fixture follows companyfacts' shape for a June fiscal year-end filer:
- 10-K "A24" filed 2024-07-30 reports FY2024, with FY2023 as a comparative.
- 10-K "A25" filed 2025-07-30 reports FY2025, a RESTATED FY2024 comparative,
  and Q4's three months on their own.
- 10-K/A "AMD" filed 2025-09-15 amends FY2025; amendments are ignored.
- 10-Q "Q26" filed 2025-10-29 reports only a newer cover-page share count.
"""

from datetime import date

from app.trading.infrastructure import financial_facts_port as ffp

FY23 = {"start": "2022-07-01", "end": "2023-06-30"}
FY24 = {"start": "2023-07-01", "end": "2024-06-30"}
FY25 = {"start": "2024-07-01", "end": "2025-06-30"}
Q4_25 = {"start": "2025-04-01", "end": "2025-06-30"}

A24 = {"accn": "A24", "form": "10-K", "filed": "2024-07-30", "fy": 2024, "fp": "FY"}
A25 = {"accn": "A25", "form": "10-K", "filed": "2025-07-30", "fy": 2025, "fp": "FY"}
AMD = {"accn": "AMD", "form": "10-K/A", "filed": "2025-09-15", "fy": 2025, "fp": "FY"}
Q26 = {"accn": "Q26", "form": "10-Q", "filed": "2025-10-29", "fy": 2026, "fp": "Q1"}


def _usd(*facts):
    return {"units": {"USD": list(facts)}}


def _fact(period, filing, val):
    return {**period, **filing, "val": val}


def _instant(end, filing, val):
    return {"end": end, **filing, "val": val}


COMPANYFACTS = {
    "cik": 1,
    "entityName": "Tick Corp",
    "facts": {
        "dei": {
            "EntityCommonStockSharesOutstanding": {
                "units": {
                    "shares": [
                        _instant("2024-07-20", A24, 7_400),
                        _instant("2025-07-20", A25, 7_430),
                        _instant("2025-10-20", Q26, 7_440),
                    ]
                }
            },
        },
        "us-gaap": {
            "NetIncomeLoss": _usd(
                _fact(FY23, A24, 70),
                _fact(FY24, A24, 88),
                _fact(FY24, A25, 86),  # restated in the next year's 10-K
                _fact(Q4_25, A25, 27),  # Q4's three months, listed before the year
                _fact(FY25, A25, 101),
                _fact(FY25, AMD, 99),  # an amendment, filed after the 10-K
            ),
            "OperatingIncomeLoss": _usd(_fact(FY24, A24, 109), _fact(FY25, A25, 128)),
            "NetCashProvidedByUsedInOperatingActivities": _usd(
                _fact(FY24, A24, 118),
                _fact(FY25, A25, 136),
            ),
            "PaymentsToAcquirePropertyPlantAndEquipment": _usd(_fact(FY24, A24, 44)),
            "PaymentsToAcquireProductiveAssets": _usd(_fact(FY25, A25, 64)),
            "LongTermDebt": _usd(_instant("2025-06-30", A25, 43)),
            "CashAndCashEquivalentsAtCarryingValue": _usd(
                _instant("2023-06-30", A24, 34),
                _instant("2024-06-30", A24, 18),
                _instant("2025-06-30", A25, 30),
            ),
        },
    },
}

AFTER_BOTH = date(2025, 12, 1)


def test_returns_each_10k_newest_first_with_its_own_fiscal_year():
    years = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)

    assert [(y.accession, y.period_end) for y in years] == [
        ("A25", date(2025, 6, 30)),
        ("A24", date(2024, 6, 30)),
    ]


def test_a_10k_filed_after_as_of_is_invisible():
    years = ffp.annual_facts(COMPANYFACTS, date(2025, 7, 29))

    assert [y.accession for y in years] == ["A24"]


def test_a_year_keeps_its_originally_reported_figure_not_a_later_restatement():
    fy24 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)[1]

    assert fy24.net_income is not None
    assert fy24.net_income.value == 88
    assert fy24.net_income.accession == "A24"


def test_a_quarter_tagged_in_a_10k_is_not_taken_for_the_year():
    fy25 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)[0]

    assert fy25.net_income is not None
    assert fy25.net_income.value == 101


def test_reads_instants_at_the_period_end_not_the_comparative():
    fy24 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)[1]

    assert fy24.cash is not None
    assert fy24.cash.value == 18


def test_falls_back_to_the_next_tag_and_records_which_one_it_used():
    (fy24,) = ffp.annual_facts(COMPANYFACTS, date(2025, 1, 1))
    fy25 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)[0]

    assert fy24.capital_expenditure is not None
    assert fy24.capital_expenditure.tag == "PaymentsToAcquirePropertyPlantAndEquipment"
    assert fy25.capital_expenditure is not None
    assert fy25.capital_expenditure.tag == "PaymentsToAcquireProductiveAssets"
    assert fy25.capital_expenditure.value == 64


def test_a_figure_the_filing_never_tagged_is_none():
    fy24 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)[1]

    assert fy24.total_debt is None


def test_each_year_carries_the_share_count_from_its_own_cover_page():
    fy25, fy24 = ffp.annual_facts(COMPANYFACTS, AFTER_BOTH)

    assert fy25.shares_outstanding is not None
    assert fy24.shares_outstanding is not None
    assert (fy25.shares_outstanding.value, fy24.shares_outstanding.value) == (7_430, 7_400)


def test_keeps_only_the_requested_number_of_years():
    assert [y.accession for y in ffp.annual_facts(COMPANYFACTS, AFTER_BOTH, years=1)] == ["A25"]


def test_a_filer_without_us_gaap_facts_has_no_annual_facts():
    ifrs_only = {"facts": {"ifrs-full": {"ProfitLoss": _usd(_fact(FY25, A25, 1))}}}

    assert ffp.annual_facts(ifrs_only, AFTER_BOTH) == []


def test_latest_shares_takes_the_newest_cover_page_including_a_10q():
    shares = ffp.latest_shares(COMPANYFACTS, AFTER_BOTH, since=date(2025, 7, 30))

    assert shares is not None
    assert (shares.value, shares.accession) == (7_440, "Q26")


def test_latest_shares_is_bounded_at_as_of():
    shares = ffp.latest_shares(COMPANYFACTS, date(2025, 10, 28), since=date(2025, 7, 30))

    assert shares is not None
    assert shares.accession == "A25"


def test_a_cover_count_older_than_since_is_not_used():
    """ACN's last cover count is from 2010; it must not price a 2026 10-K."""
    assert ffp.latest_shares(COMPANYFACTS, AFTER_BOTH, since=date(2025, 11, 1)) is None


# --- tag variants found on live filings (step 1.6) ---------------------------

B25 = {"accn": "B25", "form": "10-K", "filed": "2026-01-23", "fy": 2025, "fp": "FY"}
CAL25 = {"start": "2025-01-01", "end": "2025-12-31"}
Q4_CAL25 = {"start": "2025-10-01", "end": "2025-12-31"}


def _one_10k(us_gaap):
    return {"facts": {"us-gaap": {"OperatingIncomeLoss": _usd(_fact(CAL25, B25, 1)), **us_gaap}}}


def test_debt_reported_in_two_parts_is_summed_and_names_both_tags():
    """NFLX: long-term debt 13,464 plus short-term borrowings 999."""
    facts = _one_10k(
        {
            "LongTermDebtNoncurrent": _usd(_instant("2025-12-31", B25, 13_464)),
            "ShortTermBorrowings": _usd(_instant("2025-12-31", B25, 999)),
        }
    )

    debt = ffp.annual_facts(facts, AFTER_BOTH.replace(year=2026))[0].total_debt

    assert debt is not None
    assert (debt.value, debt.tag) == (14_463, "LongTermDebtNoncurrent+ShortTermBorrowings")


def test_a_single_total_debt_tag_wins_over_the_parts():
    """MSFT: LongTermDebt already includes the current portion."""
    facts = _one_10k(
        {
            "LongTermDebt": _usd(_instant("2025-12-31", B25, 40_294)),
            "LongTermDebtNoncurrent": _usd(_instant("2025-12-31", B25, 31_067)),
            "LongTermDebtCurrent": _usd(_instant("2025-12-31", B25, 9_227)),
        }
    )

    debt = ffp.annual_facts(facts, AFTER_BOTH.replace(year=2026))[0].total_debt

    assert debt is not None
    assert (debt.value, debt.tag) == (40_294, "LongTermDebt")


def test_non_current_debt_alone_is_used_when_no_current_part_is_tagged():
    facts = _one_10k(
        {"LongTermDebtAndCapitalLeaseObligations": _usd(_instant("2025-12-31", B25, 9_999))}
    )

    debt = ffp.annual_facts(facts, AFTER_BOTH.replace(year=2026))[0].total_debt

    assert debt is not None
    assert (debt.value, debt.tag) == (9_999, "LongTermDebtAndCapitalLeaseObligations")


def test_net_income_falls_back_to_profit_loss():
    """AVGO has tagged only ProfitLoss since 2019."""
    facts = _one_10k({"ProfitLoss": _usd(_fact(CAL25, B25, 23_126))})

    ni = ffp.annual_facts(facts, AFTER_BOTH.replace(year=2026))[0].net_income

    assert ni is not None
    assert (ni.value, ni.tag) == (23_126, "ProfitLoss")


def test_shares_fall_back_to_the_years_diluted_average_not_the_quarters():
    """ACN: no cover count, only weighted averages; Q4's is listed first."""
    facts = _one_10k(
        {
            "WeightedAverageNumberOfDilutedSharesOutstanding": {
                "units": {
                    "shares": [
                        _fact(Q4_CAL25, B25, 605),
                        _fact(CAL25, B25, 617),
                    ]
                }
            }
        }
    )

    shares = ffp.annual_facts(facts, AFTER_BOTH.replace(year=2026))[0].shares_outstanding

    assert shares is not None
    assert (shares.value, shares.tag) == (617, "WeightedAverageNumberOfDilutedSharesOutstanding")
