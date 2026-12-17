"""Measure how well the two printed grids reproduce each hand's stats.

Run python3 tools/split_sweep.py [--start 2024 --end 2025]. The baseline
uses the same player's season totals, with handedness effects and usage
estimated by the league model. This measures reconstruction, not prediction.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stratogen import benchmark, generate, platoon, service, splits
from stratogen.lahman import default_db
from stratogen.model import HIT_CATEGORIES, DOUBLE, TRIPLE, HR, WALK, SO, HBP


def errors(card, context, observed):
    """Absolute errors in expected counts on each player's actual PA."""
    pitcher = card.card_type == "pitcher"
    score = benchmark.advanced_pitcher_rates if pitcher else benchmark.advanced_batter_rates
    totals = Counter()
    for side, line in zip(card.sides, (observed.left, observed.right)):
        rates = score([(side.vs, 1.0, side.card, side.power)], card.hand, context)
        rates["H"] = sum(rates[k] for k in HIT_CATEGORIES)
        actual = line.counts()
        for k in ("H", DOUBLE, TRIPLE, HR, WALK, SO, HBP):
            if k == HBP and pitcher:
                continue
            totals[k] += abs(rates[k] * line.pa - actual[k])
    return totals


def compare(first, last):
    db = default_db()
    for kind in service.KINDS:
        build = (generate.generate_advanced_pitcher_card if kind == "pitcher"
                 else generate.generate_advanced_batter_card)
        n = pa = 0
        before, after = Counter(), Counter()
        for year in range(first, last + 1):
            for (pid, role), observed in splits._season(year).items():
                if role != kind:
                    continue
                cs = service.make_cards(db, pid, year, kind)
                if not cs.matchups:
                    raise ValueError(f"stale data for {pid} {year} {kind}")
                problems = cs.basic.validate() + cs.advanced.validate()
                if problems:
                    raise ValueError((pid, year, kind, problems))
                league = db.season_league(cs.stats)
                ctx = platoon.league_context(league, db, historical=True)
                model, _ = build(cs.stats, league, context=ctx)
                before.update(errors(model, ctx, observed))
                after.update(errors(cs.advanced, ctx, observed))
                n += 1
                pa += observed.pa
        if not n:
            raise ValueError(f"no {kind} splits in range")
        print(f"{kind}: {n:,} valid cards, {pa:,} opportunities")
        print("Absolute error per 1,000 opportunities")
        print("Stat   League model   Historical")
        for k in before:
            print(f"{k:4} {1000 * before[k] / pa:14.3f} {1000 * after[k] / pa:12.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=2024)
    parser.add_argument("--end", type=int, default=2025)
    args = parser.parse_args()
    compare(args.start, args.end)
