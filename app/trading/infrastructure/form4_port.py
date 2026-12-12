"""Form 4 transactions: fetch each filing's XML and read its rows.

`fetch_transactions` is the only network call, one request per filing, paced
under SEC's limit of 10 a second. `parse_form4` is pure. Every row is kept,
derivative or not; which rows count as insider trades is the domain's call.
"""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from datetime import date

from app.trading.domain.insider import Form4Filing, InsiderTransaction
from app.trading.infrastructure.sec_client import sec_client

FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{name}"
REQUEST_GAP_S = 0.12

ROWS = (("nonDerivativeTransaction", False), ("derivativeTransaction", True))
SHARES_AFTER = "postTransactionAmounts/sharesOwnedFollowingTransaction/value"


async def fetch_transactions(
    cik: int, filings: list[Form4Filing], user_agent: str
) -> list[InsiderTransaction]:
    """Every transaction row of `filings`, in their order."""
    rows: list[InsiderTransaction] = []
    async with sec_client(user_agent) as client:
        for filing in filings:
            resp = await client.get(filing_url(cik, filing))
            resp.raise_for_status()
            rows.extend(parse_form4(resp.text, filing))
            await asyncio.sleep(REQUEST_GAP_S)
    return rows


def filing_url(cik: int, filing: Form4Filing) -> str:
    """The raw XML; the listed document sits under a stylesheet folder that
    renders it as HTML."""
    return FILING_URL.format(
        cik=cik,
        folder=filing.accession.replace("-", ""),
        name=filing.document.rsplit("/", 1)[-1],
    )


def parse_form4(xml: str, filing: Form4Filing) -> list[InsiderTransaction]:
    root = ET.fromstring(xml)
    owners = root.findall("reportingOwner")
    owner = " / ".join(_text(o, "reportingOwnerId/rptOwnerName") for o in owners)
    role = " / ".join(_role(_find(o, "reportingOwnerRelationship")) for o in owners)
    footnotes = {f.attrib["id"]: (f.text or "").strip() for f in root.iter("footnote")}
    checkbox = root.findtext("aff10b5One")
    plan = None if checkbox is None else _flag(checkbox)
    remarks = (root.findtext("remarks") or "").strip() or None
    unchanged = tuple(
        (_text(h, "securityTitle/value"), _ownership(h), _number(h.findtext(SHARES_AFTER)))
        for h in root.iter("nonDerivativeHolding")
    )
    return [
        InsiderTransaction(
            accession=filing.accession,
            filed=filing.filed,
            owner=owner,
            role=role,
            trade_date=date.fromisoformat(_text(row, "transactionDate/value")),
            code=_text(row, "transactionCoding/transactionCode"),
            derivative=derivative,
            acquired=_text(row, "transactionAmounts/transactionAcquiredDisposedCode/value") == "A",
            security=_text(row, "securityTitle/value"),
            ownership=_ownership(row),
            shares=float(_text(row, "transactionAmounts/transactionShares/value")),
            price=_number(row.findtext("transactionAmounts/transactionPricePerShare/value")),
            shares_after=_number(row.findtext(SHARES_AFTER)),
            unchanged_holdings=unchanged,
            plan=plan,
            footnotes=tuple(footnotes[i] for i in _footnote_ids(row)),
            remarks=remarks,
        )
        for tag, derivative in ROWS
        for row in root.iter(tag)
    ]


def _ownership(row: ET.Element) -> str:
    """ "direct", or the indirect holding's name as filed, e.g. "By Family Trust",
    with the ids of footnotes on it: filers name several trusts "See Footnote"
    and tell them apart only by the footnote, e.g. "See Footnote (F19)"."""
    if _text(row, "ownershipNature/directOrIndirectOwnership/value") == "D":
        return "direct"
    nature = row.find("ownershipNature/natureOfOwnership")
    if nature is None:
        return "indirect"
    name = (nature.findtext("value") or "indirect").strip()
    ids = [f.attrib["id"] for f in nature.iter("footnoteId")]
    return f"{name} ({', '.join(ids)})" if ids else name


def _role(relationship: ET.Element) -> str:
    """Director, the officer title as filed, 10% owner, or the filer's own
    words for "other"; all that apply."""
    parts = []
    if _flag(relationship.findtext("isDirector")):
        parts.append("Director")
    if _flag(relationship.findtext("isOfficer")):
        parts.append(relationship.findtext("officerTitle") or "Officer")
    if _flag(relationship.findtext("isTenPercentOwner")):
        parts.append("10% owner")
    if _flag(relationship.findtext("isOther")):
        parts.append(relationship.findtext("otherText") or "Other")
    return ", ".join(parts)


def _flag(text: str | None) -> bool:
    return (text or "").strip().lower() in ("1", "true")


def _number(text: str | None) -> float | None:
    return None if text is None else float(text)


def _footnote_ids(row: ET.Element) -> list[str]:
    """The row's footnote ids, in order, each once."""
    return list(dict.fromkeys(f.attrib["id"] for f in row.iter("footnoteId")))


def _find(element: ET.Element, path: str) -> ET.Element:
    """An element the Form 4 schema requires."""
    found = element.find(path)
    if found is None:
        raise ValueError(f"Form 4 is missing required {path}")
    return found


def _text(element: ET.Element, path: str) -> str:
    """The text of a field the Form 4 schema requires."""
    text = element.findtext(path)
    if text is None:
        raise ValueError(f"Form 4 is missing required {path}")
    return text
