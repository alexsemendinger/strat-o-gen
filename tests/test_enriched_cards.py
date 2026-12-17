"""Check independent ratings, event data and annotated file round trips."""

import csv
import gzip
import json
from statistics import mean

import pytest

from stratogen import card_json, card_text, catching, generate, service
from stratogen.lahman import default_db
from stratogen.model import OUT
from tools.catcher_usage import HEADER, catchers
from tools.check_ratings import read_sample, strategy_comparison


def test_throwing_extract_is_independently_reconciled():
    db = default_db()
    keys = set()
    with gzip.open(catching.FILE, "rt", encoding="ascii") as f:
        rows = csv.reader(f)
        assert next(rows) == HEADER
        for pid, y, *counts in rows:
            key = pid, int(y)
            assert key not in keys
            keys.add(key)
            e, sb, cs, throws = map(int, counts)
            line = db.fielding_by_position(*key)["C"]
            assert (e, sb, cs) == (line["E"], line["SB"], line["CS"])
            assert 0 <= throws <= e
    assert len(keys) == 6465
    assert catching.throwing_rate(db, "posadjo01", 2003) == .05
    assert catching.throwing_rate(db, "ramoswi01", 2010) is None


def test_errors_on_all_throws_and_later_fielders_count():
    fields = ["POS2_FLD_ID"] + [f"ERR{i}{f}_CD" for i in (1, 2, 3)
                              for f in ("_FLD", "")]
    fields.extend(f"RUN{i}_{k}_FL" for k in ("SB", "CS") for i in (1, 2, 3))
    plays = [fields, ["abc", "3", "F", "2", "T", "0", "N"] + ["F"]*6,
             ["abc", "2", "F", "0", "N", "2", "T", "T", "F", "F", "F", "F", "F"]]

    class DB:
        @staticmethod
        def fielding_by_position(pid, year):
            return {"C": {"E": 3, "SB": 1, "CS": 0}}

    assert list(catchers(DB, iter(plays), 2025, {"abc": ["p"]})) == [("p", 2025, 3, 1, 0, 2)]
    assert not list(catchers(DB, iter(plays), 2025, {"abc": ["p", "q"]}))


def test_bunting_throwing_and_passed_balls_on_bundled_holdout():
    # This bundled subset includes only 40 of the 192 withheld players,
    # four of the 33 catchers. See the full comparison in data/evidence.
    per_rating = strategy_comparison(read_sample())
    for key, n, matches in [("bunting", 40, 36), ("passed_ball", 4, 4), ("throwing", 4, 1)]:
        prior, current = zip(*per_rating[key])
        assert len(current) == n
        assert current.count(0) >= matches
        assert mean(current) < mean(prior)


def test_advanced_grounder_mix_preserves_league_double_play_budget():
    league = default_db().league_batting(2024, "AL")
    profile = {"gb_a": .7}
    b = generate.advanced_grounders(profile, league, "batter")
    p = generate.advanced_grounders(profile, league, "pitcher")
    assert sum(b.values()) == pytest.approx(1)
    assert sum(p.values()) == pytest.approx(1)
    assert b["C"] > 0 and p["A"] > 0
    bat = generate.average_batter_chances(league)[OUT] * .55
    pit = generate.average_pitcher_chances(league)[OUT] * .26
    assert bat * b["A"] + pit * p["A"] == pytest.approx(bat * .7)


@pytest.mark.parametrize("pid,year", [("judgeaa01", 2024), ("drysddo01", 1965)])
def test_advanced_annotations_round_trip_without_changing_chances(tmp_path, pid, year):
    cs = service.make_cards(default_db(), pid, year)
    card = cs.advanced
    assert any(side.card.markers for side in card.sides)
    assert bool(card.stealing_detail) == (cs.kind == "batter")
    printed = card_text.parse_advanced_card(card_text.render_advanced_card(card))
    assert card.stealing_detail == printed.stealing_detail
    data = cs.advanced_data()
    path = tmp_path / f"som_{data['cardId']}_6col.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded, = card_json.load_transcriptions(tmp_path).values()
    assert data["ratings"].get("stealingDetail") == card.stealing_detail
    assert "som-estimate" in cs.advanced_html() and "som-estimate" not in cs.basic_html()
    assert "som-details" in service.card_document(cs)
    for left, right, (_, read) in zip(card.sides, printed.sides, card_json.platoon_cards(loaded)):
        assert left.card.markers == right.card.markers == read.markers
        assert left.card.chances() == right.card.chances() == read.chances()
        assert list(left.card.iter_splits()) == list(read.iter_splits())
