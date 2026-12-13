"""Every date a run's state holds, to check none is after its `as_of` (step 4.3).

Walks the whole state rather than a list of known fields, so a source added
later is audited without being named here. Datetimes are skipped: the only
ones in state are the budget's deadline and similar run bookkeeping, which
are not facts about the market.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime

from pydantic import BaseModel


def dates_in(value: object, path: str) -> Iterator[tuple[str, date]]:
    """Each date in `value`, dict keys included, with where it was found."""
    if isinstance(value, datetime):
        return
    if isinstance(value, date):
        yield path, value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from dates_in(getattr(value, name), f"{path}.{name}")
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from dates_in(key, f"{path}[{key}]")
            yield from dates_in(item, f"{path}[{key}]")
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            yield from dates_in(item, f"{path}[{i}]")


# Fields that hold the run's own `as_of`, or a window's start, by construction. Left out of the
# latest-date summary so it shows the latest article, filing or price date;
# `after_as_of` still checks them.
BOUNDARY_FIELDS = ("as_of", "as_of_date", "data_as_of_date", "generated_at", "window_start")


def latest_by_source(state: dict) -> dict[str, date]:
    """The latest market date under each top-level key of the state."""
    latest: dict[str, date] = {}
    for key, value in state.items():
        found = [d for path, d in dates_in(value, key) if not _boundary(path)]
        if found:
            latest[key] = max(found)
    return latest


def _boundary(path: str) -> bool:
    """True when the path's last name, an attribute or a dict key, is one."""
    return re.findall(r"\w+", path)[-1] in BOUNDARY_FIELDS


def after_as_of(state: dict) -> list[tuple[str, date]]:
    """Every date in the state later than its `as_of_date`, with its path."""
    as_of: date = state["as_of_date"]
    return [(path, d) for path, d in dates_in(state, "state") if d > as_of]
