"""Check independent league summaries separately from official card tests."""

from collections import Counter

from tools.check_archival import errors, read_sample


def test_distinct_archival_records():
    rows = read_sample()
    assert Counter((r["year"], r["pos"]) for r in rows) == {
        ("1965", "P"): 7, ("1965", "C"): 3, ("1997", "P"): 42}
    assert len({r["player_id"] for r in rows}) == len(rows)
    assert len({r["source"] for r in rows}) == len(rows)
    assert all("#L" in r["source"] and not r["arm"] for r in rows)


def test_pitcher_ratings_vs_league_records():
    """Hold mean error 1.78 vs 2.65 for handedness alone. Both roles
    agree on 49/49, and all 26 starter and 39 relief ratings are within
    one. The three-outing cutoff missed five relief roles, including
    Cloude (1 of 10) and Astacio (2 of 33). See data/evidence/ARCHIVAL.md.
    """
    lost = errors(read_sample())
    for job, n, exact in (("starter", 26, 19), ("relief", 39, 23)):
        assert lost[f"P {job} role"] == [0] * 49
        values = lost[f"P {job}"]
        assert len(values) == n and max(values) <= 1
        assert values.count(0) >= exact
    hold = lost["P hold"]
    assert len(hold) == 49 and sum(hold) <= 87
    assert hold.count(0) >= 8 and sum(v <= 1 for v in hold) >= 25
    assert lost["P e"] == [0] * 7
