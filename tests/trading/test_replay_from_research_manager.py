"""The replay that tries the Research Manager's prompt on a saved run: it
starts from the state right after the debate closed, so everything the
Research Manager reads is the source run's, and nothing it or a later node
wrote exists yet."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from scripts.replay_from_research_manager import after_debate, seed

NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)


def _snap(next_, **values):
    return SimpleNamespace(next=next_, values=values)


def test_the_state_right_after_the_debate_closed_is_picked():
    history = [  # newest first, as LangGraph lists it
        _snap((), research="r", proposal="p"),
        _snap(("trader",), research="r"),
        _snap(("research_manager",), debate_turns=["t"]),
        _snap(("debate_close",), debate_turns=["t"]),
    ]
    assert after_debate(history) == {"debate_turns": ["t"]}


def test_a_run_that_never_closed_its_debate_has_nothing_to_replay():
    assert after_debate([_snap(("bull_turn",))]) is None


def test_the_seed_is_the_source_state_with_a_fresh_budget():
    """The source's deadline passed long ago; inherited, it aborts the replay."""
    values = {"ticker": "NFLX", "debate_turns": ["t"], "budget": "old"}
    seeded = seed(values, NOW)

    assert seeded["ticker"] == "NFLX" and seeded["debate_turns"] == ["t"]
    assert seeded["budget"].max_usd == 0.60
    assert seeded["budget"].deadline_utc == NOW + timedelta(minutes=30)
    assert values["budget"] == "old"  # the source's own state is not touched
