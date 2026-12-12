"""Shared SEC access for trading's ports: the client, the ticker → CIK
lookup and JSON fetch. SEC requires a contact User-Agent on every request."""

from __future__ import annotations

import httpx

from app.trading.domain.errors import VendorError

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"


def sec_client(user_agent: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent": user_agent}, timeout=30.0)


async def lookup_cik(client: httpx.AsyncClient, ticker: str) -> int:
    """The SEC's CIK for `ticker`; VendorError when SEC does not list it."""
    tickers = await get_json(client, TICKER_MAP_URL)
    cik = next(
        (e["cik_str"] for e in tickers.values() if e["ticker"].upper() == ticker.upper()),
        None,
    )
    if cik is None:
        raise VendorError(f"{ticker} is not in SEC's ticker map")
    return cik


async def get_json(client: httpx.AsyncClient, url: str) -> dict:
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()
