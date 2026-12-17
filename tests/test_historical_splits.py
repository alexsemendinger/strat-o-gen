"""End-to-end checks for historical splits, independent of the fallback model."""

from collections import defaultdict
from statistics import mean

import pytest

from stratogen import platoon, service, splits
from stratogen.benchmark import (
    advanced_sides, score_advanced_batter, score_advanced_pitcher,
    transcription_cases, transcription_sides,
)
from stratogen.lahman import default_db
from stratogen.model import HR, HBP, WALK, SO, DOUBLE, TRIPLE, SINGLE

db = default_db()


def test_historical_cards_against_printed_matchups():
    """On matching printed cards, measure share error once per player
    and check all outcome rates against the same reference population.
    Share MAE 0.9145 points for 19 batters, 1.1667 for 12 pitchers.
    Power matches 48/52. Combs 1930 vs R, Rizzuto 1949 vs L, Virdon
    1959 vs L and 1963 vs R all print N where the model gives W."""
    misses = defaultdict(list)
    labels = []
    for case in transcription_cases(db):
        if not case.official or not case.transcription.advanced:
            continue
        s, kind = case.actual_stats, case.card_type
        observed = splits.for_season(s, kind)
        if observed is None:
            continue
        cs = service.make_cards(db, s["player_id"], s["year"], kind)
        ctx = platoon.league_context(case.league, db, historical=True)
        assert cs.matchups and not cs.advanced.validate()
        generated = advanced_sides(cs.advanced)
        printed = transcription_sides(case.transcription)
        assert generated[0][1] == observed.share
        if kind == "batter":
            pred = platoon.batter_lhp_share(cs.hand, observed.pa, ctx, s.get("start_rate"))
            score = score_advanced_batter
            keys = ("BA", "H_per_PA", HR, TRIPLE, DOUBLE, SINGLE, WALK, SO, HBP)
            labels.extend(g[3] == p[3] for g, p in zip(generated, printed))
        else:
            pred = platoon.pitcher_lhb_share(
                cs.hand, ctx, platoon.relief_share(s, ctx.innings_per_start))
            score = score_advanced_pitcher
            keys = ("H_per_PA", HR, WALK, SO)
        misses[kind, s["player_id"]].append(
            (abs(observed.share - printed[0][1]),
             abs(platoon.printed_share(pred) - printed[0][1])))
        ref = score(printed, cs.hand, cs.stats, ctx)
        got = score(generated, cs.hand, cs.stats, ctx)
        for k in keys:
            assert got[k] <= ref[k] + 0.002, (case.card_id, k, got[k], ref[k])

    for kind, n, limit in (("batter", 19, .00915), ("pitcher", 12, .01167)):
        players = [rows for (role, _), rows in misses.items() if role == kind]
        actual, fallback = (mean(mean(r[i] for r in rows) for rows in players)
                            for i in (0, 1))
        assert len(players) >= n
        assert actual <= limit and actual < fallback
    assert sum(labels) >= 48 and mean(labels) >= 48/52


def test_split_normalization_and_rounding():
    # A 100% vs RHP distribution of HR should stay that way when LHP PA
    # round down from 27.4% to 27%. A scarce matchup still gets shrunk.
    for n in (10, 96):
        sample = splits.Splits(splits.Line(n, 0, 0, 0, 0, 0, 0, 0),
                               splits.Line(254, 0, 0, 0, 14, 0, 0, 0))
        total = {HR: 14 / sample.pa}
        sides = sample.rates(total, dict.fromkeys("LR", total), 1)
        assert sides["L"][HR] * sample.share + sides["R"][HR] * (
            1 - sample.share) == pytest.approx(total[HR], abs=1e-12)
        if n >= 50:
            assert sides["L"][HR] == pytest.approx(0)
        else:
            assert 0 < sides["L"][HR] < total[HR]


def test_matchup_floors_transfer_exactly_when_possible():
    rates = {"L": {SO: .01}, "R": {SO: .25}}
    shares = {"L": .25, "R": .75}
    moved = splits.respect_floors(rates, shares, {"L": {SO: .1}, "R": {SO: .12}})
    assert moved == [SO]
    assert rates["L"][SO] == pytest.approx(.1)
    assert rates["R"][SO] == pytest.approx(.22)


@pytest.mark.parametrize("pid,year,hr", [("mcgwima01", 2001, 29), ("maldoma01", 2024, 4)])
def test_singles_floor_cannot_erase_advanced_homers(pid, year, hr):
    card = service.make_cards(db, pid, year, "batter")
    assert card.matchups
    assert ("Home runs", str(hr), str(hr)) in card.honesty["advanced"]
    assert any("hit total runs high" in w for w in card.advanced_warnings + card.warnings)


def test_matchups_visible_in_saved_files():
    card = service.make_cards(db, "judgeaa01", 2024)
    left, right = card.card_data()["matchups"]
    assert (left["vs"], left["pa"], right["vs"], right["pa"]) == ("LHP", 175, "RHP", 508)
    assert ["Home runs", "16", "16"] in left["rows"]
    assert ["Home runs", "42", "42"] in right["rows"]
    doc = service.card_document(card)
    assert "Retrosheet" in doc and "vs LHP · 175 PA" in doc
    assert "Retrosheet" in card.advanced_data()["transcription"]["notes"]


def test_observed_bunts_replace_estimate_on_both_sides():
    card = service.make_cards(db, "sturdto01", 1961)
    assert card.denominator == 673  # 688 BF minus 6 IBB and 9 sacrifices
    assert [m["pa"] for m in card.matchups] == [288, 385]
    assert "vs LHB · 288 BF" in service.card_document(card)


def test_stint_and_incomplete_seasons_do_not_borrow_full_splits():
    early = db.pitching_season("sturdto01", 1961)
    assert splits.for_season(dict(early, TBF=710), "pitcher") is None
    stint = db.pitching_season("sabatcc01", 2008, "MIL")
    assert splits.for_season(stint, "pitcher") is None
    stats = db.batting_season("judgeaa01", 2024)
    assert splits.for_season(dict(stats, SO=stats["SO"] + 1), "batter") is None
    for pid, year in (("gaedeed01", 1951), ("duffyhu01", 1894)):
        card = service.make_cards(db, pid, year)
        assert not card.matchups and "estimated" in card.advanced_explainer()
        assert not card.advanced.validate()


@pytest.mark.parametrize("pid,year,doubles,triples", [
    ("helliri01", 2001, 68, 10), ("lylesjo01", 2023, 48, 2),
    ("kellemi03", 2024, 38, 11), ("wilsost02", 2024, 7, 0),
])
def test_pitcher_extra_base_hits_are_observed(pid, year, doubles, triples):
    """Season H and HR stay intact when recovering the 2B and 3B allowed.
    Before the event data, the league mix gave Helling about 50 doubles
    and Keller just three triples."""
    cs = service.make_cards(db, pid, year, "pitcher")
    for label, expected in (("Doubles allowed", doubles), ("Triples allowed", triples)):
        assert (label, str(expected), str(expected)) in cs.honesty["advanced"]
        stat = label.split()[0]
        assert sum(int(row[1]) for m in cs.matchups for row in m["rows"]
                   if row[0] == stat) == expected
    for label, actual, implied in cs.honesty["advanced"]:
        if label in ("Hits allowed", "Home runs allowed"):
            assert actual == implied


@pytest.mark.parametrize("pid,year,stat", [
    ("marreel01", 2005, "Hits"), ("gallojo01", 2017, "Hits"),
    ("arraelu01", 2024, "Hit by pitch"), ("deerro01", 1996, "Home runs"),
])
def test_tight_hit_budgets_and_hbp_rounding(pid, year, stat):
    """Marrero and Gallo exhaust the singles on one grid. Arraez needs
    a different integer HBP pair. Even scaling both grids to capacity
    should preserve Deer's four homers."""
    cs = service.make_cards(db, pid, year, "batter")
    assert not cs.advanced.validate()
    rows = {name: (value, card) for name, value, card in cs.honesty["advanced"]}
    assert rows[stat][0] == rows[stat][1]
