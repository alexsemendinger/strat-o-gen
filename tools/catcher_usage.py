"""Summarize catcher throws in regular-season event files.

The T rating needs throwing errors on *all* plays, not just attempted steals.
Only a full season with matching error and running totals is eligible.
"""
from collections import Counter, defaultdict
from operator import itemgetter

HEADER = ["playerID", "yearID", "errors", "SB", "CS", "throwingErrors"]


def catchers(db, rows, year, ids):
    fields = next(rows)
    select = itemgetter(*(fields.index(k) for k in (
        "POS2_FLD_ID", "ERR1_FLD_CD", "ERR1_CD", "ERR2_FLD_CD", "ERR2_CD",
        "ERR3_FLD_CD", "ERR3_CD", "RUN1_SB_FL", "RUN2_SB_FL", "RUN3_SB_FL",
        "RUN1_CS_FL", "RUN2_CS_FL", "RUN3_CS_FL")))
    totals = defaultdict(Counter)
    for row in rows:
        data = select(row)
        counts = totals[data[0]]
        for position, kind in zip(data[1:7:2], data[2:7:2]):
            if position == "2":
                counts["errors"] += 1
                counts["throwing"] += kind == "T"
        counts["SB"] += data[7:10].count("T")
        counts["CS"] += data[10:13].count("T")
    for player, c in totals.items():
        record = c["errors"], c["SB"], c["CS"]
        matches = []
        for pid in ids.get(player, ()):
            line = db.fielding_by_position(pid, year).get("C")
            if line and (line.get("E"), line.get("SB"), line.get("CS")) == record:
                matches.append(pid)
        if len(matches) == 1:
            yield (matches[0], year, *record, c["throwing"])
