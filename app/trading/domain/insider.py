"""Insider trades, from the Form 4s an issuer's insiders file with the SEC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Form4Filing:
    """One entry of the issuer's SEC filing list. `document` is the filing's
    primary document as listed, e.g. "xslF345X06/form4.xml"."""

    accession: str
    filed: date
    document: str


@dataclass(frozen=True)
class InsiderTransaction:
    """One transaction row of a Form 4, as reported.

    `plan` is the filing's 10b5-1 checkbox: None when the filing predates it.
    `price` is None when the row gives none; `shares_after` is what the owner
    holds afterwards in the same form of ownership. `footnotes` are the row's
    own; `remarks` are the filing's, e.g. why it was filed late."""

    accession: str
    filed: date
    owner: str
    role: str
    trade_date: date
    code: str
    derivative: bool
    shares: float
    price: float | None
    shares_after: float | None
    plan: bool | None
    footnotes: tuple[str, ...]
    remarks: str | None
