"""Both sides of a pitcher card must offer the same pitching jobs."""

import json
import math
import re
from collections import defaultdict
from itertools import product
from statistics import mean

import pytest

from stratogen import advanced_ratings as ar
from stratogen import pitcher_usage, ratings
from stratogen.benchmark import benchmark_cases, transcription_cases
from stratogen.lahman import default_db
from tools import pitcher_usage as build


def _printed_roles():
    for case in benchmark_cases():
        if case.card.card_type == "pitcher":
            yield case.stem, case.actual_stats, set(re.findall(
                r"\b(?:starter|relief)\b", " ".join(case.card.header_lines)))
    for case in transcription_cases():
        if not case.official or case.card_type != "pitcher":
            continue
        for side in case.transcription.sides:
            role = json.loads(side.path.read_text(encoding="utf-8"))["ratings"]["role"]
            if "type" in role:
                printed = {role["type"]}
            elif side.is_basic:
                # Null on a basic side means the role has no number.
                printed = set(role)
            else:
                printed = {k for k, n in role.items() if n is not None}
            yield side.path.name, case.actual_stats, printed


def _check_roles(label, stats, printed):
    assert set(ratings.pitcher_header_lines(stats)[1:]) == printed, label
    db = default_db()
    starter = ar.starter_endurance(db, stats)
    relief = ar.relief_endurance(db, stats, starter)
    assert (starter is not None) == ("starter" in printed), label
    assert (relief is not None) == ("relief" in printed), label


def test_roles_on_every_dated_official_pitcher_side():
    """32/32 sides (4 text, 15 basic JSON, 13 advanced JSON) agree.

    Feldman 2009 (3 of 34 relief appearances) and Drysdale 1965 (2 of
    44) straddle the 5% cutoff. Both original sides still agree after
    checking the 1997 league records in tests/test_archival.py.
    """
    rows = list(_printed_roles())
    assert len(rows) >= 32
    for row in rows:
        _check_roles(*row)


@pytest.mark.parametrize("games,starts,roles", [
    (1, 1, ("starter",)),
    (1, 0, ("relief",)),
    (2, 1, ("starter",)),
    (3, 1, ("relief",)),
    (5, 2, ("relief", "starter")),
    (6, 3, ("starter", "relief")),
    (20, 19, ("starter", "relief")),  # exactly 5%
    (21, 20, ("starter",)),
    (33, 31, ("starter", "relief")),  # Astacio 1997
    (44, 42, ("starter",)),           # Drysdale 1965
])
def test_minimum_applies_only_to_secondary_job(games, starts, roles):
    stats = {"year": 2014, "league": "AL", "IP": 10, "GS": starts, "G": games}
    assert ratings.pitcher_roles(stats) == roles
    _check_roles(games, stats, set(roles))


def _official_pitchers():
    for case in transcription_cases():
        side = case.transcription.advanced
        if case.card_type == "pitcher" and case.official and side:
            yield case.actual_stats, json.loads(side.path.read_text(encoding="utf-8"))["ratings"]


def test_endurance_ratings_on_every_official_advanced_side():
    """All 7 starter and 9 relief ratings match. Season means alone missed
    both workhorses and both long relievers in the six newer cards."""
    db = default_db()
    starters = relievers = 0
    for stats, printed in _official_pitchers():
        got = ar.advanced_pitcher_ratings(db, stats["player_id"], stats["year"])
        for key in ("starter", "relief"):
            number = re.search(r"\d+", str(printed["role"].get(key)))
            assert got[key] == (int(number[0]) if number else None), stats["name"]
        starters += got["starter"] is not None
        relievers += got["relief"] is not None
    assert starters >= 7 and relievers >= 9


def test_closer_suffix_predictions():
    """8/8 exact, 2 informative. Cross-predict Mendoza and Gossage
    without imposing the rating cap on the unseen pitcher's score."""
    informative = []
    count = 0
    for stats, printed in _official_pitchers():
        suffix = re.search(r"relief\s*\(\d\)\s*/\s*([N\d])", printed["notes"])
        if not suffix:
            continue
        assert ar.closer_rating(stats) == suffix[1]
        count += 1
        if stats["SV"] > 1:
            informative.append((math.log(stats["SV"]), int(suffix[1])))
    assert count >= 8 and len(informative) >= 2
    for i, (x, y) in enumerate(informative):
        slope = mean(b / a for j, (a, b) in enumerate(informative) if i != j)
        assert ar._round(x * slope) == y


def test_no_match_falls_back_to_season_totals():
    db = default_db()
    stats = db.pitching_season("cuellmi01", 1971)
    assert pitcher_usage.for_season(stats).start_median_outs_x2 == 54
    assert ar.starter_endurance(db, stats) == 9
    for key in ("G", "GS", "IPouts"):
        assert pitcher_usage.for_season(dict(stats, **{key: stats[key] + 1})) is None
    unknown = dict(stats, player_id="unknown")
    assert ar.starter_endurance(db, unknown) == 7
    assert ar.hold_rating("L", unknown) == -3
    assert ar.hold_rating("R", unknown) == 0
    relief = db.pitching_season("mingost01", 1973)
    assert pitcher_usage.for_season(relief).relief_p75_outs == 11
    assert ar.relief_endurance(db, relief, None) == 4
    assert ar.relief_endurance(db, dict(relief, player_id="unknown"), None) == 3


def test_usage_builder_counts_runners_and_appearances(monkeypatch):
    """One double steal and one CS in the same plate appearance. Preserve
    the zero-out outing for the quartile and both starts for the median."""
    columns = ["GAME_ID", "PIT_ID", "PIT_START_FL", "EVENT_OUTS_CT", "PA_NEW_FL",
               "START_BASES_CD", "RUN1_SB_FL", "RUN2_SB_FL", "RUN3_SB_FL",
               "RUN1_CS_FL", "RUN2_CS_FL", "RUN3_CS_FL"]
    rows = [columns,
            ["a", "p", "T", "0", "T", "3", "T", "T", "F", "F", "F", "F"],
            ["a", "p", "T", "1", "F", "6", "F", "F", "F", "F", "F", "T"]]
    for game, started, outs in (("b", "T", 2), ("c", "F", 0), ("d", "F", 1),
                                ("e", "F", 2), ("f", "F", 3)):
        rows.append([game, "p", started, str(outs), "T", "0"] + ["F"] * 6)

    class Sample:
        @staticmethod
        def pitching_season(pid, year):
            return {"G": 6, "GS": 2, "IPouts": 9}

    monkeypatch.setattr(build, "default_db", Sample)
    assert list(build.usage(iter(rows), 2024, {"p": ["id"]})) == [
        ["id", 2024, 6, 2, 9, 3, 2, 2, 1, 1]]
    assert not list(build.usage(iter(rows), 2024, {"p": ["id", "other"]}))
    assert not list(build.usage(iter(rows[:-1]), 2024, {"p": ["id"]}))


def test_hold_refit_with_each_pitcher_held_out():
    """11 pitchers, average absolute error 0.91 vs 2.27 with the fixed
    handedness prior. Refitting all three scales with each player held
    out: 1.18, 3 exact, 8 within one. Choate 2014 is +1 vs printed +5.
    """
    db = default_db()
    scales = (2.5, 5, 10, 15, 20)
    models = list(product(range(1, 6), scales, scales))
    errors = {model: defaultdict(list) for model in models}
    current = defaultdict(list)
    prior = defaultdict(list)
    for stats, printed in _official_pitchers():
        if printed.get("hold") is None:
            continue
        pid = stats["player_id"]
        target = int(printed["hold"])
        throws = db.player_info(pid)["throws"]
        current[pid].append(abs(ar.hold_rating(throws, stats) - target))
        prior[pid].append(abs(ar.hold_rating(throws) - target))
        usage = pitcher_usage.for_season(stats)
        norms = pitcher_usage.steal_norms(stats["year"])
        for m in models:
            errors[m][pid].append(abs(ar._observed_hold(usage, norms, *m) - target))

    assert len(current) >= 11
    held_out = {}
    for pid in current:
        best = min(models, key=lambda m: sum(
            mean(loss) for p, loss in errors[m].items() if p != pid))
        held_out[pid] = errors[best][pid]
    for scores, bound, exact in ((current, 0.91, 6), (held_out, 1.182, 3)):
        assert mean(map(mean, scores.values())) <= bound
        assert mean(map(mean, scores.values())) < mean(map(mean, prior.values()))
        flat = [v for losses in scores.values() for v in losses]
        assert flat.count(0) >= exact
        assert sum(v <= 1 for v in flat) >= 8
