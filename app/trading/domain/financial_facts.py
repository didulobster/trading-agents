from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict


class Fact(BaseModel):
    """One reported figure, with where it came from: the XBRL tag it was
    read under and the filing that reported it."""

    model_config = ConfigDict(frozen=True)

    tag: str
    value: float
    accession: str
    filed: date


class AnnualFacts(BaseModel):
    """One 10-K's own fiscal year, as originally reported in that 10-K.

    A field is None when none of its tags appears in the filing for that
    period. Restatements in later filings are deliberately not applied:
    every year, current and past, is valued on its figures as first
    reported, priced the same number of days after its 10-K was filed."""

    model_config = ConfigDict(frozen=True)

    accession: str
    filed: date
    period_end: date
    operating_cash_flow: Fact | None
    capital_expenditure: Fact | None
    operating_income: Fact | None
    net_income: Fact | None
    total_debt: Fact | None
    cash: Fact | None
    shares_outstanding: Fact | None
