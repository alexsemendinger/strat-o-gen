"""Full catcher seasons cross-checked against the bundled fielding data."""
from __future__ import annotations

import gzip
from functools import lru_cache

from .event_data import DIRECTORY

FILE = DIRECTORY / "catching.csv.gz"


@lru_cache(maxsize=1)
def _records():
    if not FILE.is_file():
        return {}
    records = {}
    with gzip.open(FILE, "rt", encoding="ascii") as stream:
        next(stream)
        for row in stream:
            pid, year, *counts = row.split(",")
            records[pid, int(year)] = tuple(map(int, counts))
    return records


def throwing_rate(db, player_id: str, year: int) -> float | None:
    """Throwing errors per steal attempt. All throws count, not just steals.

    Require enough opportunities that one additional throwing error cannot
    move the estimate by half the entire 1-20 scale.
    """
    row = _records().get((player_id, year))
    if row is None:
        return None
    line = db.fielding_by_position(player_id, year).get("C")
    if not line or row[:3] != (line.get("E"), line.get("SB"), line.get("CS")):
        return None
    attempts = row[1] + row[2]
    return row[3] / attempts if attempts >= 15 else None
