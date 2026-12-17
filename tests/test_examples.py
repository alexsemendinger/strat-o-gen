"""Exercise the sample menu against the same API used by the player form."""

import pytest

from app import app
from stratogen.examples import EXAMPLES
from stratogen.lahman import default_db


def test_distinct_selections():
    keys = {(p["player_id"], p["year"], p["kind"]) for p in EXAMPLES}
    assert len(keys) == len(EXAMPLES)
    # Ruth, Rogan and Ohtani each have both roles in the same year.
    assert sum((pid, year, "pitcher") in keys
               for pid, year, kind in keys if kind == "batter") >= 3


@pytest.mark.parametrize("pick", EXAMPLES, ids=lambda p: (
    f"{p['player_id']}-{p['year']}-{p['kind']}"))
def test_example_season(pick):
    """Both sides match season hits to the nearest hit for 35 of 36 picks.
    Chapman's 21 hits allowed in 2014 are below the opposing batters' floor
    of 23. Every advanced batter matches homers, including Ichiro's eight.
    """
    pid, year, kind = pick["player_id"], pick["year"], pick["kind"]
    response = app.test_client().post("/api/generate", json={
        "player_id": pid, "year": year, "kind": kind})
    assert response.status_code == 200
    card = response.get_json()
    for key in ("player_id", "name", "year", "kind"):
        assert card[key] == pick[key]
    assert card["card_html"] and card["advanced_html"]

    db = default_db()
    batter = kind == "batter"
    stats = db.batting_season(pid, year) if batter else db.pitching_season(pid, year)
    for side in ("basic", "advanced"):
        rows = {label: (actual, projected)
                for label, actual, projected in card["honesty"][side]}
        hits, projected = rows["Hits" if batter else "Hits allowed"]
        assert int(hits) == stats["H"]
        if (pid, year) == ("chapmar01", 2014):
            assert 21 <= int(projected) <= 23
            assert any("hits allowed" in w.lower() for w in card["warnings"])
        else:
            assert projected == hits
        if batter and side == "advanced":
            assert rows["Home runs"] == (str(stats["HR"]),) * 2
        if (pid, year) == ("huntro01", 1971):
            assert rows["Hit by pitch"] == ("50", "50" if side == "advanced" else "0")
