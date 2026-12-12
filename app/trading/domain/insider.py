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
