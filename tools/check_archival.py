"""Compare ratings with a small independent sample of historical league reports.

Run python3 tools/check_archival.py. See data/evidence/ARCHIVAL.md for
selection, provenance and limitations. No input from this file enters a card.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stratogen import advanced_ratings as ar
from stratogen.lahman import default_db


def read_sample():
    with (ROOT / "data/evidence/archival.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def errors(rows):
    """Absolute error by position and rating. Score job presence separately.

    A zero in either role column means the player lacks that job. Count a
    missing prediction as zero for a role the record lists, so suppressing
    difficult cases cannot improve agreement.
    """
    db = default_db()
    losses = defaultdict(list)
    for row in rows:
        pid, year, pos = row["player_id"], int(row["year"]), row["pos"]
        if pos == "P":
            ratings = ar.advanced_pitcher_ratings(db, pid, year)
            for job in ("starter", "relief"):
                expected = int(row[job])
                actual = ratings[job] or 0
                losses[f"P {job} role"].append(int(bool(expected) != bool(actual)))
                if expected:
                    losses[f"P {job}"].append(abs(actual - expected))
            losses["P hold"].append(abs(ratings["hold"] - int(row["hold"])))
            position = dict(ratings, range=ratings["fielding"])
        else:
            ratings = ar.advanced_batter_ratings(db, pid, year)
            position = next(p for p in ratings["positions"] if p["pos"] == pos)
        losses[f"{pos} bunting"].append(abs(ord(ratings["bunting"]) - ord(row["bunting"])))
        for key in ("e", "range", "throwing", "passed_ball"):
            if row[key]:
                value = position["error" if key == "e" else key]
                losses[f"{pos} {key}"].append(abs(value - int(row[key])))
    return losses


if __name__ == "__main__":
    print(f"{'Rating':<20} {'Exact':>7} {'Within 1':>10} {'Mean error':>12}")
    for key, values in sorted(errors(read_sample()).items()):
        exact = f"{values.count(0)}/{len(values)}"
        near = "-" if key.endswith(" role") else f"{sum(v <= 1 for v in values)}/{len(values)}"
        print(f"{key:<20} {exact:>7} {near:>10} {mean(values):>12.2f}")
