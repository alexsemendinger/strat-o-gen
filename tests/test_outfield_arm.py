"""Outfield arm window selection with whole players held out."""

import json
from collections import defaultdict
from statistics import mean

from stratogen import advanced_ratings as ar
from stratogen.benchmark import transcription_cases
from stratogen.lahman import default_db


def _arms():
    """Collect one official arm per outfielder-season across both samples."""
    arms = []
    cases = {case.card_id: case for case in transcription_cases() if case.official}
    for cid, case in sorted(cases.items()):
        if cid.endswith("-orig") and cid.removesuffix("-orig") in cases:
            continue
        if not case.transcription.advanced or case.card_type != "batter":
            continue
        data = json.loads(case.transcription.advanced.path.read_text(encoding="utf-8"))
        for line in data["ratings"].get("fielding") or []:
            if line["pos"].upper() in ("LF", "RF", "CF", "OF") and line.get("arm") is not None:
                stats = case.actual_stats
                arms.append((stats["player_id"], stats["year"], int(line["arm"])))
                break
    return arms


def test_arm_window_with_players_held_out(monkeypatch):
    """23 arms from 14 players. Each player has one vote regardless of
    how many seasons appear. At the original slope of 1.75, every fold
    favors three years: 8 exact, 18 within one, player-weighted MAE 1.000,
    down from 1.971 with one season. Also refitting the slope without the
    held-out player gives 6 exact, 18 within one, MAE 1.143.
    """
    db = default_db()
    arms = _arms()
    default = ar.ARM_SEASONS, ar.ARM_SLOPE
    losses = {}
    for window in (1, 3, 5):
        for slope in (1, 1.25, 1.5, 1.75, 2, 2.25):
            monkeypatch.setattr(ar, "ARM_SEASONS", window)
            monkeypatch.setattr(ar, "ARM_SLOPE", slope)
            errors = defaultdict(list)
            for pid, year, arm in arms:
                errors[pid].append(abs(ar.outfield_arm(db, pid, year) - arm))
            losses[window, slope] = errors

    def loss(model, held_out=None):
        return mean(mean(err) for pid, err in losses[model].items() if pid != held_out)

    assert len(arms) >= 23 and len(losses[default]) >= 14
    assert loss(default) < loss((1, default[1]))
    for refit, exact, max_mae in ((False, 8, 1.0), (True, 6, 1.143)):
        eligible = [model for model in losses if refit or model[1] == default[1]]
        errors = []
        player_maes = []
        for pid in losses[default]:
            best = min(eligible, key=lambda m: loss(m, held_out=pid))
            if not refit:
                assert best == default
            errors.extend(losses[best][pid])
            player_maes.append(mean(losses[best][pid]))
        assert mean(player_maes) <= max_mae
        assert errors.count(0) >= exact
        assert sum(e <= 1 for e in errors) >= 18


def test_arm_uses_only_observed_outfield_seasons():
    class Outfielder:
        def __getattr__(self, name):
            return getattr(default_db(), name)

        def fielding_by_position(self, pid, year):
            if year == 1998:
                return {"LF": {"G": 100, "A": 20, "InnOuts": 2700}}
            if year in (2000, 2010):
                return {"LF": {"G": 120, "A": None, "InnOuts": 3240}}
            return {}

    db = Outfielder()
    assert ar.outfield_arm(db, "fake", 1999) is None  # no outfield this year
    earlier = ar.outfield_arm(db, "fake", 1998)
    assert earlier < 0
    assert ar.outfield_arm(db, "fake", 2000) == earlier
    assert ar.outfield_arm(db, "fake", 2010) == 0
