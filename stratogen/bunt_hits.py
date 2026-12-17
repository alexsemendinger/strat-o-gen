"""Observed bunt singles from complete, independently checked batting lines."""

from __future__ import annotations

from functools import lru_cache

from .event_data import DIRECTORY, rows_by_year

FILE = DIRECTORY / "bunting.csv.gz"


@lru_cache(maxsize=6)
def _season(year):
    result = {}
    for row in rows_by_year(FILE).get(year, ()):
        pid, _, *counts = row.decode("ascii").split(",")
        result[pid] = tuple(map(int, counts))
    return result


def for_season(stats: dict) -> int | None:
    """Return a verified count, including zero, or None for unavailable data."""
    if not stats.get("player_id") or not stats.get("year"):
        return None
    row = _season(stats["year"]).get(stats["player_id"])
    if row is None or any(stats.get(key) is None for key in ("AB", "H", "SH")):
        return None
    pa = sum(stats.get(k) or 0 for k in ("AB", "BB", "HBP", "SF", "SH"))
    if row[:4] == (stats["AB"], stats["H"], stats["SH"], pa):
        return row[4]
    return None
