"""Step 3.1: the transaction proposal and the manager's ruling, pure. Figures in
comments are worked out by hand (decisions D29-D33, D36, D37)."""

from datetime import date

import pytest

from app.trading.domain.proposal import (
    Ruling,
    Side,
    TransactionProposal,
    apply_ruling,
    combine_rulings,
    propose,
    render_proposal,
)
from app.trading.domain.technical_report import TechnicalIndicators, TechnicalReport


def _technical(close: float = 439.91, atr: float | None = 15.93) -> TechnicalReport:
    return TechnicalReport(
        ticker="MSFT",
        as_of_date=date(2026, 12, 12),
        data_source="yfinance",
        bars_used=250,
        bars_dropped_invalid=0,
        indicators=TechnicalIndicators(last_close=close, atr_14=atr),
        interpretation="",
    )


def test_a_buy_is_sized_to_risk_one_percent_capped_at_ten():
    # MSFT 2026-12-12: stop 439.91 - 2 x 15.93 = 408.05, 7.24% below the entry;
    # 1% / 7.24% = 13.8% of the portfolio, capped at 10%.
    proposal = propose(Side.BUY, _technical())
    assert proposal.side is Side.BUY
    assert proposal.entry == 439.91
    assert proposal.stop == pytest.approx(408.05)
    assert proposal.size == 0.10
    assert proposal.horizon_months == 3
    assert proposal.gaps == []


def test_a_volatile_buy_is_sized_below_the_cap():
    # FIG 2026-12-12: stop 15.58 - 2 x 1.13 = 13.32, 14.51% below; 1% / 14.51% = 6.89%.
    proposal = propose(Side.BUY, _technical(close=15.58, atr=1.13))
    assert proposal.stop == pytest.approx(13.32)
    assert proposal.size == pytest.approx(0.01 / (2.26 / 15.58))
    assert proposal.size == pytest.approx(0.0689, abs=1e-4)


@pytest.mark.parametrize(
    "technical, why",
    [
        (None, "no technical report"),
        (_technical(atr=None), "too little price history for an ATR(14)"),
        (_technical(close=10, atr=5), "a stop 2 x ATR(14) below the entry is at or below zero"),
    ],
)
def test_a_buy_that_cannot_be_sized_is_no_trade_with_a_gap(technical, why):
    proposal = propose(Side.BUY, technical)
    assert (proposal.chosen, proposal.side, proposal.size) == (Side.BUY, Side.NO_TRADE, None)
    assert proposal.gaps == [f"proposal: the buy cannot be sized: {why}"]


@pytest.mark.parametrize("side", [Side.SELL, Side.NO_TRADE])
def test_a_sell_or_no_trade_has_no_numbers(side):
    proposal = propose(side, _technical())
    assert proposal == TransactionProposal(chosen=side, side=side)


def test_approve_keeps_the_proposal():
    buy = propose(Side.BUY, _technical())
    assert apply_ruling(buy, Ruling.APPROVE) == buy


def test_halve_halves_a_buys_size_and_keeps_its_stop():
    buy = propose(Side.BUY, _technical())
    halved = apply_ruling(buy, Ruling.HALVE)
    assert (halved.side, halved.size, halved.stop) == (Side.BUY, 0.05, buy.stop)


def test_reject_turns_any_proposal_into_no_trade():
    for chosen in (Side.BUY, Side.SELL):
        rejected = apply_ruling(propose(chosen, _technical()), Ruling.REJECT)
        assert (rejected.side, rejected.size, rejected.chosen) == (Side.NO_TRADE, None, chosen)


def test_halving_a_sell_leaves_it_a_sell():
    sell = propose(Side.SELL, None)
    assert apply_ruling(sell, Ruling.HALVE) == sell


@pytest.mark.parametrize(
    "rulings, combined",
    [
        ([Ruling.APPROVE] * 5, Ruling.APPROVE),
        ([Ruling.HALVE] * 3 + [Ruling.APPROVE] * 2, Ruling.HALVE),
        ([Ruling.REJECT] * 3 + [Ruling.HALVE, Ruling.APPROVE], Ruling.REJECT),
        ([Ruling.APPROVE] * 2 + [Ruling.HALVE] * 2 + [Ruling.REJECT], None),
        ([Ruling.APPROVE] * 2 + [Ruling.REJECT] * 2, None),  # 4 survived: 2 is not a majority
        ([Ruling.HALVE] * 2 + [Ruling.APPROVE], Ruling.HALVE),  # 3 survived: 2 is
        ([], None),
    ],
)
def test_more_than_half_of_the_samples_decide(rulings, combined):
    assert combine_rulings(rulings) is combined


def test_a_sell_is_rendered_without_numbers():
    assert render_proposal(propose(Side.SELL, _technical(), "Margins fall [C:m].")) == (
        "TRADER'S PROPOSAL (computed in code from the trader's chosen side):\n"
        "Side: sell\n"
        "A sell closes any position held; it has no size, stop or horizon yet.\n"
        "Trader's reasons: Margins fall [C:m]."
    )


def test_an_unsized_buy_shows_the_side_chosen_and_why():
    assert render_proposal(propose(Side.BUY, None)) == (
        "TRADER'S PROPOSAL (computed in code from the trader's chosen side):\n"
        "Side: no trade (the trader chose buy)\n"
        "Gap: proposal: the buy cannot be sized: no technical report"
    )


def test_no_proposal_is_rendered_as_none():
    assert render_proposal(None) == "TRADER'S PROPOSAL: none — the trader did not run."
