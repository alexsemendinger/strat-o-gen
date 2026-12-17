"""Fielding ratings calibrated against the ratings printed on real cards.

Single-season fielding stats are noisy and official SOM raters use
scouting judgment, so the bar is: within +/-1 of the official rating
almost everywhere, with a healthy share of exact matches. Clay Kirby is
a known outlier (3 errors in 19 chances in 1975 and a bad 1974, yet the
card reads "2" — either generous official rating or the header digit
isn't a fielding rating; see data/real_cards/README.md).

Ground truth is every range rating printed on a real card: the 14 plain-
text fixtures (GROUND_TRUTH) plus both sides of the dated JSON
transcriptions (JSON_TRUTH, read from data/real_cards/transcriptions/).
The basic and advanced sides of one card sometimes disagree by one (Judge
cf-2/rf-1 vs cf-3/rf-2), so +/-1 is partly noise in the truth itself.
"""

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import pytest

from stratogen import fielding
from stratogen.fielding import (
    peer_league_sets, position_ratings, rate_position, unrecorded_positions,
)
from stratogen.lahman import LahmanDB, default_db

db = default_db()

# (player_id, year, position, official rating from the fixture card)
GROUND_TRUTH = [
    ("mayswi01", 1965, "CF", 1),
    ("bondsba01", 2001, "LF", 2),
    ("cespeyo01", 2016, "LF", 2),
    ("cespeyo01", 2016, "CF", 3),
    ("murraed02", 1977, "1B", 4),
    ("murraed02", 1977, "LF", 4),
    ("cartega01", 1975, "C", 3),
    ("cartega01", 1975, "RF", 3),
    ("cartega01", 1975, "3B", 4),
    ("dawsoan01", 1977, "CF", 3),
    ("dawsoan01", 1977, "LF", 3),
    ("dawsoan01", 1977, "RF", 3),
    ("fostege01", 1971, "CF", 3),
    ("fostege01", 1971, "LF", 3),
    ("fostege01", 1971, "RF", 3),
    ("murphda05", 1976, "C", 3),
    ("seaveto01", 1969, "P", 1),
    ("ryanno01", 1972, "P", 4),
    ("colonba01", 2016, "P", 1),
]
KNOWN_OUTLIERS = [("kirbycl01", 1975, "P", 2)]

TRANSCRIPTIONS = (Path(__file__).resolve().parent.parent
                  / "data" / "real_cards" / "transcriptions")
def _json_cards() -> dict[str, tuple[str, int]]:
    """JSON card stem -> Lahman season, for every official dated card (an
    original printing that a modern printing of the same season supersedes
    is left out: the 1960s originals rated by the rules of their day)."""
    from stratogen.benchmark import transcription_cases
    cases = {c.card_id: c for c in transcription_cases() if c.official}
    return {cid: (c.actual_stats["player_id"], c.actual_stats["year"])
            for cid, c in cases.items()
            if not (cid.endswith("-orig") and cid.removesuffix("-orig") in cases)}


JSON_CARDS = _json_cards()
_POS = {"leftfield": "LF", "lf": "LF", "centerfield": "CF", "cf": "CF",
        "rightfield": "RF", "rf": "RF", "catcher": "C", "c": "C",
        "1st base": "1B", "1b": "1B", "2nd base": "2B", "2b": "2B",
        "3rd base": "3B", "3b": "3B", "shortstop": "SS", "ss": "SS"}


def _json_truth(side: str) -> list[tuple[str, int, str, int]]:
    """Every range rating on one side ('3col' basic / '6col' advanced)."""
    out = []
    for stem, (pid, year) in JSON_CARDS.items():
        path = TRANSCRIPTIONS / f"som_{stem}_{side}.json"
        if not path.exists():
            continue
        ratings = json.loads(path.read_text(encoding="utf-8"))["ratings"]
        for f in ratings.get("fielding") or []:
            out.append((pid, year, _POS[f["pos"].lower()], int(f["rating"])))
        if (ratings.get("pitcherFielding") or "").startswith("pitcher-"):
            out.append((pid, year, "P", int(ratings["pitcherFielding"][-1])))
    return out


JSON_TRUTH = _json_truth("3col")          # basic sides
JSON_ADVANCED_TRUTH = _json_truth("6col")
ALL_BASIC = GROUND_TRUTH + JSON_TRUTH
PITCHER_TRUTH = [t for t in ALL_BASIC if t[2] == "P"]


def _agreement(truth):
    got = [(rate_position(db, pid, year, pos), official)
           for pid, year, pos, official in truth]
    exact = sum(g == o for g, o in got)
    within = sum(g is not None and abs(g - o) <= 1 for g, o in got)
    return exact, within


def _check_ids():
    """The ground-truth IDs must point at the right seasons."""
    for pid, year, pos, _ in GROUND_TRUTH + JSON_TRUTH:
        assert db.fielding_by_position(pid, year), (pid, year)


def test_ground_truth_ids_resolve():
    _check_ids()
    assert len(JSON_TRUTH) >= 61 and len(JSON_ADVANCED_TRUTH) >= 62   # grows


@pytest.mark.parametrize("pid,year,pos,official", GROUND_TRUTH)
def test_rating_within_one_of_official(pid, year, pos, official):
    got = rate_position(db, pid, year, pos)
    assert got is not None
    assert abs(got - official) <= 1, f"{pid} {year} {pos}: got {got}, card says {official}"


def test_calibration_quality_overall():
    """Twelve of the 19 plain-text fixture ratings match exactly."""
    exact = sum(1 for pid, year, pos, official in GROUND_TRUTH
                if rate_position(db, pid, year, pos) == official)
    assert exact >= 12, f"only {exact}/{len(GROUND_TRUTH)} exact"


@pytest.mark.parametrize("ratings,minimum_exact,minimum_close", [
    (JSON_TRUTH, 31, 54),            # 61 ratings
    (JSON_ADVANCED_TRUTH, 27, 54),   # 62
    (ALL_BASIC, 43, 73),             # 80
])
def test_json_card_agreement(ratings, minimum_exact, minimum_close):
    """Before the role and award adjustments, 37/80 basic and 23/62
    advanced matched exactly. Remaining misses include Judge RF, Carey
    3B and Virdon CF in seasons before his 1962 Gold Glove.
    """
    exact, close = _agreement(ratings)
    assert exact >= minimum_exact
    assert close >= minimum_close


def test_range_adjustments_hold_out_whole_players(monkeypatch):
    """34 position players, averaging all of each player's positions,
    seasons and sides before combining players. MAE 0.581 → 0.522,
    0.537 with both parameters selected anew in each held-out fold.
    The cameo adjustment helps Carter, Murray and Linz, the award
    adjustment helps LeMahieu and Virdon. Evidence is still sparse.
    """
    default = fielding._CAMEO_GAMES, fielding._GLOVE_SEASONS
    losses = {}
    for games in (0, 5, 10, 15, 30):
        for seasons in (0, 1, 3, 5):
            monkeypatch.setattr(fielding, "_CAMEO_GAMES", games)
            monkeypatch.setattr(fielding, "_GLOVE_SEASONS", seasons)
            errors = defaultdict(list)
            for pid, year, pos, official in ALL_BASIC + JSON_ADVANCED_TRUTH:
                if pos != "P":
                    errors[pid].append(abs(rate_position(db, pid, year, pos) - official))
            losses[games, seasons] = {pid: mean(err) for pid, err in errors.items()}

    def loss(model, exclude=None):
        return mean(e for pid, e in losses[model].items() if pid != exclude)

    assert len(losses[default]) >= 34
    assert loss(default) <= 0.523
    assert loss(default) < loss((0, default[1]))
    assert loss(default) < loss((default[0], 0))
    held_out = []
    for pid in losses[default]:
        # In a tie, iteration order favors shorter windows, including off.
        best = min(losses, key=lambda model: loss(model, exclude=pid))
        held_out.append(losses[best][pid])
    assert mean(held_out) <= 0.537
    assert mean(held_out) < loss((0, 0))


def test_gold_glove_has_a_position_and_no_lookahead():
    assert db.gold_glove_position("virdobi01", 1962) == "OF"
    assert not fielding._recent_glove(db, "virdobi01", 1961, "CF")
    assert fielding._recent_glove(db, "virdobi01", 1962, "CF")
    assert not fielding._recent_glove(db, "virdobi01", 1962, "RF")
    assert not fielding._recent_glove(db, "virdobi01", 1967, "CF")
    assert rate_position(db, "lemahdj01", 2021, "2B") == 2
    assert not fielding._recent_glove(db, "lemahdj01", 2021, "3B")


def test_awards_table_is_optional_and_can_include_other_awards(tmp_path):
    assert LahmanDB(tmp_path).gold_glove_position("fake", 2020) is None
    (tmp_path / "AwardsPlayers.csv").write_text(
        "playerID,awardID,yearID,notes\n"
        "fake,Gold Glove,2020,SS\n"
        "fake,Silver Slugger,2020,3B\n"
        "fake,Gold Glove,2021,UT\n", encoding="utf-8")
    local = LahmanDB(tmp_path)
    assert local.gold_glove_position("fake", 2020) == "SS"
    assert not fielding._recent_glove(local, "fake", 2021, "3B")


def test_pitcher_agreement_and_leave_one_out(monkeypatch):
    """Pitchers: range per nine innings, one fitted parameter (the 0.4
    threshold shift, fitted on the first 10 cards: 8/10 exact, 6/10
    leave-one-out). On the 17 basic-side pitcher ratings now: 10/17 exact,
    15/17 within one; leave-one-out (shift refitted on the other 16 from
    -0.8..+0.4) 10/17 exact, 15/17 within one: -0.4 is still the best
    shift. Mingori 1973 and Reed 2017 (relievers printed 4) miss by two."""
    exact, within = _agreement(PITCHER_TRUTH)
    assert exact >= 10 and within >= 15
    shifts = [s / 10 for s in range(-8, 5)]

    def thresholds(shift):
        return tuple(t + shift for t in fielding._THRESHOLDS)

    preds = {}
    for shift in shifts:
        monkeypatch.setattr(fielding, "_THRESHOLDS_P", thresholds(shift))
        preds[shift] = [rate_position(db, pid, year, "P")
                        for pid, year, _pos, _o in PITCHER_TRUTH]
    truth = [o for *_x, o in PITCHER_TRUTH]
    exact = within = 0
    for i, official in enumerate(truth):
        def fit(shift):
            hits = sum(p == t for j, (p, t) in enumerate(zip(preds[shift], truth))
                       if j != i)
            return hits, -abs(shift - fielding._P_THRESHOLD_SHIFT)
        best = max(shifts, key=fit)
        exact += preds[best][i] == official
        within += abs(preds[best][i] - official) <= 1
    assert exact >= 10 and within >= 15


def test_known_outlier_documented():
    """Kirby drifts 2 from the card; if this ever *passes* the +/-1 check,
    move him into GROUND_TRUTH."""
    pid, year, pos, official = KNOWN_OUTLIERS[0]
    got = rate_position(db, pid, year, pos)
    assert abs(got - official) >= 2


def test_gold_glove_vs_butcher_spread():
    """Sanity: legendary gloves rate well, legendary non-gloves don't.

    Adam Dunn only manages "never above average" here: box-score range
    factor can't see balls a slow fielder never reaches, so the worst
    defenders land at 3-4 rather than 5. Known limitation.
    """
    assert rate_position(db, "smithoz01", 1985, "SS") == 1   # Ozzie Smith
    assert rate_position(db, "belanma01", 1971, "SS") <= 2   # Mark Belanger
    assert rate_position(db, "dunnad01", 2009, "LF") >= 3    # Adam Dunn


def test_position_ratings_for_card_header():
    ratings = position_ratings(db, "mayswi01", 1965)
    assert ratings[0][0] == "CF"
    assert ratings[0][1] in (1, 2)
    # corner outfield split exists for the 1954+ AL/NL
    pos_codes = [p for p, _, _ in position_ratings(db, "cartega01", 1975)]
    assert "C" in pos_codes and "RF" in pos_codes


@pytest.mark.parametrize("pid,year,printed", [
    ("cartega01", 1975, {"C", "RF", "3B"}),       # 3B: one game
    ("dawsoan01", 1977, {"CF", "LF", "RF"}),      # RF: three games
    ("murraed02", 1977, {"1B", "LF"}),            # LF: three games
    ("careyan01", 1953, {"3B", "2B", "SS"}),      # 2B one game, SS two
    ("linzph01", 1963, {"SS", "3B", "2B", "CF", "RF", "LF"}),
])
def test_short_stints_are_printed_like_real_cards(pid, year, printed):
    """Real cards list one-game positions and long lists; the header must
    too (a player may only field the positions on his card)."""
    assert {p for p, _r, _g in position_ratings(db, pid, year)} == printed


def test_position_players_pitching_cameo_not_listed():
    # Brian Dozier 2019: 123 games at 2B, one mop-up inning
    assert [p for p, _r, _g in position_ratings(db, "doziebr01", 2019)] == ["2B"]
    # ...but a pitcher who only pitched keeps it (Ohtani 2023 fielded only P)
    assert [p for p, _r, _g in position_ratings(db, "ohtansh01", 2023)] == ["P"]


def test_pre_split_outfield_named_from_appearances():
    # MLB fielding lines aren't split by outfield spot before 1954, but
    # Appearances counts games by spot, so the header names the corners
    # (Combs 1930's card: lf-2 rf-2 cf-3) ...
    assert {p for p, _r, _g in position_ratings(db, "combsea01", 1930)} == {
        "LF", "CF", "RF"}
    # ... and each corner is rated on the combined outfield line
    of = rate_position(db, "combsea01", 1930, "OF")
    assert rate_position(db, "combsea01", 1930, "LF") == of
    assert rate_position(db, "combsea01", 1930, "CF") == of


def test_no_data_returns_none():
    assert rate_position(db, "mayswi01", 1965, "C") is None


def test_cameo_depends_on_the_role():
    """Murray played three LF games as a rookie first baseman. Dawson's
    three RF games came alongside a full season in center.
    """
    assert rate_position(db, "murraed02", 1977, "LF") == 4
    assert rate_position(db, "dawsoan01", 1977, "RF") == 3


# --- pitchers: range per nine innings, not per game ---------------------------

def test_relievers_and_starters_rated_on_one_scale():
    """Chances per game measure innings per appearance: rated per game,
    1990-2019 starters averaged 1.87 and relievers 3.25 (none a 1). Per
    nine innings the two groups land within a few tenths."""
    ratings = {"start": [], "relief": []}
    for year in range(1990, 2020, 3):
        for pid in db.season_pitchers(year):
            s = db.pitching_season(pid, year)
            if s["G"] < 25:
                continue
            kind = ("start" if s["GS"] >= 0.8 * s["G"]
                    else "relief" if s["GS"] == 0 else None)
            if kind:
                ratings[kind].append(rate_position(db, pid, year, "P"))
    mean = {k: sum(v) / len(v) for k, v in ratings.items()}
    assert abs(mean["start"] - mean["relief"]) < 0.4, mean
    assert 1 in ratings["relief"]


# --- league-aware peer pools ----------------------------------------------------

def test_peer_pools_are_league_aware():
    # From 1901 the AL and NL form one pool; Negro leagues their own,
    # widened to the year's other Negro/independent leagues if too small
    assert peer_league_sets(db, 1925, "SS", "AL")[0] == {"AL", "NL"}
    assert peer_league_sets(db, 1925, "SS", "NNL")[:2] == [{"NNL"}, {"NNL", "ECL"}]
    # 1925 NNL/ECL left PO and A blank: those rows no longer drag the MLB
    # norm down (mixed pool: mean range 3.0, sd 2.4)
    mean, sd = fielding._peer_distribution(db, 1925, "SS", "AL")["rf"]
    assert mean > 4.5 and sd < 1.2


def test_unrecorded_fielding_is_not_read_as_zero():
    # Walter Cannady 1925 ECL: 71 games at SS, PO/A/E blank — was a 5
    assert rate_position(db, "cannawa01", 1925, "SS") == 3
    assert "SS" in unrecorded_positions(db, "cannawa01", 1925)
    # Newt Allen 1925 (48 games at 2B, blank): rated from 1923-24, not a 5
    assert rate_position(db, "allenne02", 1925, "2B") < 5
    assert unrecorded_positions(db, "mayswi01", 1965) == []


def test_negro_league_fielders_rated_against_their_own_leagues():
    """Regulars 1920-48 (sampled every 4th season): mixing pools rated
    Negro-league regulars 1.2 grades worse than MLB regulars on average;
    against their own leagues the gap is under 0.3."""
    db.warm()
    mlb, negro = [], []
    for (pid, year), positions in db._fielding.items():   # every fielder
        if year < 1920 or year > 1948 or year % 4:
            continue
        for pos in ("1B", "2B", "3B", "SS", "OF"):
            line = db.fielding_by_position(pid, year).get(pos)
            if not line:
                continue
            major = line["lg"] in ("AL", "NL")
            if line["G"] >= (100 if major else 30):
                (mlb if major else negro).append(rate_position(db, pid, year, pos))
    gap = sum(negro) / len(negro) - sum(mlb) / len(mlb)
    assert len(negro) > 200 and abs(gap) < 0.3, gap
