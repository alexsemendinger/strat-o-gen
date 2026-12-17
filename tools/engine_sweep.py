"""League-season sweep of the game engine: simulated vs real rates.

Plays average lineups against average pitchers in every AL/NL season
1901-2024 and compares per-27-out rates with the real league (the numbers
behind the README's "Game dynamics" accuracy table). Training seasons are
the years divisible by 4 (62); the other 186 are held out. Engine
constants are fitted on training seasons only and verified on held-out.

    python3 tools/engine_sweep.py                    # both sets, 30000 half-innings
    python3 tools/engine_sweep.py --set train --half-innings 10000
    python3 tools/engine_sweep.py --out sweep.json   # per-season detail
    python3 tools/engine_sweep.py --flat-errors      # 1901-19 with fixed ROE share

Includes a breakdown of simulated double plays and a dead-ball drift
diagnostic. Rerun after any change to card generation or the engine.
Takes a few minutes on a multi-core machine.
"""

import argparse
import json
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STATS = ("R", "SB", "CS", "HBP", "E", "DP", "GIDP", "WP", "PB", "BK", "SF", "SH", "IBB")
ERAS = ((1901, 1919), (1920, 1941), (1942, 1960), (1961, 1976),
        (1977, 1992), (1993, 2009), (2010, 2024))


def seasons(which: str) -> list[tuple[int, str]]:
    from stratogen.lahman import default_db
    db = default_db()
    out = [(y, lg) for y, lg in db.league_seasons()
           if lg in ("AL", "NL") and 1901 <= y <= 2024]
    if which == "train":
        return [s for s in out if s[0] % 4 == 0]
    if which == "test":
        return [s for s in out if s[0] % 4 != 0]
    return out


def run_one(args):
    year, lg, half_innings = args
    from stratogen.game import league_average_rates, league_game_rates
    from stratogen.lahman import default_db
    try:
        real = league_game_rates(year, lg)
    except KeyError:
        return None
    league = default_db().league_batting(year, lg)
    sim = league_average_rates(league, half_innings=half_innings)
    return year, lg, sim, real


def _flat_errors():
    """Worker-only control run. Keep all DPs and fix the mix of errors."""
    from stratogen import game
    game.DEAD_BALL_ROE_SLOPE = 0
    game.league_context.cache_clear()


def summarize(label: str, rows) -> None:
    if not rows:
        return
    print(f"== {label}: {len(rows)} seasons")
    for stat in STATS:
        pairs = [(r[2].get(stat, 0), r[3].get(stat)) for r in rows]
        ratios = [s / t for s, t in pairs if t]
        if not ratios:
            continue
        within = sum(abs(x - 1) <= 0.10 for x in ratios) / len(ratios)
        print(f"   {stat:5s} ratio mean {statistics.mean(ratios):.3f} "
              f"sd {statistics.pstdev(ratios):.3f}  within 10%: {within:.0%}  n={len(ratios)}")
    r = sorted((x[2]["R"] / x[3]["R"], x[0], x[1]) for x in rows)
    print(f"   R range {r[0][0]:.3f} ({r[0][1]} {r[0][2]}) - {r[-1][0]:.3f} "
          f"({r[-1][1]} {r[-1][2]}); within 5%: "
          f"{sum(abs(v - 1) <= 0.05 for v, _y, _l in r) / len(r):.0%}")
    for lo, hi in ERAS:
        era = [v for v, y, _l in r if lo <= y <= hi]
        if len(era) > 1:
            dp = [sim.get("DP", 0) / real["DP"] for y, _, sim, real in rows
                  if lo <= y <= hi and real.get("DP")]
            extra = f", DP {statistics.mean(dp):.3f}" if dp else ""
            print(f"   {lo}-{hi}: R {statistics.mean(era):.3f} "
                  f"(sd {statistics.stdev(era):.3f}){extra}")
    dead = [(y, v - 1) for v, y, _ in r if 1901 <= y <= 1919]
    if len({y for y, _ in dead}) > 1:
        years, residuals = zip(*dead)
        slope, _ = statistics.linear_regression(years, residuals)
        rmse = statistics.mean(d * d for d in residuals) ** .5
        print(f"   Dead-ball R ratio drift {100 * slope:+.3f} percentage points/year, "
              f"RMSE {rmse:.2%} (n={len(dead)})")
    components = ("GIDP", "DP_MAX", "DP_K_CS", "DP_LINE", "DP_FLY")
    print("   Mean plays per 27 outs: " + ", ".join(
        f"{stat} {statistics.mean(r[2].get(stat, 0) for r in rows):.3f}"
        for stat in components))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", choices=("train", "test", "all"), default="all")
    ap.add_argument("--half-innings", type=int, default=30000)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--flat-errors", action="store_true",
                    help="only 1901–19, using the fixed 56%% reach-on-error share")
    args = ap.parse_args(argv)
    todo = [(y, lg, args.half_innings) for y, lg in seasons(args.set)]
    if args.flat_errors:
        print("Control run: 1901–19, fixed 56% reach-on-error share")
        todo = [row for row in todo if row[0] <= 1919]
    with ProcessPoolExecutor(max_workers=args.workers,
                             initializer=_flat_errors if args.flat_errors else None) as pool:
        rows = [r for r in pool.map(run_one, todo, chunksize=2) if r]
    if args.set in ("train", "all"):
        summarize("train", [r for r in rows if r[0] % 4 == 0])
    if args.set in ("test", "all"):
        summarize("held out", [r for r in rows if r[0] % 4 != 0])
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
