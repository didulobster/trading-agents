from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict


class PricePoint(BaseModel):
    """The closing price used for one requested date, as it printed that day:
    not adjusted for later splits or dividends, so it multiplies with the
    share count a filing reported at the time.

    `traded` is the trading day the close is from: the requested date, or the
    last trading day before it when the market was closed."""

    model_config = ConfigDict(frozen=True)

    requested: date
    traded: date
    close: float
    source: str
