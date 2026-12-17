"""Observed handedness splits for the advanced card.

The bundled Retrosheet extract contains complete player-seasons only.
Check totals against the active Lahman release again at use time. A
team stint, edited season or missing file must not inherit unrelated
full-season splits. The league model remains the fallback.
"""
from __future__ import annotations

import gzip
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .model import HR, DOUBLE, TRIPLE, SINGLE, WALK, SO, HBP
from .simulate import effective_pa

FILE = Path(__file__).resolve().parents[1] / "data" / "retrosheet" / "splits.csv.gz"
ATTRIBUTION = ('The information used here was obtained free of charge from and is '
               'copyrighted by Retrosheet. Interested parties may contact '
               'Retrosheet at "www.retrosheet.org".')
MIN_PA = 50


class Line(NamedTuple):
    pa: int
    singles: int
    doubles: int
    triples: int
    hr: int
    walks: int
    so: int
    hbp: int

    @property
    def hits(self):
        return self.singles + self.doubles + self.triples + self.hr

    def counts(self):
        return {SINGLE: self.singles, DOUBLE: self.doubles, TRIPLE: self.triples,
                HR: self.hr, WALK: self.walks, SO: self.so, HBP: self.hbp,
                "H": self.hits}


class Splits(NamedTuple):
    left: Line
    right: Line
    tbf: int | None = None

    @property
    def pa(self):
        return self.left.pa + self.right.pa

    @property
    def share(self):
        return round(100 * self.left.pa / self.pa) / 100

    def matches(self, stats: dict, kind: str) -> bool:
        counts = self.left.counts(), self.right.counts()
        keys = ["H", HR, SO, HBP]
        if kind == "batter":
            keys.extend([DOUBLE, TRIPLE])
            if self.pa != effective_pa(stats):
                return False
        elif self.tbf is not None and self.tbf != stats["TBF"]:
            return False
        elif "SH" not in stats["missing"]:
            if self.pa != stats["TBF"] - stats["IBB"] - stats["SH"]:
                return False
        elif not (0 < self.pa <= stats["TBF"] - stats["IBB"]):
            return False
        return (self.left.walks + self.right.walks == stats["BB"] - stats["IBB"]
                and all(counts[0][k] + counts[1][k] == stats[k] for k in keys))

    def pitching_line(self, stats: dict) -> dict:
        """Fill the gaps in a verified season without modifying Lahman."""
        out = stats.copy()
        out[DOUBLE] = self.left.doubles + self.right.doubles
        out[TRIPLE] = self.left.triples + self.right.triples
        if "SH" in stats["missing"]:
            out["SH"] = stats["TBF"] - stats["IBB"] - self.pa
            out["missing"] = [k for k in stats["missing"] if k != "SH"]
            out.pop("pitching_stints", None)
        return out

    def rates(self, totals: dict, modeled: dict, strength: float) -> dict:
        """Keep each season total even after rounding the printed shares.

        Preserve the observed difference in rates between hands. For a small
        side, shrink the *difference* from the model by its sample size
        (both sides get the same weight to preserve the weighted mean).
        Narrow further only when a grid would overflow.
        """
        weight = min(1.0, min(self.left.pa, self.right.pa) / MIN_PA) * strength
        result = {"L": {}, "R": {}}
        left, right = self.left.counts(), self.right.counts()
        s = self.share
        for k, rate in totals.items():
            delta = left[k] / self.left.pa - right[k] / self.right.pa
            # A zero observed HR side remains a zero even when rounding
            # the weights would otherwise move part of a homer across.
            if not left[k]:
                delta = -rate / (1 - s)
            elif not right[k]:
                delta = rate / s
            delta = max(-rate / (1 - s), min(rate / s, delta))
            for hand, offset in (("L", 1 - s), ("R", -s)):
                observed = max(0.0, rate + offset * delta)
                result[hand][k] = modeled[hand][k] * (1 - weight) + observed * weight
        return result


@lru_cache(maxsize=1)
def _by_year():
    # Store compact bytes, expanding only the few years being used.
    if not FILE.is_file():
        return {}
    years = {}
    with gzip.open(FILE, "rb") as fh:
        next(fh)
        for row in fh:
            year = int(row.split(b",", 2)[1])
            years.setdefault(year, []).append(row)
    return years


@lru_cache(maxsize=6)
def _season(year):
    season = {}
    for row in _by_year().get(year, ()):
        pid, _, kind, *fields = row.decode("ascii").strip().split(",")
        if not pid or len(fields) != 17:
            raise ValueError("unexpected Retrosheet split format")
        s = Splits(Line(*map(int, fields[:8])), Line(*map(int, fields[8:16])),
                   int(fields[-1]) if fields[-1] else None)
        if s.pa >= MIN_PA and 0 < s.share < 1:
            season[pid, kind] = s
    return season


def lookup(pid, year, kind):
    return _season(year).get((pid, kind))


def for_season(stats: dict, kind: str) -> Splits | None:
    s = lookup(stats["player_id"], stats["year"], kind)
    return s if s and s.matches(stats, kind) else None


def respect_floors(rates: dict, shares: dict, floors: dict) -> list[str]:
    """Transfer excess across grids before clamping any season totals.

    If the opponent alone supplies too many walks on one side, take
    that many walks out of the other side, down to its own floor. When
    both sides together cannot reach the season line, leave the residual
    to the ordinary single-grid handling (including its warnings).
    """
    moved = []
    for key in floors["L"]:
        for hand, other in (("L", "R"), ("R", "L")):
            deficit = (floors[hand][key] - rates[hand][key]) * shares[hand]
            spare = (rates[other][key] - floors[other][key]) * shares[other]
            change = min(deficit, spare)
            if change > 1e-12:
                rates[hand][key] += change / shares[hand]
                rates[other][key] -= change / shares[other]
                moved.append(key)
    return moved


def balance_batter_hits(rates, shares, floors):
    """Protect the season hit total when individual hit types clamp.

    The opponent's unavoidable triples may need to come out of singles
    or doubles on the *other* grid. Move enough of those over before
    each grid is fitted separately. Never use home runs to pay for it.
    """
    moved = respect_floors(rates, shares, floors)
    for hand, donor in (("L", "R"), ("R", "L")):
        def surplus(h, cat):
            return (rates[h][cat] - floors[h][cat]) * shares[h]

        kinds = (SINGLE, DOUBLE, TRIPLE)
        need = -sum(surplus(hand, k) for k in kinds)
        spare = sum(surplus(donor, k) for k in kinds)
        remaining = min(need, spare)
        for k in kinds:
            change = min(remaining, surplus(donor, k))
            if change > 1e-12:
                rates[hand][k] += change / shares[hand]
                rates[donor][k] -= change / shares[donor]
                remaining -= change
                if k not in moved:
                    moved.append(k)
    return moved


def whole_hbp(rates: dict, shares: dict, overall: float, pa: int) -> dict:
    """Choose indivisible HBP chances close to each side while keeping
    the season within half an event or the unavoidable rounding error."""
    target = overall * 216
    flat = round(target)
    left, right = (rates[h][HBP] * 216 for h in "LR")
    a, b = shares["L"], shares["R"]
    candidates = [(flat, flat)]
    for x in range(max(0, int(left) - 1), int(left) + 3):
        for y in range(max(0, int(right) - 1), int(right) + 3):
            candidates.append((x, y))

    def error(pair):
        x, y = pair
        miss = abs(a * x + b * y - target)
        return (max(0, miss - 108 / pa), a * (x - left)**2 + b * (y - right)**2)

    x, y = min(candidates, key=error)
    return {"L": x, "R": y}
