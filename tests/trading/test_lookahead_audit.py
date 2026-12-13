"""Step 4.3: the checkpoint audit finds any date after `as_of`, wherever it sits."""

from datetime import UTC, date, datetime

from app.trading.application.lookahead_audit import after_as_of, dates_in, latest_by_source
from app.trading.domain.budget import RunBudget
from app.trading.domain.financial_facts import Fact
from app.trading.domain.price_point import PricePoint

AS_OF = date(2026, 6, 12)
LATER = date(2026, 6, 15)


def _point(traded: date) -> PricePoint:
    return PricePoint(requested=traded, traded=traded, close=1.0, source="stub")


def _state(**parts) -> dict:
    return {
        "ticker": "MSFT",
        "as_of_date": AS_OF,
        # A deadline after as_of is run bookkeeping, not a market fact.
        "budget": RunBudget(max_usd=0.6, deadline_utc=datetime(2026, 12, 13, tzinfo=UTC)),
        **parts,
    }


def test_a_state_with_nothing_after_as_of_passes():
    state = _state(
        valuation_report={"price": _point(AS_OF), "years": {date(2025, 6, 30): _point(AS_OF)}}
    )
    assert after_as_of(state) == []


def test_a_date_after_as_of_is_found_in_a_nested_model():
    fact = Fact(tag="Shares", value=1.0, accession="a", filed=LATER)
    state = _state(valuation_report={"shares": fact})
    assert after_as_of(state) == [("state[valuation_report][shares].filed", LATER)]


def test_a_date_after_as_of_is_found_in_a_list_and_as_a_dict_key():
    state = _state(news_digest=[{"published": AS_OF}, {"published": LATER}])
    state["valuation_report"] = {"year_prices": {LATER: None}}
    paths = [path for path, _ in after_as_of(state)]
    assert paths == [
        "state[news_digest][1][published]",
        f"state[valuation_report][year_prices][{LATER}]",
    ]


def test_datetimes_are_not_audited():
    assert list(dates_in(datetime(2030, 1, 1, tzinfo=UTC), "x")) == []


def test_the_summary_shows_market_dates_not_the_runs_own_as_of():
    state = _state(
        insider_report={"as_of": AS_OF, "filed": date(2026, 5, 1)},
        technical_report={"as_of_date": AS_OF},
        news_digest={"window_start": date(2026, 5, 29), "items": []},
    )
    assert latest_by_source(state) == {"insider_report": date(2026, 5, 1)}


def test_a_boundary_field_after_as_of_is_still_caught():
    state = _state(technical_report={"as_of_date": LATER})
    assert after_as_of(state) == [("state[technical_report][as_of_date]", LATER)]
