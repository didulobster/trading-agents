"""Score the track record against QQQ and print the report (D41, D46, D50).

Free: reads docs/track-record.jsonl and fetches adjusted closes.

    uv run python -m scripts.score_track_record
"""

from datetime import timedelta

from app.trading.domain.scoring import render_report, score
from app.trading.infrastructure.track_record_port import (
    BENCHMARK,
    adjusted_closes,
    read_entries,
)


def main() -> None:
    entries = read_entries()
    if not entries:
        print("The track record is empty.")
        return
    start = min(e.as_of for e in entries) - timedelta(days=10)
    benchmark = adjusted_closes(BENCHMARK, start)
    closes = {t: adjusted_closes(t, start) for t in sorted({e.ticker for e in entries})}
    print(render_report([score(e, closes[e.ticker], benchmark) for e in entries]))


if __name__ == "__main__":
    main()
