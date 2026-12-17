"""Optional tactics are isolated from ordinary play and obey base/out rules."""

import pytest

from stratogen.game import (GameSimulator, HalfInning, LeagueContext, Runner,
                            apply_outcome)
from stratogen.model import Card, Split
from stratogen.strategy import Fielder, Strategy


class Dice:
    def __init__(self, *rolls, d20=10):
        self.rolls = iter(rolls)
        self.d20 = d20

    def random(self):
        return next(self.rolls)

    def randint(self, lo, hi):
        assert lo <= self.d20 <= hi
        return self.d20


def play(text, strategy, *, bases=(None, None, None), outs=0, dice=None, **kwargs):
    state = HalfInning(list(bases), outs=outs)
    apply_outcome(state, text, 10, dice or Dice(), strategy=strategy, **kwargs)
    assert state.events["PA"] == 1
    return state


def test_card_defense_uses_shared_outfield_arm_and_appropriate_position():
    card = Card("Utility", "batter", header_lines=["cf-1(-4) e8", "lf-3 e8",
                                                   "c-3(+1) e2, T-1-9(pb-1)"])
    assert Strategy(defense={"LF": card}).defense["lf"] == Fielder(3, arm=-4, error=8)
    assert Fielder.from_card(card, "c") == Fielder(3, arm=1, error=2)
    basic = Card("Short", "batter", header_lines=["shortstop-2"])
    assert Fielder.from_card(basic, "ss") == Fielder(2)
    with pytest.raises(ValueError):
        Strategy(defense={"ss": card})
    with pytest.raises(ValueError):
        Strategy(defense={"dh": Fielder()})
    with pytest.raises(ValueError):
        Fielder(0)


@pytest.mark.parametrize("text,pos", [("GROUNDBALL (ss) X", "ss"), ("CATCH-X", "c"),
                                      ("FLY (rf) X", "rf")])
def test_range_and_errors_resolve_the_correct_x_chance(text, pos):
    good = Strategy(defense={pos: Fielder(1, error=0)})
    bad = Strategy(defense={pos: Fielder(5, error=0)})
    assert play(text, good, dice=Dice(.1, .4)).outs == 1
    assert play(text, bad, dice=Dice(.1)).events["H"] == 1
    shaky = Strategy(defense={pos: Fielder(3, error=20)})
    result = play(text, shaky, dice=Dice(.15))
    assert result.events["E_X"] == result.events["E"] == 1
    assert result.events["H"] == 0 and result.bases == [10, None, None]


def test_arm_only_affects_eligible_extra_base_attempts():
    s = Strategy(defense={"lf": Fielder(3, arm=-4), "rf": Fielder(3, arm=3)})
    assert play("SINGLE (lf)", s, bases=(None, 15, None)).events["XB_try"] == 0
    made = play("SINGLE (rf)", s, bases=(None, 13, None), dice=Dice(d20=16))
    assert made.runs == 1 and made.bases == [10, None, None]
    missed = play("DOUBLE (rf)", s, bases=(13, None, None), dice=Dice(d20=17))
    assert missed.outs == 1 and missed.events["XB_out"] == 1
    assert play("SINGLE* (rf)", s, bases=(None, 17, None)).runs == 0


def test_positioning_has_a_cost_only_while_active():
    held = Strategy(hold=True)
    hit = play("groundball (ss)A++", held, bases=(12, None, 16))
    assert hit.events["H"] == hit.events["position_hit"] == hit.runs == 1
    assert hit.bases == [10, None, 12]
    assert play("groundball (ss)A++", held, bases=(12, 13, None)).outs == 2
    assert play("gb (ss) A+", held, bases=(12, None, None)).outs == 2
    drawn = Strategy(infield_in=True)
    assert play("gb (ss) A++", drawn, bases=(None, None, 16)).runs == 1
    assert play("gb (ss) A++", drawn, bases=(None, None, 16), outs=2).outs == 3
    stop = play("gb (2b) B", drawn, bases=(None, 14, 16))
    assert stop.outs == 1 and stop.runs == 0 and stop.bases == [None, 14, 16]
    force = play("gb (3b) C", drawn, bases=(11, 12, 13), outs=1)
    assert force.outs == 2 and force.bases == [10, 11, 12]
    assert force.events["home_force"] == 1 and force.runs == 0


def test_hit_and_run_contact_and_risks():
    s = Strategy(hit_and_run=True)
    first = (12, None, None)
    a = Card("Contact", "batter", header_lines=["hit & run-A"])
    d = Card("Slugger", "batter", header_lines=["hit & run-D"])
    moved = play("gb (2b) A", s, bases=first, batter=a, dice=Dice(.7))
    assert moved.bases == [None, 12, None] and moved.outs == 1
    assert play("gb (2b) A", s, bases=first, batter=d, dice=Dice(.7)).outs == 2
    hit = play("SINGLE", s, bases=first, dice=Dice(.1))
    assert hit.bases == [10, None, 12]
    assert play("SINGLE*", s, bases=first).bases == [10, 12, None]
    assert play("WALK", s, bases=first).events["SB"] == 0
    safe = play("strikeout", s, bases=first, dice=Dice(.1))
    assert safe.outs == 1 and safe.events["SB"] == 1 and safe.bases[1] == 12
    out = play("strikeout", s, bases=first, outs=1, dice=Dice(.9))
    assert out.events["SO"] == out.events["CS"] == out.events["DP"] == 1
    assert out.outs == 3 and out.bases == [None] * 3
    lined = play("lineout (3b)", s, bases=first)
    assert lined.outs == 2 and lined.events["H&R_DP"] == 1
    assert play("strikeout", s, bases=first, outs=2).events["H&R"] == 0


def _sim(strategy, context, rng):
    pitcher = Card("Pitcher", "pitcher", header_lines=["hold -3"])
    sim = GameSimulator([Card("Hitter", "batter")], pitcher, context=context, strategy=strategy)
    sim.rng = rng
    return sim


def test_pickoff_can_end_inning_before_batter_hits():
    # Two strikeouts and a walk. A pickoff leaves the next batter due up.
    sim = _sim(Strategy(pickoffs=True), LeagueContext(), Dice(0))
    results = iter(["strikeout", "strikeout", "WALK"])
    sim._read_card = lambda card: (next(results), card)
    sim._card_has_hbp = lambda card: False
    assert sim.play_half_inning() == 0
    assert sim._next_batter == sim.totals["PA"] == 3
    assert sim.totals["PO"] == 1 and sim.totals["CS"] == 0


def test_pitcher_and_catcher_influence_steal_and_never_try_twice():
    runner = Runner(17)
    ctx = LeagueContext(steal_attempt=.8, steal_success=.7)
    for strategy, outcome in [(Strategy(), "SB"), (Strategy(hold=True), "CS"),
                              (Strategy(defense={"c": Fielder(2, arm=-4)}), "CS")]:
        state = HalfInning([runner, None, None], fresh=runner)
        sim = _sim(strategy, ctx, Dice(.1, .55, .5))
        sim._before_pitch(state, Runner())
        assert state.events[outcome] == state.events["opp_steal"] == 1
        assert state.fresh is None


def test_hit_and_run_excludes_standalone_steal_and_bunt():
    runner = Runner()
    for wild in (0, 1):
        ctx = LeagueContext(steal_attempt=1, sac_bunt=1, wild_pitch=wild)
        sim = _sim(Strategy(hit_and_run=True), ctx, Dice(.1, .1))
        state = HalfInning([runner, None, None], fresh=runner)
        used = sim._before_pitch(state, Runner())
        assert state.events["opp_steal"] == 0
        # A wild pitch can remove the play before the manager calls it.
        assert used == bool(wild) and state.events["SH"] == wild


def test_empty_strategy_does_not_change_seeded_result_and_calls_are_repeatable():
    cards = [Card("Hitter", "batter"), Card("Pitcher", "pitcher")]
    for card in cards:
        for i, col in enumerate(card.column_numbers):
            text = ("SINGLE", "strikeout", "groundball (ss)A++")[i]
            card.columns[col] = {roll: [Split(1, 20, text)] for roll in range(2, 13)}

    def run(strategy):
        sim = GameSimulator(cards[:1] * 9, cards[1], seed=4, strategy=strategy,
                            context=LeagueContext(steal_attempt=.4))
        return sim.game_rates(500)

    assert run(None) == run(Strategy())
    active = Strategy(pickoffs=True, hold=True, infield_in=True, hit_and_run=True)
    rates = run(active)
    assert rates == run(active)
    assert rates["H&R"] > 0 and rates["position_hit"] > 0
