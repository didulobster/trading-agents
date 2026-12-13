import os

# Best-effort only, and deliberately placed above the langgraph imports:
# langgraph.checkpoint.serde._msgpack freezes STRICT_MSGPACK_ENABLED into a
# module-level constant at import time, so setting this afterwards does
# nothing. Even here it wins the race only if this module is imported before
# anything else pulls in langgraph — graph.py's `from langgraph.graph import
# ...` triggers the same constant. To make strict mode hold process-wide,
# export LANGGRAPH_STRICT_MSGPACK=true in the environment before Python starts.
#
# This flag is NOT what protects this checkpointer. It only changes the default
# for serializers built without an explicit allowlist; build_serde() passes
# allowed_msgpack_modules directly, which enforces the list either way.
os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")

from contextlib import asynccontextmanager  # noqa: E402

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # noqa: E402
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer  # noqa: E402
from psycopg import AsyncConnection  # noqa: E402
from psycopg.rows import DictRow, dict_row  # noqa: E402
from psycopg_pool import AsyncConnectionPool  # noqa: E402

from app.shared.config import require_env  # noqa: E402


# Read at call time, not import time: this module is imported by the graph
# builder, and an import-time read would make every test that never opens a
# checkpointer depend on the variable being set.
def _db_uri() -> str:
    """Unset, this used to be None, and `AsyncConnectionPool(conninfo=None)`
    fails several frames away with nothing naming the variable."""
    return require_env("TRADING_CHECKPOINT_DB_URI")


# dict_row is what AsyncPostgresSaver expects of its connections. It sets
# the factory per cursor anyway, so this states it rather than changes it.
connection_kwargs = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}

# Every custom domain type that lands in TradingState needs an entry here;
# add one whenever a new type joins the state.
ALLOWED_MSGPACK_MODULES = [
    ("app.trading.domain.decision_memo", "Verdict"),
    ("app.trading.domain.decision_memo", "DecisionMemo"),
    ("app.trading.domain.decision_memo", "EvidenceQuality"),
    ("app.trading.domain.decision_memo", "ResearchManagerPayload"),
    ("app.trading.domain.proposal", "Ruling"),
    ("app.trading.domain.proposal", "Side"),
    ("app.trading.domain.proposal", "TransactionProposal"),
    ("app.trading.domain.fundamentals_report", "FundamentalsReport"),
    ("app.trading.domain.technical_report", "TechnicalReport"),
    ("app.trading.domain.technical_report", "TechnicalIndicators"),
    ("app.trading.domain.news_digest", "NewsItem"),
    ("app.trading.domain.news_digest", "NewsDigest"),
    ("app.trading.domain.news_digest", "SentimentSummary"),
    # Phase 5. Three entries for one channel because DebateTurn nests
    # DebateTurnPayload nests DebateClaim, and an unregistered type fails on
    # DESERIALIZATION ONLY — a live run stays green and the resume goes red,
    # which is the worst possible place to discover a missing line.
    ("app.trading.domain.debate", "DebateClaim"),
    ("app.trading.domain.debate", "DebateTurnPayload"),
    ("app.trading.domain.debate", "DebateTurn"),
    # Phase 6. Three entries, same reason as the debate ones above: RiskTurn
    # nests RiskTurnPayload nests RiskFactor/RiskScore, and a missing entry
    # fails on DESERIALIZATION ONLY. RiskLedgerEntry is deliberately absent —
    # it never enters state (domain/risk.py's docstring on why) — so if it is
    # ever persisted, that line belongs in the same commit as the change that
    # persists it, not here.
    ("app.trading.domain.risk", "RiskFactor"),
    ("app.trading.domain.risk", "RiskScore"),
    ("app.trading.domain.risk", "RiskTurnPayload"),
    ("app.trading.domain.risk", "RiskTurn"),
    # Phase 8. RunTermination is a plain str Enum (same registration need as
    # Verdict above) — RunBudget and CostEvent are BaseModels like every
    # other entry here.
    ("app.trading.domain.budget", "RunBudget"),
    ("app.trading.domain.budget", "CostEvent"),
    ("app.trading.domain.budget", "RunTermination"),
    # Valuation step 1.7. ValuationReport nests Multiple, AnnualFacts, Fact
    # and PricePoint; the two enums need entries like Verdict does.
    ("app.trading.domain.valuation", "ValuationReport"),
    ("app.trading.domain.valuation", "Multiple"),
    ("app.trading.domain.valuation", "MultipleName"),
    ("app.trading.domain.valuation", "ValuationBand"),
    ("app.trading.domain.financial_facts", "AnnualFacts"),
    ("app.trading.domain.financial_facts", "Fact"),
    ("app.trading.domain.price_point", "PricePoint"),
    # Insider step 2.7. InsiderReport nests InsiderTrade and InsiderTransaction;
    # TradeKind is an enum like ValuationBand.
    ("app.trading.domain.insider", "InsiderReport"),
    ("app.trading.domain.insider", "InsiderTrade"),
    ("app.trading.domain.insider", "InsiderTransaction"),
    ("app.trading.domain.insider", "TradeKind"),
]


def build_serde() -> JsonPlusSerializer:
    """The serializer this checkpointer actually uses.

    Exposed so tests exercise the real configuration instead of constructing
    their own equivalent — a test that builds its own JsonPlusSerializer would
    keep passing even if this module stopped passing the allowlist, which is
    precisely the regression worth catching.
    """
    return JsonPlusSerializer(allowed_msgpack_modules=ALLOWED_MSGPACK_MODULES)


@asynccontextmanager
async def build_checkpointer():
    async with AsyncConnectionPool(
        conninfo=_db_uri(),
        connection_class=AsyncConnection[DictRow],
        max_size=10,
        kwargs=connection_kwargs,
        open=False,
    ) as pool:
        await pool.open()
        checkpointer = AsyncPostgresSaver(pool, serde=build_serde())
        await checkpointer.setup()  # idempotent — creates tables once
        yield checkpointer
