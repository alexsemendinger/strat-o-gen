"""Validate new real-card transcriptions before they join the corpus.

Put the JSON file(s) in data/real_cards/transcriptions/ first, then run
from the repository root:

    python3 tools/validate_card.py data/real_cards/transcriptions/som_batter_x_1960_3col.json [...]
    python3 tools/validate_card.py --all          # every file in the corpus

Each card gets one verdict:
  FAIL   structurally invalid: duplicate sides, invalid matchups, percentages
         or tokens, or a grid that isn't exactly 108 chances. Each column
         must cover dice 2-12 and the d20 1-20 with no gaps or overlaps.
  CHECK  valid, but the printed record disagrees with Lahman, the player
         doesn't resolve to a Lahman season, or the card misses the
         benchmark bars the test suite holds it to. Re-check the image; if
         it really is the card, keep it and explain in transcription.notes
         (the suite will then need a documented tolerance in
         tests/test_transcriptions.py TOLERANCES), else drop it.
  PASS   everything agrees.
Exit status 1 if any card FAILs.
"""

import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stratogen import card_json as cj  # noqa: E402
from stratogen import platoon as pl  # noqa: E402
from stratogen.benchmark import (  # noqa: E402
    score_advanced_batter, score_advanced_pitcher, score_batter_card,
    score_pitcher_card, transcription_cases, transcription_sides,
)
from stratogen.lahman import default_db  # noqa: E402
from stratogen.model import BATTER_SIDES, CHANCES_PER_CARD, PITCHER_SIDES  # noqa: E402

# The bars tests/test_transcriptions.py and tests/test_platoon.py apply.
STRICT_HIT = 0.015      # BA (batters) / hits per PA (pitchers)
STRICT_RATE = 0.020     # HR / BB / SO per PA
SIDE_BY_SIDE = {"batter": 0.015, "pitcher": 0.010}
GENERATED_SLACK = 0.002  # generated basic card may trail the real one by this


def _structure(path: Path, *, side=None) -> list[str]:
    """Structural errors for one file, optionally using an already loaded side."""
    if side is None:
        try:
            side = cj._load_side(path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            return [f"unreadable: {exc}"]
    problems = []
    if side.card_id.endswith("_unofficial"):
        problems.append('cardId must not carry "_unofficial" (use "official": false '
                        "and the file name)")
    if not isinstance(side.official, bool):
        problems.append('"official" must be true or false')
    if path.stem.endswith("_unofficial") != (side.official is False):
        problems.append('"official": false and an _unofficial file name go together')
    player = side.player
    if not isinstance(player.get("name"), str) or not player["name"].strip():
        problems.append("player.name must be a nonempty string")
    if player.get("year") is not None and type(player["year"]) is not int:
        problems.append("player.year must be an integer or null")
    if player.get("stint") is not None and not isinstance(player["stint"], str):
        problems.append("player.stint must be a Lahman team ID or null")
    if side.stat_record is not None:
        if not isinstance(side.stat_record, dict) or not isinstance(
                side.stat_record.get("stats", {}), dict):
            problems.append("expected statRecord.stats to be an object")
        else:
            for key, value in cj.stat_record(side).items():
                if key != "year" and not (type(value) is int or
                                          type(value) is float and math.isfinite(value)):
                    problems.append(f"invalid statRecord value for {key}: {value!r}")

    expected = BATTER_SIDES if side.card_type == "batter" else PITCHER_SIDES
    if side.is_basic:
        expected = ("all",)
    if not isinstance(side.grids, list) or not all(isinstance(g, dict) for g in side.grids):
        return problems + ["expected grids to be a list of objects"]
    labels = tuple(g.get("vs") for g in side.grids)
    if len(labels) != len(expected) or not all(label in labels for label in expected):
        problems.append(f"expected grids vs {expected}, got {labels}")
    if not side.is_basic:
        weights = [g.get("percent") for g in side.grids]
        if not all(type(w) in (int, float) and 0 <= w <= 100 for w in weights):
            problems.append(f"each grid percent must be within 0-100, got {weights}")
        elif not math.isclose(sum(weights), 100):
            problems.append(f"grid percentages must sum to 100, got {weights}")
    for i, grid in enumerate(side.grids, 1):
        label = grid.get("vs") or f"grid {i}"
        if (not side.is_basic and side.card_type == "batter"
                and grid.get("power") not in ("N", "W")):
            problems.append(f"{label}: expected power N or W")
        try:
            card = cj._grid_card(side, grid, "?")
        except ValueError as exc:
            problems.append(f"{label}: {exc}")
            continue
        issues = card.validate()
        if issues:
            problems.append(f"{label}: {'; '.join(issues)}")
            continue
        total = sum(card.chances().values())
        if not math.isclose(total, CHANCES_PER_CARD, abs_tol=1e-6):
            problems.append(f"{label}: {total:.2f} chances, not {CHANCES_PER_CARD}")
    return problems


def _checked_cards(files):
    """Read once, including a selected side's counterpart for year and stats.

    Never feed malformed files back into the scorer. A broken file elsewhere
    in the directory must not prevent a verdict for the requested cards.
    """
    selected = set(files)
    grouped, problems = defaultdict(list), {}
    for path in sorted(selected | set(cj.TRANSCRIPTIONS_DIR.glob("*.json"))):
        try:
            side = cj._load_side(path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            if path in selected:
                problems[path] = [f"unreadable: {exc}"]
            continue
        grouped[side.card_id].append(side)
    cards = {}
    for cid, sides in grouped.items():
        if not any(s.path in selected for s in sides):
            continue
        for side in sides:
            issues = _structure(side.path, side=side)
            if issues:
                problems[side.path] = issues
        if any(s.path in problems for s in sides):
            continue
        try:
            cards[cid] = cj.join_sides(sides)[cid]
        except ValueError as exc:
            for side in sides:
                problems[side.path] = [str(exc)]
    return cards, problems


def _record_checks(case) -> list[str]:
    printed = cj.stat_record(case.transcription.basic or case.transcription.advanced)
    if not printed:
        return []
    actual = case.actual_stats
    keys = (("AB", "HR", "SO") if case.card_type == "batter"
            else ("W", "L", "SO", "BB"))
    out = [f"printed {k} {printed[k]} vs Lahman {actual[k]}"
           for k in keys if k in printed and abs(printed[k] - actual[k]) > 2]
    if case.card_type == "pitcher" and "IP" in printed \
            and abs(printed["IP"] - actual["IP"]) > 1.0:
        out.append(f"printed IP {printed['IP']} vs Lahman {actual['IP']}")
    return out


def _score_checks(case, db) -> tuple[list[str], list[str]]:
    """(problems, info lines)."""
    problems, info = [], []
    pitcher = case.card_type == "pitcher"
    scorer = score_pitcher_card if pitcher else score_batter_card
    hit_key = "H_per_PA" if pitcher else "BA"
    for rep, card in case.reps.items():
        err = scorer(card, case.actual_stats, case.league)
        bars = [(hit_key, STRICT_HIT), ("HR", STRICT_RATE), ("BB", STRICT_RATE),
                ("SO", STRICT_RATE)]
        info.append(f"{rep}: " + ", ".join(f"{k} {err[k]:.4f}" for k, _ in bars))
        problems += [f"{rep} {k} error {err[k]:.4f} > {lim}" for k, lim in bars
                     if err[k] > lim]
    adv = case.transcription.advanced
    if adv is not None and case.official:
        info_p = db.player_info(case.actual_stats["player_id"])
        ctx = pl.league_context(case.league, db)
        sides = transcription_sides(case.transcription)
        if pitcher:
            err = score_advanced_pitcher(sides, info_p["throws"], case.actual_stats, ctx)
            keys = ("H_per_PA", "HR", "BB", "SO")
        else:
            err = score_advanced_batter(sides, info_p["bats"], case.actual_stats, ctx)
            keys = ("BA", "HR", "BB", "SO")
        worst = max(err[k] for k in keys)
        info.append("side by side: " + ", ".join(f"{k} {err[k]:.4f}" for k in keys))
        if worst >= SIDE_BY_SIDE[case.card_type]:
            problems.append(f"side-by-side error {worst:.4f} >= "
                            f"{SIDE_BY_SIDE[case.card_type]}")
    if "basic" in case.reps:
        from stratogen.generate import generate_batter_card, generate_pitcher_card
        gen = generate_pitcher_card if pitcher else generate_batter_card
        mine = scorer(gen(case.actual_stats, case.league)[0],
                      case.actual_stats, case.league)
        real = scorer(case.reps["basic"], case.actual_stats, case.league)
        behind = [k for k in real if mine[k] > real[k] + GENERATED_SLACK]
        if behind:
            # Not the card's fault; the generator may need work (or a named
            # trade-off in tests/test_transcriptions.py GENERATED_TRADEOFFS).
            info.append("generated basic card trails this card in: "
                        + ", ".join(f"{k} {mine[k]:.4f} vs {real[k]:.4f}"
                                    for k in behind))
    return problems, info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every corpus file")
    args = ap.parse_args(argv)
    files = (sorted(cj.TRANSCRIPTIONS_DIR.glob("*.json")) if args.all
             else [f.resolve() for f in args.files])
    if not files:
        ap.error("give JSON files or --all")
    outside = [f for f in files if f.parent != cj.TRANSCRIPTIONS_DIR.resolve()]
    if outside:
        ap.error("move the files into data/real_cards/transcriptions/ first: "
                 + ", ".join(map(str, outside)))

    db = default_db()
    cards, structural = _checked_cards(files)
    for f, issues in sorted(structural.items()):
        print(f"FAIL   {f.name}")
        for problem in issues:
            print(f"         {problem}")
    cases = {c.card_id: c for c in transcription_cases(db, cards=cards)}
    selected = set(files)
    for cid, card in sorted(cards.items()):
        names = ", ".join(s.path.name for s in card.sides if s.path in selected)
        case = cases.get(cid)
        if case is None:
            if card.year is None:
                print(f"PASS   {names}  (undated/HOF card: structure only)")
            else:
                print(f"CHECK  {names}")
                stint = f", stint {card.stint}" if card.stint else ""
                print(f"         no Lahman {card.card_type} season for "
                      f"{card.name!r} in {card.year}{stint} (check name, year and team)")
            continue
        problems = _record_checks(case)
        score_problems, info = _score_checks(case, db)
        problems += score_problems
        print(f"{'CHECK' if problems else 'PASS '}  {names}  "
              f"[{case.actual_stats['player_id']} {case.actual_stats['year']}"
              f"{' stint ' + case.transcription.stint if case.transcription.stint else ''}"
              f"{'' if case.official else ', unofficial'}]")
        for p in problems:
            print(f"         ! {p}")
        for line in info:
            print(f"           {line}")
    return 1 if structural else 0


if __name__ == "__main__":
    sys.exit(main())
