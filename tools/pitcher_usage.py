"""Verified pitcher workloads and steals allowed, built by retrosheet.py."""

from collections import defaultdict
from statistics import median

from stratogen.lahman import default_db

HEADER = ["playerID", "yearID", "G", "GS", "IPouts", "startMedianOutsX2",
          "reliefP75Outs", "SB", "CS", "PAWithRunners"]


def usage(rows, year, ids):
    """Count every play by the pitcher on the mound, including non-PA outs.

    The relief upper quartile uses nearest rank. Twice the median preserves
    half-outs in even samples. Zero-out appearances count as appearances.
    """
    db = default_db()
    headings = next(rows)
    game, pitcher, starter, outs, new, bases = [headings.index(name) for name in (
        "GAME_ID", "PIT_ID", "PIT_START_FL", "EVENT_OUTS_CT",
        "PA_NEW_FL", "START_BASES_CD")]
    sb = [headings.index(f"RUN{i}_SB_FL") for i in (1, 2, 3)]
    cs = [headings.index(f"RUN{i}_CS_FL") for i in (1, 2, 3)]
    appearances = defaultdict(lambda: (defaultdict(int), defaultdict(int)))
    steals = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        player = row[pitcher]
        appearances[player][row[starter] == "T"][row[game]] += int(row[outs])
        counts = steals[player]
        counts[0] += (row[sb[0]] == "T") + (row[sb[1]] == "T") + (row[sb[2]] == "T")
        counts[1] += (row[cs[0]] == "T") + (row[cs[1]] == "T") + (row[cs[2]] == "T")
        counts[2] += row[new] == "T" and row[bases] != "0"

    for player, (relief, starts) in appearances.items():
        candidates = ids.get(player, ())
        if len(candidates) != 1:
            continue
        pid = candidates[0]
        stats = db.pitching_season(pid, year)
        totals = [len(starts) + len(relief), len(starts),
                  sum(starts.values()) + sum(relief.values())]
        if not stats or totals != [stats["G"], stats["GS"], stats["IPouts"]]:
            continue
        med = int(2 * median(starts.values())) if starts else 0
        q75 = sorted(relief.values())[(3 * len(relief) - 1) // 4] if relief else 0
        yield [pid, year, *totals, med, q75, *steals[player]]
