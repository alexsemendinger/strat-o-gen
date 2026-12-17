"""Extra double plays must use genuine outs and eligible baserunners."""

import random

import pytest

from stratogen.game import (
    GameSimulator, HalfInning, LeagueContext, Runner, ROE_SHARE,
    _context_from_rates, _roe_share, apply_outcome,
)
from stratogen.model import Card


def _caught_state(outs=0, third=None, **kw):
    ctx = LeagueContext(steal_attempt=.95, steal_success=.01, strikeout_cs=1, **kw)
    batter = Card(name="B", card_type="batter", columns={})
    pitcher = Card(name="P", card_type="pitcher", columns={})
    sim = GameSimulator([batter], pitcher, seed=1, context=ctx)
    runner = Runner()
    state = HalfInning(bases=[runner, None, third], fresh=runner, outs=outs)
    assert not sim._before_pitch(state, Runner())
    assert state.events["CS"] == 1 and state.bases[0] is None
    return state, ctx


@pytest.mark.parametrize("outs", [0, 1])
def test_strikeout_and_cs_use_existing_out(outs):
    state, ctx = _caught_state(outs)
    apply_outcome(state, "strikeout", 10, random.Random(1), ctx)
    assert state.outs == outs + 2
    assert state.events["DP"] == state.events["DP_K_CS"] == 1
    assert state.events["SO"] == state.events["CS"] == state.events["PA"] == 1
    assert state.events["GIDP"] == 0
    assert not state.caught_stealing


def test_cs_that_ends_the_inning_is_unpaired():
    state, _ = _caught_state(2)
    assert state.outs == 3 and not state.caught_stealing
    assert state.events["PA"] == state.events["DP"] == 0


def test_intervening_batter_or_pitch_prevents_strikeout_pairing():
    state, ctx = _caught_state()
    apply_outcome(state, "WALK", 10, random.Random(1), ctx)
    apply_outcome(state, "strikeout", 11, random.Random(1), ctx)
    assert state.outs == 2 and state.events["DP"] == 0
    state, ctx = _caught_state(third=10, wild_pitch=1)
    apply_outcome(state, "strikeout", 11, random.Random(1), ctx)
    assert state.outs == 2 and state.events["DP"] == 0
    assert state.events["WP"] == state.runs == 1


@pytest.mark.parametrize("result,kind", [
    ("lineout (ss)", "DP_LINE"), ("flyball (cf)B", "DP_FLY"),
    ("flyball (cf) X", "DP_FLY"),
])
def test_lead_runner_out_on_throw_with_no_sacrifice_or_run(result, kind):
    ctx = LeagueContext(line_double=1, fly_double=1)
    state = HalfInning(bases=[10, 11, 12], outs=1)
    apply_outcome(state, result, 13, random.Random(0), ctx)
    assert state.outs == 3 and state.bases == [10, 11, None]
    assert state.events["DP"] == state.events[kind] == 1
    assert state.runs == state.events["SF"] == state.events["GIDP"] == 0


@pytest.mark.parametrize("result", ["lineout (2b)", "flyball (rf)A"])
def test_catches_require_eligible_runner(result):
    ctx = LeagueContext(line_double=1, fly_double=1)
    for state in (HalfInning(), HalfInning(bases=[10, None, 12], outs=2)):
        outs = state.outs
        apply_outcome(state, result, 11, random.Random(0), ctx)
        assert state.outs == outs + 1 and state.events["DP"] == 0


def test_max_lineout_and_grounders_keep_their_own_rules():
    ctx = LeagueContext(line_double=1, fly_double=1)
    state = HalfInning(bases=[10, 11, None])
    apply_outcome(state, "lo (ss) max", 12, random.Random(0), ctx)
    assert state.events["TP"] == 1 and state.outs == 3
    assert state.events["DP_LINE"] == state.events["DP"] == 0
    state = HalfInning(bases=[10, None, None])
    apply_outcome(state, "groundball (ss)A", 12, random.Random(0), ctx)
    assert state.events["DP"] == state.events["GIDP"] == 1
    assert state.outs == 2


def test_more_total_dp_at_fixed_gidp_never_inflates_grounder_rate():
    def context(dp):
        return _context_from_rates(
            2012, "AL", pa_per_27=38, h=.24, bb=.08, so=.2, hr=.03,
            singles=.16, hbp=.01, gidp=.02, game={"DP": dp, "SB": .6, "CS": .2})

    low, high = context(.76), context(1.0)
    assert low.batter_gb_a == high.batter_gb_a
    assert low.x_double_play == high.x_double_play
    assert 0 == low.line_double < high.line_double <= 1
    assert 0 == low.fly_double < high.fly_double <= 1


def test_error_mix_is_bounded_and_local_to_the_dead_ball_era():
    assert _roe_share(1900) == _roe_share(1920) == _roe_share(None) == ROE_SHARE
    assert 1 > _roe_share(1901) > _roe_share(1911) > _roe_share(1919) > 0
