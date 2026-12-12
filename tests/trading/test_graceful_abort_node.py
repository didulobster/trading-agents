"""graceful_abort_node refuses to write an abort artifact for a breach that
did not happen. A run with no budget opted out of the run-level guard, so
reaching the node without a node-budget breach is a wiring bug."""

import asyncio
from datetime import date

import pytest

from app.trading.application.nodes import graceful_abort_node
from tests.trading.states import partial_state


def test_no_budget_and_no_breach_is_named_as_a_wiring_bug():
    state = partial_state(ticker="ACN", as_of_date=date(2026, 12, 1))
    with pytest.raises(RuntimeError, match="guard edge routed here incorrectly"):
        asyncio.run(graceful_abort_node(state))
