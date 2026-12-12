"""Partial trading states for node tests."""

from typing import cast

from app.trading.domain.trading_state import TradingState


def partial_state(**fields) -> TradingState:
    """A state holding only the keys the node under test reads.

    TradingState requires `ticker` and `as_of_date`; most nodes read neither.
    """
    return cast(TradingState, fields)
