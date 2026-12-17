"""Per-appearance pitching evidence from the offline Retrosheet extract."""

from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from .event_data import DIRECTORY, rows_by_year

FILE = DIRECTORY / "pitching.csv.gz"


class Usage(NamedTuple):
    games: int
    starts: int
    outs: int
    start_median_outs_x2: int
    relief_p75_outs: int
    sb: int
    cs: int
    runners: int


@lru_cache(maxsize=6)
def _season(year):
    lines = {}
    for row in rows_by_year(FILE).get(year, ()):
        pid, _, *counts = row.decode("ascii").split(",")
        lines[pid] = Usage(*map(int, counts))
    return lines


def for_season(stats: dict) -> Usage | None:
    """Only use evidence matching the full pitching record on this card."""
    if not stats.get("player_id") or "IPouts" not in stats:
        return None
    data = _season(stats["year"]).get(stats["player_id"])
    if data and data[:3] == (stats.get("G"), stats.get("GS"), stats["IPouts"]):
        return data
    return None


@lru_cache(maxsize=None)
def steal_norms(year):
    """Steal success probability and attempts per PA with runners aboard.

    Use the same pool of verified pitchers for both, across AL and NL.
    """
    lines = _season(year).values()
    steals = sum(row.sb for row in lines)
    caught = sum(row.cs for row in lines)
    runners = sum(row.runners for row in lines)
    if steals and caught and runners:
        return steals / (steals + caught), (steals + caught) / runners
    return None
