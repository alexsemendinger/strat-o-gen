"""Build verified full-season platoon splits from Retrosheet regular seasons.

See data/retrosheet/README.md for source versions, attribution and commands.
Chadwick is needed only to regenerate this extract. It handles substitutions,
switch hitters, hand overrides, and changes of pitcher during a walk.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import subprocess
import sys
from collections import Counter, defaultdict
from operator import itemgetter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stratogen.lahman import default_db  # noqa: E402
from stratogen.splits import FILE, Line, Splits  # noqa: E402
from tools.pitcher_usage import HEADER as USAGE_HEADER, usage  # noqa: E402
from tools.catcher_usage import HEADER as CATCHER_HEADER, catchers  # noqa: E402

FIELDS = ("PA", "1B", "2B", "3B", "HR", "BB", "SO", "HBP")
HEADER = ["playerID", "yearID", "kind"] + [
    f"{hand}_{field}" for hand in "LR" for field in FIELDS] + ["TBF"]

# Chadwick event codes (src/cwlib/parse.h).
OUTCOMES = {"20": 1, "21": 2, "22": 3, "23": 4, "14": 5, "15": 5,
            "3": 6, "16": 7}


def events(seasons, year, cwevent):
    folder = seasons / str(year)
    # EV for play-by-play and ED for deduced games. Exclude all-star and
    # postseason games (.EVE), box scores (.EB*) and exhibition games.
    files = sorted(p.name for p in folder.glob(f"{year}*.E[VD][ANF]"))
    if not files or not (folder / f"TEAM{year}").is_file():
        raise ValueError(f"No events or roster index for {year} in {folder}")
    cmd = [cwevent, "-y", str(year), "-Q", "-n", "-f",
           "0,12-14,16-18,34,35,38-40,52-57,66-71", "-x", "11,13,19", *files]
    # One season at a time, in memory. Read the same event stream three times for
    # the three extracts without retaining millions of parsed rows or any raw
    # event files in this repository.
    return io.StringIO(subprocess.check_output(cmd, cwd=folder, encoding="ascii"))


def tally(rows, year):
    """Aggregate by responsible player and the opposing player's hand."""
    headings = next(rows)
    select = itemgetter(*(headings.index(name) for name in (
        "RESP_BAT_ID", "RESP_BAT_HAND_CD", "RESP_PIT_ID", "RESP_PIT_HAND_CD",
        "EVENT_CD", "BAT_EVENT_FL", "SH_FL", "SF_FL")))
    lines = defaultdict(lambda: {"L": [0] * 8, "R": [0] * 8})
    unknown = set()
    sacrifices, ibb = Counter(), Counter()
    for row in rows:
        batter, bats, pitcher, throws, event, is_pa, sh, sf = select(row)
        if is_pa != "T":
            continue
        # Lahman pools the sacrifice flies of 1908–30 and 1939 into SH.
        # In other pre-1954 seasons they were at bats (no SF flags).
        if sh == "T" or (sf == "T" and year < 1954):
            sacrifices[pitcher] += 1
            continue
        # Lahman includes intentional walks with walks until 1955.
        if event == "15" and year >= 1955:
            ibb["pitcher", pitcher] += 1
            ibb["batter", batter] += 1
            continue
        for kind, player, hand in (("batter", batter, throws), ("pitcher", pitcher, bats)):
            # Interference is in BFP but not AB + BB + HBP + SF.
            if kind == "batter" and event == "17":
                continue
            if hand not in ("L", "R"):
                unknown.add((kind, player))
                continue
            counts = lines[kind, player][hand]
            counts[0] += 1
            if event in OUTCOMES:
                counts[OUTCOMES[event]] += 1
    for (kind, player), halves in lines.items():
        if (kind, player) not in unknown:
            left, right = Line(*halves["L"]), Line(*halves["R"])
            sh = sacrifices[player] if kind == "pitcher" else 0
            walks = ibb[kind, player]
            tbf = left.pa + right.pa + sh + walks if kind == "pitcher" else None
            yield kind, player, Splits(left, right, tbf), sh, walks


def verified(db, ids, year, rows):
    for kind, player, splits, _sh, ibb in tally(rows, year):
        get = db.batting_season if kind == "batter" else db.pitching_season
        matches = []
        for pid in ids.get(player, ()):
            stats = get(pid, year)
            if not stats or stats["IBB"] != ibb or "SO" in stats["missing"]:
                continue
            if kind == "pitcher" and stats["TBF"] != splits.tbf:
                continue
            if splits.matches(stats, kind):
                matches.append(pid)
        if len(matches) == 1:
            yield [matches[0], year, kind, *splits.left, *splits.right, splits.tbf]


def write_extract(path, header, rows):
    data = io.StringIO()
    writer = csv.writer(data, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    with path.open("wb") as file, gzip.GzipFile(
            filename="", fileobj=file, mode="wb", mtime=0) as archive:
        archive.write(data.getvalue().encode("ascii"))
    print(f"Wrote {len(rows):,} rows to {path}")


def build(seasons, cwevent, start, end, output):
    if end < start:
        raise ValueError("The first season must precede or equal the last season")
    db = default_db()
    ids = defaultdict(list)
    for retro, player in db._read("People", ["retroID", "playerID"]):
        if retro:
            ids[retro].append(player)
    split_rows, pitch_rows, catcher_rows = [], [], []
    for year in range(start, end + 1):
        with events(seasons, year, cwevent) as stream:
            rows = sorted(verified(db, ids, year, csv.reader(stream)))
            stream.seek(0)
            pitchers = sorted(usage(csv.reader(stream), year, ids))
            stream.seek(0)
            catcher_rows.extend(sorted(catchers(db, csv.reader(stream), year, ids)))
        if not rows or not pitchers:
            raise ValueError(f"No matching seasons found for {year}")
        split_rows.extend(rows)
        pitch_rows.extend(pitchers)
        print(f"{year}  {len(rows):4d} splits, {len(pitchers):4d} pitcher workloads")
    output.mkdir(parents=True, exist_ok=True)
    write_extract(output / "splits.csv.gz", HEADER, split_rows)
    write_extract(output / "pitching.csv.gz", USAGE_HEADER, pitch_rows)
    write_extract(output / "catching.csv.gz", CATCHER_HEADER, catcher_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seasons", type=Path)
    parser.add_argument("--cwevent", default="cwevent")
    parser.add_argument("--start", type=int, default=1907)
    parser.add_argument("--end", type=int, default=2025)
    parser.add_argument("--output", type=Path, default=FILE.parent,
                        help="directory to write the three extracts")
    args = parser.parse_args()
    build(args.seasons, args.cwevent, args.start, args.end, args.output)
