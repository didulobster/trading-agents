"""Step 3.6's free check: the pipeline's ATR(14) and buy proposal against an
independent Wilder ATR and the plan's size table. Prices only, no model call.

    uv run python -m scripts.trader_atr_check
"""

import asyncio
from datetime import date

from app.shared.config import load_env

load_env()
from app.trading.application.technical_indicators import compute_indicators  # noqa: E402
from app.trading.domain.proposal import Side, propose  # noqa: E402
from app.trading.domain.technical_report import TechnicalReport  # noqa: E402
from app.trading.infrastructure.price_data_port import get_price_history  # noqa: E402

AS_OF = date(2026, 12, 12)
TABLE = {"MSFT": 0.10, "AVGO": 0.091, "ACN": 0.10, "NFLX": 0.10, "ASML": 0.10, "FIG": 0.069}


def wilder_atr(df, length=14):
    """Textbook Wilder ATR, a plain loop sharing no code with pandas_ta."""
    h, lo, c = df["High"].tolist(), df["Low"].tolist(), df["Close"].tolist()
    tr = [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, len(c))]
    atr = sum(tr[:length]) / length
    for x in tr[length:]:
        atr = (atr * (length - 1) + x) / length
    return atr


async def main():
    for t, expected in TABLE.items():
        df, source, dropped = await get_price_history(t, AS_OF)
        ind = compute_indicators(df)
        report = TechnicalReport(
            ticker=t,
            as_of_date=df.index[-1].date(),
            data_source=source,
            bars_used=len(df),
            bars_dropped_invalid=dropped,
            indicators=ind,
            interpretation="",
        )
        p = propose(Side.BUY, report)
        ref = wilder_atr(df)
        ok_atr = abs(ind.atr_14 - ref) < 1e-6
        ok_size = round(p.size, 3) == expected
        print(
            f"{t:5} {source:8} last bar {df.index[-1].date()} bars {len(df)} close {ind.last_close:8.2f} "
            f"ATR {ind.atr_14:7.4f} ref {ref:7.4f} diff {ind.atr_14 - ref:+.1e} {'OK' if ok_atr else 'MISMATCH'} | "
            f"stop {p.stop:8.2f} ({(p.entry - p.stop) / p.entry:6.2%}) size {p.size:6.2%} table {expected:.1%} "
            f"{'OK' if ok_size else 'MISMATCH'}"
        )


asyncio.run(main())
