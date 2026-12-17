"""Check generated ratings against the bundled sample or a local 2025ML guide.

    python3 tools/check_ratings.py
    python3 tools/check_ratings.py "2025 hitters.xlsx"

No runtime imports of this module. See data/evidence/README.md for sources.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import re
import sys
import unicodedata
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stratogen import advanced_ratings as ar, fielding
from stratogen.lahman import default_db

SAMPLE = ROOT / "data" / "evidence" / "ratings.csv"
NUMBERS = ("year", "range", "arm", "e", "throwing", "passed_ball")
TEAMS = {
    "ARN": "ARI", "ATN": "ATL", "BAA": "BAL", "BOA": "BOS", "CLA": "CLE",
    "CON": "COL", "DEA": "DET", "HOA": "HOU", "MLN": "MIL", "MMN": "MIA",
    "MNA": "MIN", "PHN": "PHI", "PIN": "PIT", "SAA": "ATH", "TEA": "TEX",
    "TOA": "TOR", "WAN": "WAS",
}
FIELD = re.compile(
    r"(c|1b|2b|3b|ss|lf|cf|rf)-([1-5])(?:\(([+-]?\d)\))?e(\d+)"
    r"(?:,T-(\d+)\(pb-(\d+)\))?"
)


def _numbers(row):
    for key in NUMBERS:
        row[key] = int(row[key]) if row[key] not in ("", None) else None
    return row


def read_sample():
    with SAMPLE.open(encoding="utf-8", newline="") as f:
        return [_numbers(row) for row in csv.DictReader(f)]


def bucket(pid):
    return int(hashlib.sha256(pid.encode("ascii")).hexdigest(), 16) % 5


def _sheet(path):
    """Read only scalar values from the first worksheet. Never execute formulas."""
    with zipfile.ZipFile(path) as z:
        def xml(part):
            if z.getinfo(part).file_size > 8_000_000:
                raise ValueError(f"Unexpectedly large worksheet part: {part}")
            return ET.fromstring(z.read(part))

        book = xml("xl/workbook.xml")
        if book.find(".//{*}sheet").get("name") != "2025ML":
            raise ValueError("Expected a 2025ML sheet")
        strings = ["".join(s.itertext()) for s in xml("xl/sharedStrings.xml")]
        sheet = xml("xl/worksheets/sheet1.xml")
    for row in sheet.findall(".//{*}row"):
        number = int(row.get("r"))
        cells = {}
        for cell in row:
            value = cell.findtext("{*}v", "")
            if cell.get("t") == "s":
                value = strings[int(value)]
            cells[cell.get("r").rstrip("0123456789")] = value
        values = [cells.get(c, "") for c in ("A", "B", "C", "D", "AA", "AL")]
        if number == 1:
            if values != ["TM", "Location", "HITTERS", "AB", "B", "FIELDING"]:
                raise ValueError("Unsupported 2025ML columns")
        else:
            yield number, values


def _name(s):
    return re.sub("[^a-z]", "", unicodedata.normalize("NFD", s.lower()))


def read_guide(path, db=None):
    """Require a unique, single-stint match on name, team and at-bats."""
    db = db or default_db()
    names = {p: (_name(last), _name(first)[:1])
             for p, last, first in db._read("People", ["playerID", "nameLast", "nameFirst"])}
    batting = [(pid, team, ab) for pid, y, team, ab in db._read(
        "Batting", ["playerID", "yearID", "teamID", "AB"]) if y == "2025"]
    counts = Counter(pid for pid, team, ab in batting)
    index = defaultdict(list)
    for pid, team, ab in batting:
        if counts[pid] == 1 and pid in names:
            index[team, *names[pid], ab].append(pid)

    records = []
    seen = set()
    for n, (team, location, name, ab, bunt, field) in _sheet(path):
        last, _, first = name.partition(",")
        key = (TEAMS.get(team, team), _name(last), _name(first)[:1], ab)
        if location == "M" or len(index[key]) != 1:
            continue
        pid, = index[key]
        if pid in seen or bunt not in ("A", "B", "C", "D"):
            raise ValueError(f"Duplicate hitter or unknown bunt on row {n}")
        seen.add(pid)
        for token in field.split() or [""]:
            if token:
                match = FIELD.fullmatch(token)
                if not match:
                    raise ValueError(f"Unrecognized fielding on row {n}")
                pos, rng, arm, e, throw, pb = match.groups()
            else:
                pos, rng, arm, e, throw, pb = "dh", None, None, None, None, None
            records.append(_numbers(dict(player_id=pid, year=2025, pos=pos.upper(),
                                         range=rng, arm=arm, e=e, throwing=throw,
                                         passed_ball=pb, bunting=bunt, source=f"2025ML!{n}")))
            bunt = ""  # one grade per player
    return records


def _arm_trial(db, pid, year):
    """Rejected three-year trial, kept here to reproduce the comparison."""
    exposure = weighted_z = 0.0
    for y in range(year, year - 3, -1):
        lines = db.fielding_by_position(pid, y)
        spots = {p: lines[p] for p in ("LF", "RF", "CF")
                 if lines.get(p, {}).get("G") and lines[p].get("A") is not None}
        if not spots:
            continue
        actual, expected = ar._assists_vs_expected(db, y, spots)
        avg, sd = ar._arm_population(db, y)
        if expected and sd:
            z = (ar._log_assist_ratio(actual, expected) - avg) / sd
            exposure += expected
            weighted_z += z * math.sqrt(expected)
    if not exposure:
        return 0
    return ar._clamp(ar._round(-1.5 * weighted_z / math.sqrt(exposure)), *ar.ARM_RANGE)


def errors(rows, db=None, *, trial=False):
    """Absolute differences, indexed by rating and player."""
    db = db or default_db()
    result = defaultdict(lambda: defaultdict(list))
    for row in rows:
        pid, y, pos = row["player_id"], row["year"], row["pos"]
        def check(key, value, label=None):
            if row[key] is not None:
                result[label or key][pid].append(abs(value - row[key]))

        if row["bunting"]:
            got = ar.bunting_rating(db, db.batting_season(pid, y))
            result["bunting"][pid].append(abs(ord(got) - ord(row["bunting"])))
        if pos == "DH":
            continue
        check("range", fielding.rate_position(db, pid, y, pos))
        if pos == "C":
            ratings = ar.advanced_batter_ratings(db, pid, y)
            catcher = next(p for p in ratings["positions"] if p["pos"] == "C")
            check("arm", catcher["arm"], "catcher arm")
            check("throwing", catcher["throwing"])
            check("passed_ball", catcher["passed_ball"])
        elif row["arm"] is not None:
            check("arm", ar.outfield_arm(db, pid, y), "outfield arm")
            if trial:
                check("arm", _arm_trial(db, pid, y), "arm trial")
        if pos not in ("LF", "CF", "RF") or row["arm"] is not None:
            check("e", ar.error_rating(db, pid, y, pos))
    return result


def strategy_comparison(rows, *, held_out=True):
    """Prior and current catcher and bunting errors, using whole players.

    This split is independent of the arm experiment's five buckets.
    """
    db = default_db()
    differences = defaultdict(list)
    for row in rows:
        pid, year = row["player_id"], row["year"]
        if (zlib.crc32(pid.encode("ascii")) % 3 == 0) != held_out:
            continue
        if row["bunting"]:
            stats = db.batting_season(pid, year)
            expected = ar._league_rate(db, year, stats["league"], "SH") * ar._pa(stats)
            score = stats["SH"] / (expected + 3)
            old = next((k for k, cut in ar.BUNT_THRESHOLDS if score >= cut), "D")
            new = ar.bunting_rating(db, stats)
            differences["bunting"].append(tuple(abs(ord(g) - ord(row["bunting"]))
                                                 for g in (old, new)))
        if row["pos"] != "C":
            continue
        actual = db.fielding_by_position(pid, year)["C"]
        norms = ar._peer_norms(db, year, "C")
        games = ar._games_eq(actual, norms["tc_per_game"])
        rate = ((actual["PB"] or 0) + 10 * norms["pb_rate"]) / (games + 10)
        old_pb = ar._clamp(ar._round(rate * ar.season_games(year, actual["lg"]) / 4), 0, 20)
        old_t = ar.catcher_throwing(ar.catcher_arm(db, pid, year) or 0)
        rated = ar.advanced_batter_ratings(db, pid, year)
        now = next(p for p in rated["positions"] if p["pos"] == "C")
        for key, old in (("throwing", old_t), ("passed_ball", old_pb)):
            differences[key].append((abs(old - row[key]), abs(now[key] - row[key])))
    return differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guide", type=Path, nargs="?")
    parser.add_argument("--bucket", type=int, choices=range(5), nargs="+")
    parser.add_argument("--trial", action="store_true", help="score the three-year arm trial")
    parser.add_argument("--strategy", action="store_true",
                        help="compare prior and current ratings on withheld hitters")
    args = parser.parse_args()
    rows = read_guide(args.guide) if args.guide else read_sample()
    if args.bucket is not None:
        rows = [r for r in rows if bucket(r["player_id"]) in args.bucket]
    if not rows:
        parser.error("No matched batters")
    if args.strategy:
        for key, pairs in strategy_comparison(rows).items():
            for label, values in zip(("prior", "current"), zip(*pairs)):
                print(f"{key:12} {label:8} {values.count(0)}/{len(values)} exact, "
                      f"{sum(e <= 1 for e in values)} within one, MAE {mean(values):.3f}")
        return
    print("Rating          Players  Values   Exact  Within 1  MAE/player")
    for k, v in sorted(errors(rows, trial=args.trial).items()):
        errs = [e for player in v.values() for e in player]
        mae = mean(mean(x) for x in v.values())
        print(f"{k:16s}{len(v):7d}{len(errs):8d}{errs.count(0):8d}"
              f"{sum(e <= 1 for e in errs):10d}{mae:12.4f}")


if __name__ == "__main__":
    main()
