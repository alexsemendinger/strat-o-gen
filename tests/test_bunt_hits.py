"""Test event accounting, validation and the entire offline bunt extract."""

import csv
import gzip

from stratogen import bunt_hits
from stratogen.lahman import default_db
from tools.bunt_hits import HEADER, tally


def test_only_a_single_on_a_bunt_counts_as_a_bunt_hit():
    rows = [
        ["RESP_BAT_ID", "EVENT_CD", "BAT_EVENT_FL", "AB_FL", "SH_FL", "SF_FL", "BUNT_FL"],
        ["a", "20", "T", "T", "F", "F", "T"],  # bunt single
        ["a", "20", "T", "T", "F", "F", "F"],  # ordinary single
        ["a", "21", "T", "T", "F", "F", "T"],  # bunt double
        ["a", "18", "T", "T", "F", "F", "T"],  # reached on error
        ["a", "2", "T", "F", "T", "F", "T"],   # sacrifice
        ["a", "2", "T", "F", "F", "T", "F"],   # sacrifice fly
        ["a", "17", "T", "F", "F", "F", "F"],  # interference
        ["a", "4", "F", "F", "F", "F", "F"],   # steal
    ]
    assert tally(iter(rows), 2025)["a"] == [4, 3, 1, 6, 1]
    assert tally(iter(rows), 1927)["a"] == [4, 3, 2, 6, 1]


def test_lookup_distinguishes_zero_from_unavailable():
    db = default_db()
    line = db.batting_season("friedtj01", 2025)
    assert bunt_hits.for_season(line) == 11
    assert bunt_hits.for_season(db.batting_season("judgeaa01", 2025)) == 0
    assert bunt_hits.for_season(db.batting_season("ruthba01", 1927)) == 1
    for field in ("AB", "H", "SH", "BB"):
        assert bunt_hits.for_season(dict(line, **{field: line[field] + 1})) is None
    assert bunt_hits.for_season(db.batting_season("cespeyo01", 2015, "NYN")) is None
    assert bunt_hits.for_season({}) is None


def test_complete_bunt_extract():
    """71,848 verified lines and 41,514 recorded bunt singles, 1907–2025."""
    db = default_db()
    previous = None
    years = set()
    n = total = 0
    with gzip.open(bunt_hits.FILE, "rt", encoding="ascii") as stream:
        rows = csv.reader(stream)
        assert next(rows) == HEADER
        for pid, year, *counts in rows:
            key = int(year), pid
            assert previous is None or previous < key
            previous = key
            years.add(int(year))
            ab, hits, sh, pa, bunts = map(int, counts)
            assert 0 <= bunts <= hits <= ab <= pa - sh
            stats = db.batting_season(pid, int(year))
            assert bunt_hits.for_season(stats) == bunts, key
            total += bunts
            n += 1
    assert years == set(range(1907, 2026))
    assert (n, total) == (71848, 41514)
