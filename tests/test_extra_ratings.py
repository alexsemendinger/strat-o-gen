"""External 2025 guide ratings are a validation sample, never generator inputs."""

from collections import Counter
from statistics import mean
from zipfile import ZipFile

from stratogen import fielding
from stratogen.lahman import default_db
from tools.check_ratings import bucket, errors, read_guide, read_sample


def test_extra_ratings_join_and_units():
    rows = read_sample()
    assert len(rows) == len({(r["player_id"], r["pos"]) for r in rows}) == 237
    assert len({r["source"] for r in rows}) == 106
    assert {r["year"] for r in rows} == {2025}
    assert {bucket(r["player_id"]) for r in rows} == {0}
    counts = Counter(r["player_id"] for r in rows if r["bunting"])
    assert len(counts) == 106 and set(counts.values()) == {1}
    for row in rows:
        pid, pos = row["player_id"], row["pos"]
        assert pid in counts
        assert 2 <= int(row["source"].removeprefix("2025ML!")) <= 757
        assert pos in dict(default_db().positions(pid, 2025))
        assert 1 <= row["range"] <= 5
        if pos == "C":
            assert row["arm"] is not None and row["throwing"] is not None
            assert row["passed_ball"] is not None


def test_new_range_evidence(monkeypatch):
    """Frozen 2025 sample. With both adjustments, 82 of 237 exact and
    204 within one vs 74 and 200 before. Average the errors per player
    first so players at many positions have no extra weight.
    """
    sample = read_sample()
    losses = errors(sample)
    ranges = losses["range"]
    assert len(ranges) == 106
    observed = [e for es in ranges.values() for e in es]
    assert observed.count(0) >= 82
    assert sum(e <= 1 for e in observed) >= 204

    def mae(values):
        return mean(mean(es) for es in values.values())

    assert mae(ranges) <= 0.836
    for name in ("_CAMEO_GAMES", "_GLOVE_SEASONS"):
        with monkeypatch.context() as m:
            m.setattr(fielding, name, 0)
            assert mae(ranges) < mae(errors(sample)["range"])


def test_unique_name_team_ab_single_stint_join(tmp_path):
    """A tiny worksheet exercises the same XML path used for the full guide."""
    path = tmp_path / "ratings.xlsx"
    strings = ("TM", "Location", "HITTERS", "AB", "B", "FIELDING",
               "NYA", "Judge,A", "D", "rf-2(+1)e2", "NYN", "M")

    def row(n, team, ab, location=""):
        return (f'<row r="{n}"><c r="A{n}" t="s"><v>{team}</v></c>{location}'
                f'<c r="C{n}" t="s"><v>7</v></c><c r="D{n}"><v>{ab}</v></c>'
                f'<c r="AA{n}" t="s"><v>8</v></c><c r="AL{n}" t="s"><v>9</v></c></row>')

    header = "".join(f'<c r="{c}1" t="s"><v>{i}</v></c>'
                     for i, c in enumerate(("A", "B", "C", "D", "AA", "AL")))
    with ZipFile(path, "w") as out:
        out.writestr("xl/workbook.xml", '<workbook><sheet name="2025ML"/></workbook>')
        out.writestr("xl/sharedStrings.xml", "<sst>" + "".join(
            f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        out.writestr("xl/worksheets/sheet1.xml",
                     f'<sheet><row r="1">{header}</row>' + row(2, 6, 541)
                     + row(3, 10, 541) + row(4, 6, 540)
                     + row(5, 6, 541, '<c r="B5" t="s"><v>11</v></c>') + "</sheet>")
    record, = read_guide(path)
    assert record == dict(player_id="judgeaa01", year=2025, pos="RF", range=2,
                          arm=1, e=2, throwing=None, passed_ball=None,
                          bunting="D", source="2025ML!2")
