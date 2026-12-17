"""Build data/retrosheet/bunting.csv.gz from the same source as retrosheet.py.

Run python3 tools/bunt_hits.py /path/to/seasons --cwevent /path/to/cwevent
after updating Lahman. See data/retrosheet/README.md for provenance.
"""
from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stratogen.bunt_hits import FILE  # noqa: E402
from stratogen.lahman import default_db  # noqa: E402
from tools.retrosheet import write_extract  # noqa: E402

HEADER = ["playerID", "yearID", "AB", "H", "SH", "PA", "BuntHits"]


def events(folder, year, cwevent):
    season = folder / str(year)
    files = sorted(f.name for f in season.glob(f"{year}*.E[VD][AN]"))
    if not files:
        raise ValueError(f"No regular-season event files in {season}")
    cmd = [cwevent, "-Q", "-y", str(year), "-n", "-f", "12,34-36,38,39,48", *files]
    return io.StringIO(subprocess.check_output(cmd, cwd=season, encoding="ascii"))


def tally(rows, year):
    """Count singles explicitly flagged as bunts. Exclude interference from PA."""
    header = next(rows)
    if header != ["RESP_BAT_ID", "EVENT_CD", "BAT_EVENT_FL", "AB_FL", "SH_FL",
                  "SF_FL", "BUNT_FL"]:
        raise ValueError("Unexpected Chadwick event columns")
    counts = defaultdict(lambda: [0] * 5)
    for batter, code, is_pa, ab, sh, sf, bunt in rows:
        if is_pa != "T" or code == "17":
            continue
        line = counts[batter]
        line[0] += ab == "T"
        line[1] += code in ("20", "21", "22", "23")
        line[2] += sh == "T" or (year < 1954 and sf == "T")
        line[3] += 1
        line[4] += code == "20" and bunt == "T"
    return counts


def build(folder, start, end, cwevent, output):
    db = default_db()
    ids = defaultdict(list)
    for retro, player in db._read("People", ["retroID", "playerID"]):
        if retro:
            ids[retro].append(player)
    records = []
    for year in range(start, end + 1):
        with events(folder, year, cwevent) as stream:
            counts = tally(csv.reader(stream), year)
        verified = []
        for retro, line in counts.items():
            if len(ids[retro]) != 1:
                continue
            pid = ids[retro][0]
            stats = db.batting_season(pid, year)
            if not stats or stats["league"] not in ("AL", "NL") or "SH" in stats["missing"]:
                continue
            pa = sum(stats[k] for k in ("AB", "BB", "HBP", "SF", "SH"))
            if line[:4] == [stats["AB"], stats["H"], stats["SH"], pa]:
                verified.append([pid, year, *line])
        if not verified or not any(row[-1] for row in verified):
            raise ValueError(f"No verified bunt hits in {year}")
        records.extend(sorted(verified))
        print(year, len(verified), "verified lines,", sum(row[-1] for row in verified), "hits")
    if not records:
        raise ValueError("No seasons selected")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_extract(output, HEADER, records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seasons", type=Path)
    parser.add_argument("--start", type=int, default=1907)
    parser.add_argument("--end", type=int, default=2025)
    parser.add_argument("--cwevent", default="cwevent")
    parser.add_argument("--output", type=Path, default=FILE)
    args = parser.parse_args()
    build(args.seasons, args.start, args.end, args.cwevent, args.output)
