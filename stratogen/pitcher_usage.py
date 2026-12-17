"""Per-appearance pitching evidence from the offline Retrosheet extract."""

from __future__ import annotations

import gzip
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple


FILE = Path(__file__).resolve().parents[1] / "data" / "retrosheet" / "pitching.csv.gz"


class Usage(NamedTuple):
    games: int
    starts: int
    outs: int
    start_median_outs_x2: int
    relief_p75_outs: int
    sb: int
    cs: int
    runners: int


@lru_cache(maxsize=1)
def _by_year():
    """Keep rows compact and unpack only the seasons in use."""
    years = {}
    if FILE.is_file():
        with gzip.open(FILE, "rb") as fh:
            next(fh)
            for row in fh:
                year = int(row.split(b",", 2)[1])
                years.setdefault(year, []).append(row)
    return years


@lru_cache(maxsize=6)
def _season(year):
    lines = {}
    for row in _by_year().get(year, ()):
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
