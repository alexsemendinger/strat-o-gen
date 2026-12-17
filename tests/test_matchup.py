"""The roster matchup tool runs bounded trials against printed advanced cards."""

import pytest

from app import app
from stratogen import game, matchup
from stratogen.model import AdvancedCard


def simulate(**kwargs):
    body = {"team": "NYA", "opponent": "PHA", "year": 1927, **kwargs}
    return app.test_client().post("/api/simulate", json=body)


@pytest.mark.parametrize("args,status", [
    ({"year": True}, 400), ({"year": 3000}, 400),
    ({"team": "PHA"}, 400), ({"team": "XXX"}, 404),
    ({"opponent": "N/A"}, 404), ({"opponent": ["PHA"]}, 400),
    ({"options": None}, 400), ({"options": ["hold"]}, 400),
    ({"options": {"hold": 1}}, 400), ({"options": {"pickoffs": "false"}}, 400),
    ({"options": {"faster": True}}, 400), ({"half_innings": 99999999}, 400),
    ({"year": 1932, "team": "COT", "opponent": "NYA"}, 422),
    ({"year": 1932, "opponent": "COT"}, 422),
])
def test_bad_or_incomplete_matchup(args, status):
    response = simulate(**args)
    assert response.status_code == status
    assert response.get_json()["error"]


def test_both_trials_use_same_players_and_advanced_ratings(monkeypatch):
    """Full-sized trials. The Yankees face Philadelphia's team GS leader.
    The baseline matches a repeat with all the settings turned off.
    """
    original = game.GameSimulator.__init__
    contexts = []

    def observe(self, lineup, pitcher, *args, **kwargs):
        original(self, lineup, pitcher, *args, **kwargs)
        assert len(lineup) == 9 and all(isinstance(c, AdvancedCard) for c in lineup)
        assert isinstance(pitcher, AdvancedCard)
        assert any(line.startswith("hold ") for line in pitcher.header_lines)
        assert len({r.running for r in self._runners}) > 1
        assert all(r.stealing for r in self._runners)
        contexts.append((self.context.year, self.context.league, kwargs["seed"],
                         [c.name for c in lineup], pitcher.name))

    monkeypatch.setattr(game.GameSimulator, "__init__", observe)
    response = simulate(options={option: True for option in matchup.OPTIONS})
    assert response.status_code == 200
    data = response.get_json()
    assert data["pitcher"] == "Rube Walberg" and data["starts"] == 34
    assert data["lineup"][:3] == ["Earle Combs", "Lou Gehrig", "Babe Ruth"]
    names = [*data["lineup"], *data["fielders"].values(), data["pitcher"]]
    assert len(set(names)) == 18 and None not in names
    assert data["half_innings"] == 6480
    assert len(contexts) == 2 * matchup.BATCHES
    assert contexts[:matchup.BATCHES] == contexts[matchup.BATCHES:]
    assert contexts[0][:2] == (1927, "AL")
    baseline, selected = data["baseline"], data["selected"]
    assert baseline["DP"] > 0 and baseline["SB"] > 0
    for event in ("PO", "H&R"):
        assert baseline[event] == 0 < selected[event]
    assert data["run_delta"] == pytest.approx(selected["R"] - baseline["R"])
    assert data["standard_error"] > 0
    repeat = simulate().get_json()
    assert repeat["baseline"] == baseline == repeat["selected"]
    assert repeat["standard_error"] == repeat["run_delta"] == 0
    assert not repeat["fielders"]


def test_fielding_assignments_can_move_a_utility_player():
    from types import SimpleNamespace

    def player(pid, *positions):
        headers = [f"{p}-3" for p in positions]
        return SimpleNamespace(player_id=pid, advanced=SimpleNamespace(header_lines=headers))

    multi = player("a", "ss", "2b")
    short = player("b", "ss")
    traded = player("c", "2b")
    rows = {pid: {"positions": pos, "batting": {"G": 120}, "season_bat_g": 120}
            for pid, pos in [("a", [("SS", 85), ("2B", 35)]),
                             ("b", [("SS", 80)]), ("c", [("2B", 120)])]}
    fielders = matchup._fielders([multi, short, traded], rows, {"c"})
    assert fielders == {"2b": multi, "ss": short}
