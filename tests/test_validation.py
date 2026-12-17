"""Guard against malformed samples entering the scoring corpus unnoticed."""

import json

import pytest

from stratogen import card_json as cj
from tools import validate_card as validator


SOURCE = cj.TRANSCRIPTIONS_DIR


def _pipp(side="6col"):
    path = SOURCE / f"som_batter_pipp-wally_1921_{side}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("change,expected", [
    (lambda d: d.pop("grids"), "expected grids"),
    (lambda d: d["grids"].pop(), "expected grids"),
    (lambda d: d["grids"][0].update(vs="RHP"), "expected grids"),
    (lambda d: d["grids"][0].update(vs="LHB"), "expected grids"),
    (lambda d: d["grids"][0].pop("power"), "power N or W"),
    (lambda d: d["grids"][0].update(percent=-1), "0-100"),
    (lambda d: d["grids"][0].update(percent=True), "0-100"),
    (lambda d: d["grids"][0].pop("percent"), "0-100"),
    (lambda d: d["grids"][0].update(percent=24), "sum to 100"),
    (lambda d: d.update(cardType="other"), "cardType"),
    (lambda d: d.update(side="other"), "side must be"),
    (lambda d: d.update(cardId=None), "cardId"),
    (lambda d: d.update(statRecord={"stats": {"AB": None}}), "statRecord"),
    (lambda d: d["player"].update(year=[]), "player.year"),
])
def test_side_metadata(tmp_path, change, expected):
    data = _pipp()
    change(data)
    issues = validator._structure(_save(tmp_path / "sample.json", data))
    assert any(expected in message for message in issues), issues


def test_zero_usage_and_reversed_grids_are_valid(tmp_path):
    data = _pipp()
    data["grids"][0]["percent"], data["grids"][1]["percent"] = 0, 100
    data["grids"].reverse()
    assert not validator._structure(_save(tmp_path / "sample.json", data))


@pytest.mark.parametrize("change,expected", [
    (lambda cols: cols.append(cols[0]), "duplicate column 1"),
    (lambda cols: cols[0]["cells"].append(cols[0]["cells"][0]), "duplicate roll 2"),
    (lambda cols: cols[0]["cells"][0].update(roll=1), "invalid roll 1"),
    (lambda cols: cols[0]["cells"][0].pop("outcomes"), "roll 2: expected a nonempty"),
    (lambda cols: cols[0]["cells"][0].update(outcomes=[]), "roll 2: expected a nonempty"),
    (lambda cols: cols[0]["cells"][0]["outcomes"][0].update(result="unreadable"),
     "roll 2: unrecognized"),
    (lambda cols: cols[0]["cells"][0]["outcomes"][0].update(range=[1]), "invalid d20"),
    (lambda cols: cols[0]["cells"][0]["outcomes"][0].update(range=[1, 10**9]),
     "invalid d20"),
    (lambda cols: cols[0]["cells"][4]["outcomes"][0].update(range=[1, 8]),
     "don't cover 1-20 exactly"),
])
def test_bad_grid_has_matchup_and_location(tmp_path, change, expected):
    data = _pipp()
    change(data["grids"][0]["columns"])
    issues = validator._structure(_save(tmp_path / "sample.json", data))
    assert any("LHP" in msg and "column 1" in msg and expected in msg
               for msg in issues), issues


@pytest.mark.parametrize("change,expected", [
    ({"range": [2, 20]}, "clutch alternate d20"),
    ({"result": "???", "range": [1, 20]}, "unrecognized"),
])
def test_validate_situational_alternate_even_with_a_default(tmp_path, change, expected):
    data = _pipp()
    cell = data["grids"][0]["columns"][0]["cells"][0]
    cell["markers"] = ["upTriangle"]
    cell["outcomes"].append({"result": "SI*", **change})
    issues = validator._structure(_save(tmp_path / "sample.json", data))
    assert any(expected in msg for msg in issues), issues


def test_bad_batch_member_does_not_abort_valid_scores(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cj, "TRANSCRIPTIONS_DIR", tmp_path)
    _save(tmp_path / "basic.json", _pipp("3col"))
    advanced = _save(tmp_path / "advanced.json", _pipp())
    bad = _pipp()
    bad["cardId"] = "bad"
    bad["grids"][0]["columns"][0]["cells"][0].pop("outcomes")
    _save(tmp_path / "bad.json", bad)
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")

    assert validator.main(["--all"]) == 1
    output = capsys.readouterr().out
    assert "FAIL   broken.json" in output and "FAIL   bad.json" in output
    assert "PASS   basic.json, advanced.json" in output and "pippwa01 1921" in output
    # The undated advanced side inherits the basic side's year even if only
    # the advanced file is requested, ignoring unrelated malformed files.
    assert validator.main([str(advanced)]) == 0
    output = capsys.readouterr().out
    assert "PASS   advanced.json" in output and "pippwa01 1921" in output
    assert "FAIL" not in output


@pytest.mark.parametrize("copy_basic,expected", [
    (True, "duplicate 3col"),
    (False, "conflicting year"),
])
def test_conflicting_sides_fail_in_importer_and_tool(
        tmp_path, monkeypatch, capsys, copy_basic, expected):
    monkeypatch.setattr(cj, "TRANSCRIPTIONS_DIR", tmp_path)
    _save(tmp_path / "basic.json", _pipp("3col"))
    other = _pipp("3col" if copy_basic else "6col")
    if not copy_basic:
        other["player"]["year"] = 1922
    _save(tmp_path / "other.json", other)
    with pytest.raises(ValueError, match=expected):
        cj.load_transcriptions(tmp_path)
    assert validator.main(["--all"]) == 1
    output = capsys.readouterr().out
    assert expected in output and "basic.json" in output and "other.json" in output
    assert "PASS" not in output


@pytest.mark.parametrize("name,year,stint", [
    ("Wally Pipp", 1921, "XYZ"),     # nonexistent team
    ("Fernando Abad", 2016, "BOS"),  # all his PA were for Minnesota
])
def test_unusable_stint_does_not_score_entire_season(
        tmp_path, monkeypatch, capsys, name, year, stint):
    monkeypatch.setattr(cj, "TRANSCRIPTIONS_DIR", tmp_path)
    basic = _pipp("3col")
    basic["player"].update(name=name, year=year, stint=stint)
    _save(tmp_path / "basic.json", basic)
    assert validator.main(["--all"]) == 0
    output = capsys.readouterr().out
    assert "CHECK  basic.json" in output and f"stint {stint}" in output
    assert "basic: BA" not in output
