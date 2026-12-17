"""Checks for the offline extract. No network access or Chadwick required."""

import csv
import gzip
from collections import Counter

import pytest

from stratogen.lahman import default_db
from stratogen.splits import FILE, Line, Splits
from tools.retrosheet import HEADER, USAGE_HEADER, tally


def plays(year, *events):
    columns = ["RESP_BAT_ID", "RESP_BAT_HAND_CD", "RESP_PIT_ID", "RESP_PIT_HAND_CD",
               "EVENT_CD", "BAT_EVENT_FL", "SH_FL", "SF_FL"]
    # Simulate a switch hitter vs both hands. Use charged players, not the
    # men on the field at the end of the play.
    rows = [columns]
    for event, throws in events:
        bats = "L" if throws == "R" else "R"
        rows.append(["hitter", bats, "pitcher", throws,
                     "2" if event in {"SH", "SF"} else event,
                     "F" if event == "4" else "T",
                     "T" if event == "SH" else "F",
                     "T" if event == "SF" else "F"])
    return {kind: (splits, sh, ibb) for kind, _p, splits, sh, ibb
            in tally(iter(rows), year)}


def test_events_are_counted_by_the_opponents_effective_hand():
    out = plays(2024, ("20", "L"), ("21", "R"), ("22", "R"), ("23", "L"),
                ("14", "R"), ("3", "R"), ("16", "L"), ("2", "L"),
                ("4", "L"), ("SH", "L"), ("SF", "R"), ("15", "R"), ("17", "L"))
    # Steal, SH and IBB do not use the card. Interference only counts in BF.
    batter, _, ibb = out["batter"]
    assert ibb == 1
    assert batter.left == Line(4, 1, 0, 0, 1, 0, 0, 1)
    assert batter.right == Line(5, 0, 1, 1, 0, 1, 1, 0)
    pitcher, sh, ibb = out["pitcher"]
    assert (sh, ibb) == (1, 1)
    assert batter.tbf is None and pitcher.tbf == 12
    assert pitcher.left == batter.right
    assert pitcher.right == batter.left._replace(pa=5)


@pytest.mark.parametrize("year,pa,walks", [(1927, 2, 1), (1939, 2, 1),
                                           (1954, 3, 1), (1955, 2, 0)])
def test_historical_sacrifice_and_walk_rules(year, pa, walks):
    out = plays(year, ("20", "L"), ("SH", "L"), ("SF", "R"), ("15", "R"))
    for line, _, _ in out.values():
        assert line.pa == pa
        assert line.left.walks + line.right.walks == walks


def test_unknown_hand_discards_the_whole_affected_line():
    out = plays(2024, ("20", "R"), ("23", "?"))
    assert "batter" not in out


def test_split_extract_agrees_with_lahman():
    """Verify every side pair, including tiny lines the generator skips."""
    db = default_db()
    counts = Counter()
    previous = None
    with gzip.open(FILE, "rt", encoding="ascii") as stream:
        rows = csv.reader(stream)
        assert next(rows) == HEADER
        for pid, year, kind, *fields in rows:
            key = (int(year), pid, kind)
            assert previous is None or previous < key
            previous = key
            counts[kind] += 1
            tbf = fields.pop()
            assert (tbf == "") == (kind == "batter")
            data = list(map(int, fields))
            assert min(data) >= 0
            split = Splits(Line(*data[:8]), Line(*data[8:]), int(tbf) if tbf else None)
            assert split.pa > 0
            for side in (split.left, split.right):
                assert sum(side[1:]) <= side.pa
            season = db.batting_season if kind == "batter" else db.pitching_season
            stats = season(pid, int(year))
            assert split.tbf == stats.get("TBF"), key
            assert split.matches(stats, kind), key
    assert counts == {"batter": 69066, "pitcher": 37444}


def test_pitcher_extract_agrees_with_lahman():
    db = default_db()
    previous = None
    with gzip.open(FILE.with_name("pitching.csv.gz"), "rt", encoding="ascii") as stream:
        rows = csv.reader(stream)
        assert next(rows) == USAGE_HEADER
        n = 0
        for pid, year, *fields in rows:
            key = int(year), pid
            assert previous is None or previous < key
            previous = key
            n += 1
            data = list(map(int, fields))
            g, gs, outs, median2, relief75, _, _, _ = data
            assert min(data) >= 0
            stats = db.pitching_season(pid, int(year))
            assert (g, gs, outs) == (stats["G"], stats["GS"], stats["IPouts"]), key
            assert median2 <= 2 * outs and (gs or median2 == 0)
            assert relief75 <= outs and (g > gs or relief75 == 0)
    assert n == 42657
