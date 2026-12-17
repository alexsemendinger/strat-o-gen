"""Display estimates checked against official, supplied advanced sides."""
import json
from collections import Counter, defaultdict
from statistics import mean

from stratogen import card_json, details
from stratogen.advanced_ratings import parse_stealing_detail
from stratogen.benchmark import transcription_cases
from stratogen.model import DICE_WEIGHTS, XCHANCE


def _mass(rolls):
    return sum(DICE_WEIGHTS[r] for r in rolls)


def _detail_key(text):
    parsed = parse_stealing_detail(text)
    assert parsed, text
    a, b = parsed["rolls_a"], parsed["rolls_b"]
    assert len(set(a + b)) == len(a + b)
    return parsed["star"], _mass(a), _mass(b), parsed["numbers"]


def test_all_disjoint_roll_masses():
    for a in range(1, 37):
        for b in range(37 - a):
            text = details._roll_pair(a, b) + " (15-6)"
            assert _detail_key(text)[1:3] == (a, b)


def test_separate_unknown_zero_and_extreme_activity():
    assert details.stealing_detail({"SB": 0, "CS": 0}) == "-/- (---)"
    for extra in ({"missing": ["CS"]}, {"partial": ["SB"]}, {"CS": None}):
        assert details.stealing_detail(dict({"SB": 10, "CS": 0, "H": 50}, **extra)) is None
    assert details.stealing_detail({"SB": 4, "CS": 1, "H": 0}) is None
    text = details.stealing_detail({"SB": 80, "CS": 1, "H": 60})
    star, a, b, (high, low) = _detail_key(text)
    assert star and a + b <= 36 and 1 <= low < high <= 20


def test_real_stealing_headers():
    """18/25 literal, 20/25 equivalent mass, 22/25 number pairs.

    Posada, Rizzuto and Yastrzemski miss a roll weight. Yastrzemski and
    Virdon's 1964 and 1965 lines miss the lower number. Linz and Pipp
    have different rolls of identical probability.
    """
    exact = equivalent = numbers = n = 0
    players = defaultdict(list)
    for case in transcription_cases():
        if not case.official or not case.transcription.advanced:
            continue
        raw = json.loads(case.transcription.advanced.path.read_text(encoding="utf-8"))
        text = raw["ratings"].get("stealingDetail")
        if not text:
            continue
        predicted = details.stealing_detail(case.actual_stats)
        actual, got = _detail_key(text), _detail_key(predicted)
        assert actual[0] == got[0]
        assert abs(actual[1] - got[1]) <= 1 and actual[2] == got[2]
        players[case.actual_stats["player_id"]].append(actual == got)
        n += 1
        exact += predicted == text
        equivalent += actual == got
        numbers += actual[3] == got[3]
    assert (n, len(players)) == (25, 18)
    assert exact >= 18 and equivalent >= 20 and numbers >= 22
    assert mean(mean(values) for values in players.values()) >= .8194


def _weights(markers):
    counts = Counter()
    for (_col, roll), names in markers.items():
        for name in names:
            counts[name] += DICE_WEIGHTS[roll]
    return counts


def test_markers_on_known_grids():
    """Measure performance given the *same* results as the printed grid.

    On 70 grids using this glyph family ▼ weight agrees on 70, ◆ is
    within one on 68, Ω agrees on 13/52 batter grids. The ● allocation
    is within one on 22/24 pitcher grids. ? agrees cell-for-cell on
    239/240 marked results. Underlines agree on 124/128 marked results.
    """
    games, observed, predicted, matching = Counter(), Counter(), Counter(), Counter()
    for case in transcription_cases():
        if not case.official:
            continue
        for _, card in card_json.platoon_cards(case.transcription):
            before = (card.chances(), dict(card.markers))
            marks = details.grid_markers(card)
            assert marks == details.grid_markers(card)
            assert before == (card.chances(), card.markers)
            for (col, roll), names in marks.items():
                assert "upTriangle" not in names
                assert all(not s.injury and s.category != XCHANCE
                           for s in card.columns[col][roll])
            src, got = _weights(card.markers), _weights(marks)
            if any(src[key] for key in ("diamond", "omega", "upTriangle", "downTriangle")):
                games["grids"] += 1
                games["down"] += got["downTriangle"] == src["downTriangle"]
                games["hr"] += abs(got["diamond"] - src["diamond"]) <= 1
                if card.card_type == "batter":
                    games["omega"] += got["omega"] == src["omega"]
            if card.card_type == "pitcher" and not src["atSign"]:
                games["bullet"] += abs(got["bullet"] - src["bullet"]) <= 1
            if not src["atSign"]:
                for tags in card.markers.values():
                    observed.update(tags)
                for key, tags in marks.items():
                    predicted.update(tags)
                    matching.update(set(tags) & set(card.markers.get(key, ())))
    assert games["grids"] == games["down"] == 70
    assert games["hr"] >= 68 and games["omega"] >= 13
    assert games["bullet"] >= 22
    for tag, total, guesses, hits in (
        ("questionMark", 240, 240, 239),
        ("underline:A", 40, 40, 40),
        ("underline:C", 88, 88, 84),
        ("diamond", 95, 105, 48),
        ("downTriangle", 138, 166, 97),
        ("bullet", 59, 59, 28),
        ("omega", 89, 64, 31),
    ):
        assert observed[tag] == total
        assert matching[tag] >= hits
        assert predicted[tag] - matching[tag] <= guesses - hits
