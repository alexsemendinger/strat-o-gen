"""Card generation: season stats -> chance targets -> laid-out card.

The chance model (validated against the real-card fixtures, e.g. Bonds 2001
carries 22 HR / 41 BB chances and Ryan 1972 carries 47 K chances, all within
~1 chance of this formula):

    card_chances(outcome) = (2 * player_rate - league_rate) * 108

where rates are per effective PA (AB + BB - IBB + HBP + SF). The opposing
average card supplies `league_rate * 108`, so a full 216-chance cycle
reproduces the player's rate exactly. The same formula applies to batter
and pitcher cards; pitcher cards additionally carry exactly 30 X-chart
chances whose hit content depends on the defense.

When a player is *below* league average in a category the formula goes
negative and must be clamped at zero (a card can't carry negative chances).
The lost deficit is redistributed within hit categories to preserve the
total hit rate (and therefore BA); deficits in BB/SO can't be compensated
and are warned about — official SOM cards have the same limitation (a
never-strikes-out player still eats the pitcher card's strikeouts).

Advanced (platoon) cards apply the same formula per matchup grid, with
matchup rates and the player's split from stratogen.platoon, plus two
advanced-game rules: Power-W batters read the pitcher grid's N-HR as
singles (their own grid carries all their homers, so W never clamps), and
batter grids carry HBP as whole chances. The same target code serves
both: batter_targets_from_rates / pitcher_targets_from_rates.
"""

from __future__ import annotations

import random
import re

from .model import (
    AdvancedCard, Card, PlatoonSide, Split, DICE_WEIGHTS, CHANCES_PER_CARD,
    BATTER_COLUMNS, PITCHER_COLUMNS, X_CHANCES_PER_PITCHER_CARD,
    HR, TRIPLE, DOUBLE, SINGLE, WALK, HBP, SO, OUT, XCHANCE,
)
from .simulate import (
    X_SINGLE_RATE, actual_batting_rates, effective_pa, hits_from_stats,
    pitcher_effective_pa,
)
from . import platoon, ratings, splits

# Smallest chance worth placing: a 1-in-20 split of a weight-1 row is 0.05.
_EPSILON = 0.026
# Smallest miss worth a warning: 0.1% of PA (anything less prints as
# "~0.0%") and, when the season's PA are known, about two events.
_WARN_PER_PA = 0.001
_WARN_EVENTS = 1.5
# Below this many PA a season's rates are blended toward the league's (as
# if it had _SHRINK_PA), so a 1-for-1 cup of coffee doesn't print a card
# of 108 singles. Real cards from 65 PA up match the unblended formula.
_SHRINK_PA = splits.MIN_PA


def _miss(per_pa: float, pa: float | None, label: str, direction: str,
          reason: str) -> str | None:
    """'walks will run ~1.2% of PA high (about 7 over his 600 PA): reason',
    or None when the miss is too small to be news."""
    if per_pa < _WARN_PER_PA or (pa and per_pa * pa < _WARN_EVENTS):
        return None
    events = f" (about {per_pa * pa:.0f} over the season)" if pa else ""
    return f"{label} will run ~{per_pa:.1%} of PA {direction}{events}: {reason}"


def _warn(warnings: list[str], message: str | None) -> None:
    if message:
        warnings.append(message)


def _shrink(rates: dict, league_rates: dict, pa: float) -> dict:
    """Blend per-PA rates toward the league's below _SHRINK_PA."""
    k = max(0.0, _SHRINK_PA - pa)
    if not k:
        return dict(rates)
    return {c: (pa * r + k * league_rates.get(c, r)) / (pa + k)
            for c, r in rates.items()}


def _batting_league_rates(league: dict) -> dict:
    return {WALK: league["BB_per_PA"], SO: league["K_per_PA"],
            HR: league["HR_per_PA"], TRIPLE: league["3B_per_PA"],
            DOUBLE: league["2B_per_PA"], SINGLE: league["1B_per_PA"],
            HBP: league.get("HBP_per_PA", 0.0)}


def _small_sample_note(pa: float, unit: str) -> str | None:
    if pa < _SHRINK_PA:
        return (f"small sample: only {pa:.0f} {unit}; the card is blended toward "
                f"league average (as if {_SHRINK_PA}) so a few games can't fill it "
                f"with one result")
    if pa < 100:
        return f"small sample: only {pa:.0f} {unit}"
    return None


def _hbp_note(stats: dict, league: dict, pa: float) -> str | None:
    """Basic cards print no HBP (official ones drop them too), so a
    hit-by-pitch magnet's on-base % runs low in play: say by how much."""
    hbp = stats.get("HBP") or 0
    if hbp / pa - league.get("HBP_per_PA", 0.0) < 0.004:
        return None
    h = hits_from_stats(stats)
    den = (stats.get("AB", 0) + stats.get("BB", 0) + hbp + (stats.get("SF") or 0))
    obp = (h + stats.get("BB", 0) + hbp) / den
    drop = hbp / den
    return (f"{hbp} hit-by-pitches aren't on basic cards (official cards drop "
            f"them too): on-base % will run about {drop:.3f} low in play "
            f"({obp:.3f} -> {obp - drop:.3f}); the advanced side carries them"
            ).replace(" 0.", " .").replace("(0.", "(.")


def _deviation(player_rate: float, league_rate: float) -> tuple[float, float]:
    """(clamped chances, deficit). Deficit > 0 when the formula went negative."""
    raw = (2.0 * player_rate - league_rate) * 108.0
    return (raw, 0.0) if raw >= 0 else (0.0, -raw)


# --- chance targets ---------------------------------------------------------

def impute_unrecorded(rates: dict, stats: dict, league_rates: dict) -> dict:
    """Rates with an unrecorded strikeout count replaced by the league
    rate. A season whose batters' (or a pitcher's) strikeouts weren't kept
    (most Negro-league and some 19th-century lines) stores SO as 0 or a
    partial count; reading that as a real rate would print a card that
    never strikes out. The league rate is the neutral assumption, and the
    card's warnings say so (_missing_data_warnings)."""
    if "SO" in (stats.get("missing") or ()) and SO in league_rates:
        rates = dict(rates)
        rates[SO] = league_rates[SO]
    return rates


def batter_chance_targets(stats: dict, league: dict) -> tuple[dict, list[str]]:
    warnings = []
    pa = effective_pa(stats)
    if pa <= 0:
        raise ValueError("player has no effective plate appearances")
    _warn(warnings, _small_sample_note(pa, "effective PA"))
    _warn(warnings, _hbp_note(stats, league, pa))

    h = hits_from_stats(stats)
    singles = h - stats.get("2B", 0) - stats.get("3B", 0) - stats.get("HR", 0)
    rate = {
        WALK: (stats.get("BB", 0) - stats.get("IBB", 0)) / pa,
        SO: stats.get("SO", 0) / pa,
        HR: stats.get("HR", 0) / pa,
        TRIPLE: stats.get("3B", 0) / pa,
        DOUBLE: stats.get("2B", 0) / pa,
        SINGLE: singles / pa,
    }
    league_rate = _batting_league_rates(league)
    league_rate.pop(HBP)
    rate = impute_unrecorded(rate, stats, league_rate)
    rate = _shrink(rate, league_rate, pa)
    return (batter_targets_from_rates(rate, league_rate, warnings,
                                      pa=max(pa, _SHRINK_PA)), warnings)


def batter_targets_from_rates(rate: dict, league_rate: dict, warnings: list[str],
                              *, weak_power: bool = False,
                              preserve_hr: bool = False,
                              hbp_chances: int = 0,
                              overflow: list | None = None,
                              pa: float | None = None) -> dict:
    """Chance targets for one batter grid from per-PA rates.

    Shared by the basic card and each advanced platoon side. `rate` and
    `league_rate` map WALK/SO/HR/TRIPLE/DOUBLE/SINGLE to per-PA rates
    (league_rate = what the opposing average pitcher grid supplies).
    Warnings are appended to `warnings`; if the line overflows the card,
    the excess chances are appended to `overflow` (when given).

    `weak_power` (advanced Power-W): the opposing pitcher grid's N-HR
    chances read as SINGLE** for this batter, so his own grid carries all
    his home runs (2 * rate * 108, no league subtraction — never clamps)
    and the pitcher's HR chances count against his singles.
    `hbp_chances` (advanced batter sides): whole HBP chances placed as-is.
    `pa`: the plate appearances this grid stands for, to size warnings.
    """
    if weak_power:
        league_rate = dict(league_rate)
        league_rate[SINGLE] = league_rate[SINGLE] + league_rate[HR]
        league_rate[HR] = 0.0
    targets, deficits = {}, {}
    for cat in (WALK, SO, HR, TRIPLE, DOUBLE, SINGLE):
        targets[cat], deficits[cat] = _deviation(rate[cat], league_rate[cat])

    # Redistribute clamped hit deficits to preserve the total hit rate:
    # an excess of league HR/3B/2B coming from the pitcher card is paid for
    # by removing singles from this card (and vice versa).
    xbh_deficit = deficits[HR] + deficits[TRIPLE] + deficits[DOUBLE]
    unpaid = 0.0
    if xbh_deficit > 0:
        take = min(targets[SINGLE], xbh_deficit)
        targets[SINGLE] -= take
        unpaid += xbh_deficit - take
        for cat, label in ((HR, "home runs"), (TRIPLE, "triples"),
                           (DOUBLE, "doubles")):
            _warn(warnings, _miss(
                deficits[cat] / 216, pa, label, "high",
                "below league average and the card can't go negative "
                "(singles were cut to keep total hits)"))
    if deficits[SINGLE] > 0 or (preserve_hr and unpaid):
        remaining = deficits[SINGLE]
        if preserve_hr:
            remaining += unpaid
            unpaid = 0.0
        # Advanced grids can always carry the batter's own homers. A
        # singles floor must not silently erase them on low-average cards.
        for cat in ((DOUBLE, TRIPLE) if preserve_hr else (DOUBLE, TRIPLE, HR)):
            take = min(targets[cat], remaining)
            targets[cat] -= take
            remaining -= take
            if cat == HR and take > 1e-9:
                warnings.append("home runs reduced to preserve total hits because "
                                "the opposing card supplies too many singles")
        unpaid += remaining
    if unpaid / 216 >= _WARN_PER_PA and (preserve_hr or not pa
                                         or unpaid / 216 * pa >= _WARN_EVENTS):
        warnings.append(
            f"hit total runs high (~{unpaid / 216:.1%} of PA): the opposing "
            f"pitcher supplies too many hits to match the season line")
    for cat, label in ((WALK, "walks"), (SO, "strikeouts")):
        _warn(warnings, _miss(deficits[cat] / 216, pa, label, "high",
                              "player is below league average and the card "
                              "can't go negative"))

    if hbp_chances:
        targets[HBP] = float(hbp_chances)  # whole chances
    non_out = sum(targets.values())
    if non_out > CHANCES_PER_CARD:
        if overflow is not None:
            overflow.append(non_out - CHANCES_PER_CARD)
        if HBP in targets:  # scaled too, but kept whole
            targets[HBP] = float(int(targets[HBP] * CHANCES_PER_CARD / non_out))
        fixed = targets.get(HBP, 0)
        rest = non_out - hbp_chances
        if preserve_hr and fixed + targets[HR] <= CHANCES_PER_CARD:
            fixed += targets[HR]
            rest -= targets[HR]
            adjustable = {k: v for k, v in targets.items() if k not in (HBP, HR)}
        else:
            adjustable = {k: v for k, v in targets.items() if k != HBP}
        scale = (CHANCES_PER_CARD - fixed) / rest if rest else 0.0
        _scaled_warnings(adjustable, scale, pa, warnings)
        targets.update({k: v * scale for k, v in adjustable.items()})
        non_out = CHANCES_PER_CARD
    targets[OUT] = CHANCES_PER_CARD - non_out
    return targets


def pitcher_chance_targets(stats: dict, league: dict) -> tuple[dict, list[str]]:
    warnings = []
    rate_bb, rate_k, rate_hr, rate_h = _pitching_rates(stats, league, warnings)
    pa = pitcher_effective_pa(stats, league)
    extra = None
    if DOUBLE in stats and TRIPLE in stats and pa >= _SHRINK_PA:
        extra = {k: stats[k] / pa for k in (DOUBLE, TRIPLE)}
    targets = pitcher_targets_from_rates(
        rate_bb, rate_k, rate_hr, rate_h, league, warnings,
        extra_bases=extra, pa=max(pa, _SHRINK_PA))
    return targets, warnings


def _pitching_rates(stats: dict, league: dict,
                    warnings: list[str]) -> tuple[float, ...]:
    """(BB, SO, HR, H) per effective batter faced
    (simulate.pitcher_effective_pa); warns about estimated or small samples."""
    tbf_eff = pitcher_effective_pa(stats, league)
    if tbf_eff <= 0:
        raise ValueError("pitcher has no batters faced")
    if not stats.get("TBF"):
        warnings.append("batters faced not recorded this season: estimated "
                        "from innings, hits, walks and hit batsmen")
    _warn(warnings, _small_sample_note(tbf_eff, "batters faced"))

    rates = {WALK: (stats.get("BB", 0) - stats.get("IBB", 0)) / tbf_eff,
             SO: stats.get("SO", 0) / tbf_eff,
             HR: stats.get("HR", 0) / tbf_eff,
             "H": stats.get("H", 0) / tbf_eff}
    lg = {WALK: league["BB_per_PA"], SO: league["K_per_PA"],
          HR: league["HR_per_PA"], "H": league["H_per_PA"]}
    if "HR" in (stats.get("missing") or ()):
        rates[HR] = lg[HR]
        warnings.append("home runs allowed not recorded this season: the card "
                        "assumes the league rate")
    rates = impute_unrecorded(rates, stats, lg)
    rates = _shrink(rates, lg, tbf_eff)
    return rates[WALK], rates[SO], rates[HR], rates["H"]


def pitcher_targets_from_rates(rate_bb: float, rate_k: float, rate_hr: float,
                               rate_h: float, league: dict, warnings: list[str],
                               *, weak_share: float = 0.0,
                               reserve_homers: bool = False,
                               extra_bases: dict | None = None,
                               overflow: list | None = None,
                               pa: float | None = None) -> dict:
    """Chance targets for one pitcher grid from per-batter rates.

    Shared by the basic card and each advanced platoon side. `league`
    holds the rates the opposing average batter grid supplies (the keys
    of LahmanDB.league_batting). Warnings are appended to `warnings`; if
    the line overflows the card, the excess chances are appended to
    `overflow` (when given).

    `weak_share` (advanced sides): the share of this matchup's PA taken by
    Power-W batters, against whom this grid's N-HR chances read as
    singles. See _amplify_n_hr for the exact accounting. `pa`: the batters
    faced this grid stands for, to size warnings.
    """
    targets = {}
    targets[WALK], d_bb = _deviation(rate_bb, league["BB_per_PA"])
    targets[SO], d_k = _deviation(rate_k, league["K_per_PA"])
    targets[HR], d_hr = _deviation(rate_hr, league["HR_per_PA"])
    for deficit, label in ((d_bb, "walks"), (d_k, "strikeouts")):
        _warn(warnings, _miss(deficit / 216, pa, label, "high",
                              "pitcher is better than league average and the "
                              "card can't go negative"))
    if not weak_share:   # advanced sides: _amplify_n_hr accounts for HR
        _warn(warnings, _miss(d_hr / 216, pa, "home runs allowed", "high",
                              "pitcher allowed fewer than league average and "
                              "the card can't go negative"))

    # Total hits the card must yield, X-chart singles included.
    total_hits, d_h = _deviation(rate_h, league["H_per_PA"])
    _warn(warnings, _miss(d_h / 216, pa, "hits allowed", "high",
                          "pitcher allows far fewer hits than league average "
                          "and the card can't go negative"))

    # The X block is normally 30 chances, but an extreme card may not have
    # room for it: a modern strikeout reliever's line can overflow the card
    # (each X chance costs 1 - X_SINGLE_RATE of capacity beyond the hits it
    # absorbs), and a pitcher who allowed fewer hits than the block's own
    # X_SINGLE_RATE singles can't carry all 30 without allowing hits he
    # never did. Shrink it before resorting to scaling.
    committed = targets[WALK] + targets[SO] + total_hits
    x_room = int((CHANCES_PER_CARD - committed) / (1.0 - X_SINGLE_RATE))
    # Real splits can put a season's homers almost entirely on the
    # lower-hit grid. Reserve room for them before allocating X singles.
    reserved = 0.0
    if reserve_homers:
        reserved = max(targets[HR], _n_hr_target(rate_hr, league, weak_share))
    x_hit_room = int((total_hits - reserved) / X_SINGLE_RATE + 1e-9)
    x_block = max(0, min(X_CHANCES_PER_PITCHER_CARD, x_room, x_hit_room))
    if x_block < X_CHANCES_PER_PITCHER_CARD:
        why = ("to fit the card" if x_room <= x_hit_room else
               "so its singles don't exceed the hits he allowed")
        warnings.append(
            f"extreme stat line: X-chart block reduced to {x_block} chances "
            f"(normally {X_CHANCES_PER_PITCHER_CARD}) {why}")
    x_hits = x_block * X_SINGLE_RATE
    regular_hits = total_hits - x_hits          # >= 0 by the cap above
    if targets[HR] > regular_hits:
        # A homer-prone pitcher's home runs plus the X block's singles can
        # overflow his hit total. Real cards keep the home runs (Reed 2017's
        # Boston card: 6.75 HR chances, the full X block, no other hits) and
        # let the hits run high, so the card does too.
        excess = targets[HR] - regular_hits
        _warn(warnings, _miss(excess / 216, pa, "hits allowed", "high",
                              "his home runs and the X-chart block's singles "
                              "alone exceed the hits he allowed"))
    # 2B/3B allowed aren't tracked historically, so every non-HR hit the
    # card yields (X-chart singles included) follows the league's 1B/2B/3B
    # mix; the X block only ever yields singles, so its hits come out of
    # the singles share alone (a league-average line reproduces
    # average_pitcher_chances exactly).
    non_hr = max(0.0, total_hits - targets[HR])
    lg_non_hr = league["1B_per_PA"] + league["2B_per_PA"] + league["3B_per_PA"]
    targets[SINGLE] = non_hr * (league["1B_per_PA"] / lg_non_hr) - x_hits
    targets[DOUBLE] = non_hr * (league["2B_per_PA"] / lg_non_hr)
    targets[TRIPLE] = non_hr * (league["3B_per_PA"] / lg_non_hr)
    for cat in (DOUBLE, TRIPLE):   # too few singles for the X block's hits
        take = min(targets[cat], max(0.0, -targets[SINGLE]))
        targets[cat] -= take
        targets[SINGLE] += take
    targets[SINGLE] = max(0.0, targets[SINGLE])
    if weak_share > 0:
        _amplify_n_hr(targets, rate_hr, league, weak_share, warnings)

    if extra_bases is not None:
        # Match recorded doubles and triples with the hits left after
        # X singles and N-HR. Neither total hits nor HR should change.
        available = sum(targets[c] for c in (SINGLE, DOUBLE, TRIPLE))
        for cat in (TRIPLE, DOUBLE):
            want, _ = _deviation(extra_bases[cat], league[cat + "_per_PA"])
            targets[cat] = min(available, want)
            available -= targets[cat]
        targets[SINGLE] = available

    targets[XCHANCE] = float(x_block)
    non_out = sum(targets.values())
    if non_out > CHANCES_PER_CARD:
        if overflow is not None:
            overflow.append(non_out - CHANCES_PER_CARD)
        scale = (CHANCES_PER_CARD - targets[XCHANCE]) / (non_out - targets[XCHANCE])
        _scaled_warnings(targets, scale, pa, warnings, pitcher=True)
        targets = {cat: (t * scale if cat != XCHANCE else t)
                   for cat, t in targets.items()}
        non_out = CHANCES_PER_CARD
    targets[OUT] = CHANCES_PER_CARD - non_out
    return targets


def _scaled_warnings(targets: dict, scale: float, pa: float | None,
                     warnings: list[str], pitcher: bool = False) -> None:
    """A line too big for 108 chances is scaled down: say which results
    run low, and by how much."""
    lost = {label: sum(targets.get(c, 0.0) for c in cats) * (1.0 - scale) / 216
            for label, cats in (("walks", (WALK,)), ("strikeouts", (SO,)),
                                ("hits allowed" if pitcher else "hits",
                                 (HR, TRIPLE, DOUBLE, SINGLE)))}
    named = [_miss(v, pa, label, "low", "extreme stat line, chances scaled "
                   "to fit the card") for label, v in lost.items()]
    named = [m for m in named if m]
    warnings.extend(named or ["extreme stat line: chances scaled to fit the card"])


# Largest Power-W share the N-HR amplification honors (1/(1-w) <= 4). In
# dead-ball leagues nearly every hitter is Power-W, so exactness would
# need absurd N-HR counts that only the rare N hitter ever sees; past
# this point pitcher home runs mostly come off batter cards (warned).
MAX_WEAK_SHARE = 0.75
_HR_WARN = 0.0005  # per PA; smaller misses round to "0.0%" and aren't news


def _n_hr_target(rate_hr, league, weak_share):
    lg_hr = league["HR_per_PA"]
    w = min(weak_share, MAX_WEAK_SHARE)
    return max(0.0, (lg_hr + 2.0 * (rate_hr - lg_hr) / (1.0 - w)) * 108.0)


def _amplify_n_hr(targets: dict, rate_hr: float, league: dict,
                  weak_share: float, warnings: list[str]) -> None:
    """Exact HR accounting for a pitcher grid against Power-W batters.

    A pitcher grid's N-HR chances are homers only against Power-N
    batters (share 1 - w); against Power-W batters they read as singles.
    Power-W batters' own grids carry all of their home runs, so the
    average batter grid in this matchup carries 108 * lg_HR * (1 + w) HR
    chances (N batters (2r - lg) * 108, W batters 2r * 108, PA-weighted),
    while the average pitcher grid keeps 108 * lg_HR N-HR — the reference
    batter grids are built against, so the league closes exactly. The
    pitcher's HR rate against that population is reproduced when

        N-HR = 108 * lg_HR + 216 * (rate_hr - lg_HR) / (1 - w)

    i.e. his deviation from the average pitcher is amplified by 1/(1-w)
    because only N batters can read it. Total hits stay those of the
    basic formula: N-HR chances above the basic HR target come out of
    singles (they are the singles W batters read off them), and N-HR
    below it go back to singles. The amplification is capped at
    MAX_WEAK_SHARE.
    """
    lg_hr = league["HR_per_PA"]
    want = _n_hr_target(rate_hr, league, weak_share)
    extra = want - targets[HR]
    if extra <= 0:
        targets[HR] += extra
        targets[SINGLE] -= extra
    else:  # if singles run out, doubles/triples pay; beyond that it's lost
        for cat in (SINGLE, DOUBLE, TRIPLE):
            take = min(targets[cat], extra)
            targets[cat] -= take
            targets[HR] += take
            extra -= take
    # What this grid actually yields against the matchup's batters:
    effective = (108.0 * lg_hr * (1.0 + weak_share)
                 + (1.0 - weak_share) * targets[HR]) / 216.0
    off = effective - rate_hr
    if off >= _HR_WARN:
        warnings.append(
            f"home runs allowed will run ~{off:.1%} of PA high: Power-W hitters "
            f"carry their own homers and the card can't go negative")
    elif -off >= _HR_WARN:
        warnings.append(
            f"home runs allowed will run ~{-off:.1%} of PA low: the grid "
            f"can't fit enough home runs after allowing for Power-W batters")


def average_batter_chances(league: dict) -> dict:
    """Chance content of a league-average batter card (no layout needed)."""
    targets = {
        WALK: league["BB_per_PA"] * 108,
        SO: league["K_per_PA"] * 108,
        HR: league["HR_per_PA"] * 108,
        TRIPLE: league["3B_per_PA"] * 108,
        DOUBLE: league["2B_per_PA"] * 108,
        SINGLE: league["1B_per_PA"] * 108,
    }
    targets[OUT] = CHANCES_PER_CARD - sum(targets.values())
    return targets


def average_pitcher_chances(league: dict) -> dict:
    """Chance content of a league-average pitcher card, X block included."""
    x_hits = X_CHANCES_PER_PITCHER_CARD * X_SINGLE_RATE
    targets = {
        WALK: league["BB_per_PA"] * 108,
        SO: league["K_per_PA"] * 108,
        HR: league["HR_per_PA"] * 108,
        TRIPLE: league["3B_per_PA"] * 108,
        DOUBLE: league["2B_per_PA"] * 108,
        SINGLE: max(0.0, league["1B_per_PA"] * 108 - x_hits),
        XCHANCE: float(X_CHANCES_PER_PITCHER_CARD),
    }
    targets[OUT] = CHANCES_PER_CARD - sum(targets.values())
    return targets


def average_advanced_batter_chances(cell_league: dict,
                                    weak_share: float = 0.0) -> dict:
    """Average advanced batter grid in one matchup (cell_league from
    PlatoonContext.cell_league), as the PA-weighted mean of the grids the
    advanced generator builds: Power-N grids carry (2r - lg) * 108 HR,
    Power-W grids 2r * 108 HR with the pitcher's N-HR taken out of their
    singles, so the mean carries 108 * lg_HR * (1 + w) HR and
    108 * (lg_1B - w * lg_HR) singles. Pitcher grids carry no HBP, so the
    batter grids supply all of it (2 * lg_HBP * 108)."""
    lg = cell_league
    targets = {
        WALK: lg["BB_per_PA"] * 108,
        SO: lg["K_per_PA"] * 108,
        HR: lg["HR_per_PA"] * 108 * (1.0 + weak_share),
        TRIPLE: lg["3B_per_PA"] * 108,
        DOUBLE: lg["2B_per_PA"] * 108,
        SINGLE: (lg["1B_per_PA"] - weak_share * lg["HR_per_PA"]) * 108,
        HBP: 2.0 * lg.get("HBP_per_PA", 0.0) * 108,
    }
    targets[OUT] = CHANCES_PER_CARD - sum(targets.values())
    return targets


def average_advanced_pitcher_chances(cell_league: dict) -> dict:
    """Average advanced pitcher grid in one matchup: the basic average
    pitcher card at the matchup's rates (its HR chances print as N-HR)."""
    return average_pitcher_chances(cell_league)


# --- advanced (platoon) cards --------------------------------------------------

def _lahman_hand(stats: dict, key: str) -> str | None:
    pid = stats.get("player_id")
    if not pid:
        return None
    from .lahman import default_db
    return default_db().player_info(pid).get(key)


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def merge_side_warnings(by_side: dict[str, list[str]]) -> list[str]:
    """Label per-side warnings with their side and merge the ones both
    sides share: "vs LHP/RHP: walks will run ~1.2%/0.8% of PA high ..."."""
    groups: dict[str, dict[str, str]] = {}
    for side, msgs in by_side.items():
        for msg in msgs:
            groups.setdefault(_NUMBER.sub("#", msg), {}).setdefault(side, msg)
    out = []
    for per_side in groups.values():
        sides = "/".join(per_side)
        msgs = list(per_side.values())
        slots = iter(zip(*(_NUMBER.findall(m) for m in msgs)))
        merged = _NUMBER.sub(
            lambda _m: "/".join(dict.fromkeys(next(slots))), msgs[0])
        out.append(f"vs {sides}: {merged}")
    return out


# Split strengths tried, strongest first, when an extreme stat line won't
# fit one grid (the same-handed grid of a 52%-strikeout reliever needs more
# than 108 chances). Narrowing the split (factors ** strength) moves the
# excess to the other grid while the share-weighted line stays exact.
_SPLIT_STRENGTHS = (1.0, 0.75, 0.5, 0.25, 0.0)


def _fit_split(build, observed=None):
    """Pick the strongest split that loses the fewest chances to card
    overflow. build(strength) -> (targets by side, warnings by side,
    share-weighted overflow in chances, power by side, categories moved)."""
    best = None
    for strength in _SPLIT_STRENGTHS:
        result = build(strength)
        if best is None or result[2] < best[1][2] - 1e-9:
            best = (strength, result)
        if result[2] <= 0:
            break
    strength, (targets, side_warnings, _overflow, power, moved) = best
    notes = []
    if strength < 1.0:
        base = "observed split" if observed else "league norm"
        notes.append(f"platoon split narrowed to {strength:.0%} of the {base} "
                     "so the grids fit 108 chances")
    if moved:
        notes.append("some results shifted between grids to keep the season "
                     "totals when the opposing card supplies too many "
                     f"({', '.join(moved)})")
    return targets, side_warnings, notes, power


def generate_advanced_batter_card(
        stats: dict, league: dict,
        position_ratings: list[tuple[str, int, int]] | None = None,
        *, bats: str | None = None, context=None, observed: splits.Splits | None = None,
        ) -> tuple[AdvancedCard, list[str]]:
    """Generate the advanced (platoon) side of a batter card.

    Each grid reproduces the batter's estimated rate in its matchup
    exactly against the matchup's average pitcher grid (see
    stratogen.platoon): `bats` defaults to the Lahman People record,
    `context` to platoon.league_context(league). Power-W grids carry all
    of the batter's homers; both grids carry his HBP as whole chances.
    Returns (card, warnings).
    """
    warnings = []
    pa = effective_pa(stats)
    if pa <= 0:
        raise ValueError("player has no effective plate appearances")
    _warn(warnings, _small_sample_note(pa, "effective PA"))
    ctx = context or platoon.league_context(league)
    hand = platoon.batting_hand(bats or _lahman_hand(stats, "bats"))
    if hand == "?":
        warnings.append("batting hand unknown: treated as right-handed")
        hand = "R"

    league_rates = _batting_league_rates(league)
    rates = _shrink(impute_unrecorded(actual_batting_rates(stats), stats,
                                      league_rates), league_rates, pa)
    s_lhp = observed.share if observed else platoon.printed_share(platoon.batter_lhp_share(
        hand, pa, ctx, stats.get("start_rate")))
    shares = {"L": s_lhp, "R": 1.0 - s_lhp}
    # Pitcher grids carry no HBP, so the batter's grids carry all of his.
    hbp = int(round(2.0 * rates[HBP] * 108))
    cells = {p: ctx.cell_league(p, platoon.effective_hand(hand, p))
             for p in platoon.HANDS}
    totals = {c: rates[c] for c in platoon.PLATOON_CATEGORIES}

    def build(strength):
        split = platoon.split_rates(totals, platoon.soften(ctx.batter_factors(hand),
                                                          strength), shares)
        if observed:
            split = observed.rates(totals, split, strength)
        power = {p: platoon.power_rating(split[p][HR], cells[p]["HR_per_PA"])
                 for p in platoon.HANDS}
        moved = []
        hbp_by_side = dict.fromkeys(shares, hbp)
        if observed:
            hbp_by_side = splits.whole_hbp(split, shares, rates[HBP], pa)
            floors = {}
            for p, cell in cells.items():
                floors[p] = {k: v / 2 for k, v in _batting_league_rates(cell).items()
                             if k not in (HR, HBP)}
                if power[p] == "W":
                    floors[p][SINGLE] += cell["HR_per_PA"] / 2
            moved = splits.balance_batter_hits(split, shares, floors)
        targets, side_warnings, lost = {}, {}, 0.0
        for p in platoon.HANDS:
            cell, r = cells[p], split[p]
            league_rate = {WALK: cell["BB_per_PA"], SO: cell["K_per_PA"],
                           HR: cell["HR_per_PA"], TRIPLE: cell["3B_per_PA"],
                           DOUBLE: cell["2B_per_PA"], SINGLE: cell["1B_per_PA"]}
            side_warnings[f"{p}HP"], overflow = [], []
            targets[p] = batter_targets_from_rates(
                r, league_rate, side_warnings[f"{p}HP"],
                weak_power=(power[p] == "W"), preserve_hr=True, hbp_chances=hbp_by_side[p],
                overflow=overflow, pa=shares[p] * max(pa, _SHRINK_PA))
            lost += shares[p] * sum(overflow)
        return targets, side_warnings, lost, power, moved

    targets, side_warnings, notes, power = _fit_split(build, observed)
    name = stats.get("name", "UNKNOWN").upper()
    display = _batting_display_stats(stats)
    header = ratings.batter_header_lines(stats, position_ratings or [])
    profile = hit_profile(stats, catcher=_is_catcher(position_ratings))
    profile["advanced_grounders"] = advanced_grounders(profile, league, "batter")
    sides = []
    for p in platoon.HANDS:
        card = layout_card(
            targets[p], card_type="batter", name=name, year=stats.get("year"),
            team=stats.get("team"), stats=display, header_lines=header,
            profile=profile, seed_extra=f"advanced vs {p}HP")
        sides.append(PlatoonSide(vs=f"{p}HP", share=shares[p], card=card,
                                 power=power[p]))
    warnings = (_missing_data_warnings(stats, "batter", league)
                + list(ctx.warnings) + warnings + notes
                + merge_side_warnings(side_warnings))
    return AdvancedCard(name=name, card_type="batter", hand=hand,
                        team=stats.get("team"), year=stats.get("year"),
                        header_lines=header, stats=display,
                        sides=sides), warnings


def generate_advanced_pitcher_card(
        stats: dict, league: dict, fielding_rating: int = 3,
        *, throws: str | None = None, context=None, observed: splits.Splits | None = None,
        ) -> tuple[AdvancedCard, list[str]]:
    """Generate the advanced (platoon) side of a pitcher card.

    One grid per batter hand (switch hitters bat opposite the pitcher),
    each with the usual 30-chance X block and home runs printed N-HR.
    N-HR chances are amplified for the Power-W hitters who can't read
    them (see _amplify_n_hr), so the pitcher's line is reproduced against
    the matchup's real mix of N and W batters. Returns (card, warnings).
    """
    warnings = []
    rate_bb, rate_k, rate_hr, rate_h = _pitching_rates(stats, league, warnings)
    tbf = max(pitcher_effective_pa(stats, league), _SHRINK_PA)
    ctx = context or platoon.league_context(league)
    hand = platoon.throwing_hand(throws or _lahman_hand(stats, "throws"))
    if hand == "?":
        warnings.append("throwing hand unknown: treated as right-handed")
        hand = "R"

    s_lhb = observed.share if observed else platoon.printed_share(platoon.pitcher_lhb_share(
        hand, ctx, platoon.relief_share(stats, ctx.innings_per_start)))
    shares = {"L": s_lhb, "R": 1.0 - s_lhb}
    totals = {WALK: rate_bb, SO: rate_k, HR: rate_hr, "H": rate_h}
    if observed:
        totals[DOUBLE] = (observed.left.doubles + observed.right.doubles) / tbf
        totals[TRIPLE] = (observed.left.triples + observed.right.triples) / tbf

    def build(strength):
        split = platoon.split_rates(totals, platoon.soften(ctx.pitcher_factors(hand),
                                                          strength), shares)
        moved = []
        if observed:
            split = observed.rates(totals, split, strength)
            floors = {}
            for h in platoon.HANDS:
                cell = ctx.cell_league(hand, h)
                floors[h] = {WALK: cell["BB_per_PA"] / 2, SO: cell["K_per_PA"] / 2,
                             DOUBLE: cell["2B_per_PA"] / 2, TRIPLE: cell["3B_per_PA"] / 2,
                             HR: cell["HR_per_PA"] * (1 + ctx.weak_share[hand, h]) / 2}
            moved = splits.respect_floors(split, shares, floors)
            # A home run is a hit even when a W hitter reads it as a
            # single. Reserve its full cost in the grid's hit budget.
            hits = {}
            for h in platoon.HANDS:
                cell = ctx.cell_league(hand, h)
                hr = split[h][HR]
                needed = max(_deviation(hr, cell["HR_per_PA"])[0],
                             _n_hr_target(hr, cell, ctx.weak_share[hand, h]))
                hits[h] = {"H": cell["H_per_PA"] / 2 + needed / 216}
            moved += splits.respect_floors(split, shares, hits)
        targets, side_warnings, lost = {}, {}, 0.0
        for h in platoon.HANDS:
            r = split[h]
            side_warnings[f"{h}HB"], overflow = [], []
            targets[h] = pitcher_targets_from_rates(
                r[WALK], r[SO], r[HR], r["H"], ctx.cell_league(hand, h),
                side_warnings[f"{h}HB"], weak_share=ctx.weak_share[(hand, h)],
                reserve_homers=bool(observed), extra_bases=r if observed else None,
                overflow=overflow, pa=shares[h] * tbf)
            lost += shares[h] * sum(overflow)
        return targets, side_warnings, lost, {}, moved

    targets, side_warnings, notes, _ = _fit_split(build, observed)
    name = stats.get("name", "UNKNOWN").upper()
    display = _pitching_display_stats(stats)
    header = ratings.pitcher_header_lines(stats, fielding_rating)
    profile = pitcher_hit_profile(stats, league)
    profile["advanced_grounders"] = advanced_grounders(profile, league, "pitcher")
    sides = []
    for h in platoon.HANDS:
        card = layout_card(
            targets[h], card_type="pitcher", name=name, year=stats.get("year"),
            team=stats.get("team"), stats=display, header_lines=header,
            profile=profile, seed_extra=f"advanced vs {h}HB", hr_text="N-HR")
        sides.append(PlatoonSide(vs=f"{h}HB", share=shares[h], card=card))
    warnings = (_missing_data_warnings(stats, "pitcher", league)
                + list(ctx.warnings) + warnings + notes
                + merge_side_warnings(side_warnings))
    return AdvancedCard(name=name, card_type="pitcher", hand=hand,
                        team=stats.get("team"), year=stats.get("year"),
                        header_lines=header, stats=display,
                        sides=sides), warnings


# --- layout -----------------------------------------------------------------

# Row orders: center-out (common rows first) and edge-in (rare rows first).
_CENTER_OUT = (7, 6, 8, 5, 9, 4, 10, 3, 11, 2, 12)
_EDGE_IN = tuple(reversed(_CENTER_OUT))

# The X-chart block of a real pitcher card: 30 chances on fixed fielders.
# 42 of the 47 official real pitcher grids (basic and advanced sides) carry
# exactly this budget; the other five are bigger blocks for extreme
# relievers that contain it. Infielders and the pitcher read GROUNDBALL (pos) X,
# outfielders FLYBALL (pos) X, the catcher's chances CATCHER'S CARD X.
X_BUDGET = {"ss": 7, "2b": 6, "3b": 3, "c": 3, "cf": 3, "1b": 2,
            "lf": 2, "p": 2, "rf": 2}
_X_OUTFIELD = {"lf", "cf", "rf"}

# The cell layouts (column, dice sum, fielder) of the 32 distinct standard
# X blocks on the official real cards; a card uses one of them, chosen per
# player, so its X chances sit where real cards put them.
_X_TEMPLATES = (
    ((4, 3, "rf"), (4, 4, "cf"), (4, 6, "2b"), (4, 10, "3b"), (4, 11, "lf"), (4, 12, "2b"),
     (5, 3, "1b"), (5, 4, "ss"), (5, 5, "ss"), (5, 10, "c"), (5, 11, "p")),   # Colon 2016
    ((4, 2, "2b"), (4, 3, "1b"), (4, 10, "cf"), (4, 11, "p"), (4, 12, "c"), (5, 3, "ss"),
     (5, 6, "ss"), (5, 8, "2b"), (5, 10, "3b"), (5, 11, "c"), (6, 3, "rf"), (6, 11, "lf")),  # Kirby 1975
    ((4, 3, "1b"), (4, 4, "2b"), (4, 9, "ss"), (4, 10, "2b"), (4, 11, "3b"), (5, 2, "3b"),
     (5, 3, "p"), (5, 4, "c"), (5, 10, "cf"), (5, 11, "rf"), (6, 4, "ss"), (6, 11, "lf")),  # Ryan 1972
    ((4, 3, "lf"), (4, 7, "2b"), (4, 11, "1b"), (4, 12, "c"), (5, 2, "ss"), (5, 3, "p"),
     (5, 10, "3b"), (5, 11, "c"), (6, 4, "cf"), (6, 7, "ss"), (6, 11, "rf")),   # Seaver 1969
    ((4, 4, "3b"), (4, 5, "ss"), (4, 7, "2b"), (4, 10, "ss"), (4, 11, "rf"), (5, 3, "lf"),
     (5, 4, "c"), (5, 11, "1b"), (6, 3, "p"), (6, 10, "cf")),                   # Bruney 2008
    ((4, 3, "rf"), (4, 9, "ss"), (4, 10, "ss"), (5, 3, "p"), (5, 4, "c"), (5, 8, "2b"),
     (5, 10, "3b"), (5, 11, "1b"), (5, 12, "2b"), (6, 2, "lf"), (6, 10, "cf"), (6, 12, "lf")),
    ((4, 7, "2b"), (5, 3, "p"), (5, 4, "c"), (5, 10, "ss"), (5, 11, "1b"), (6, 3, "lf"),
     (6, 4, "3b"), (6, 9, "ss"), (6, 10, "cf"), (6, 11, "rf")),                 # Capuano 2014
    ((4, 4, "cf"), (5, 3, "rf"), (5, 4, "c"), (5, 7, "2b"), (5, 9, "ss"), (5, 10, "ss"),
     (5, 11, "lf"), (5, 12, "1b"), (6, 3, "p"), (6, 4, "3b"), (6, 12, "1b")),   # Drysdale 1965
    ((4, 3, "1b"), (4, 4, "cf"), (4, 10, "3b"), (4, 11, "p"), (5, 4, "ss"), (5, 10, "c"),
     (6, 3, "rf"), (6, 5, "ss"), (6, 7, "2b"), (6, 11, "lf")),                  # Gibson 1994
    ((4, 3, "p"), (4, 4, "3b"), (4, 12, "1b"), (5, 3, "lf"), (5, 4, "cf"), (5, 10, "c"),
     (5, 12, "1b"), (6, 3, "rf"), (6, 4, "ss"), (6, 5, "ss"), (6, 7, "2b")),
    ((4, 5, "ss"), (4, 7, "2b"), (4, 10, "cf"), (4, 11, "rf"), (5, 3, "lf"), (5, 4, "3b"),
     (5, 10, "ss"), (5, 11, "1b"), (6, 3, "p"), (6, 4, "c")),                   # Mendoza 2001
    ((4, 3, "rf"), (4, 4, "ss"), (4, 5, "ss"), (5, 3, "p"), (5, 4, "3b"), (5, 12, "1b"),
     (6, 3, "lf"), (6, 4, "c"), (6, 7, "2b"), (6, 10, "cf"), (6, 12, "1b")),
    ((4, 3, "1b"), (4, 4, "cf"), (4, 10, "3b"), (4, 11, "p"), (5, 4, "ss"), (5, 5, "ss"),
     (5, 10, "c"), (6, 3, "rf"), (6, 7, "2b"), (6, 11, "lf")),                  # Monroe 1958
    ((4, 3, "3b"), (4, 4, "cf"), (4, 12, "p"), (5, 3, "1b"), (5, 4, "c"), (5, 12, "3b"),
     (6, 3, "lf"), (6, 4, "ss"), (6, 5, "ss"), (6, 7, "2b"), (6, 11, "rf"), (6, 12, "p")),
    ((4, 3, "rf"), (4, 4, "3b"), (4, 7, "2b"), (4, 10, "ss"), (4, 11, "lf"), (5, 3, "1b"),
     (5, 4, "c"), (5, 11, "p"), (6, 5, "ss"), (6, 10, "cf")),                   # Perez 1994
    ((4, 3, "rf"), (4, 7, "2b"), (5, 3, "ss"), (5, 4, "c"), (5, 8, "ss"), (5, 10, "3b"),
     (5, 11, "p"), (6, 3, "1b"), (6, 4, "cf"), (6, 11, "lf")),                  # Pettitte 2012
    ((4, 4, "c"), (4, 10, "ss"), (4, 11, "p"), (5, 3, "1b"), (5, 4, "3b"),
     (5, 5, "ss"), (5, 7, "2b"), (5, 10, "cf"), (5, 11, "lf"), (6, 3, "rf")),   # Chapman 2014
    ((4, 4, "c"), (4, 10, "3b"), (4, 11, "1b"), (5, 3, "lf"), (5, 4, "cf"),
     (5, 8, "2b"), (5, 12, "2b"), (6, 2, "rf"), (6, 4, "ss"), (6, 5, "ss"),
     (6, 11, "p"), (6, 12, "rf")),                                              # Choate 2014
    ((4, 3, "1b"), (4, 4, "cf"), (4, 6, "2b"), (4, 11, "lf"), (5, 3, "rf"),
     (5, 6, "ss"), (5, 12, "2b"), (6, 3, "ss"), (6, 4, "c"), (6, 10, "3b"),
     (6, 11, "p")),                                                             # Cuellar 1971
    ((4, 3, "rf"), (4, 4, "cf"), (4, 7, "2b"), (5, 7, "ss"), (5, 11, "p"),
     (6, 2, "ss"), (6, 3, "1b"), (6, 4, "c"), (6, 10, "3b"), (6, 11, "lf")),   # Cuellar 1971
    ((4, 3, "lf"), (4, 4, "3b"), (4, 10, "cf"), (4, 11, "rf"), (5, 9, "ss"),
     (6, 3, "p"), (6, 4, "c"), (6, 8, "2b"), (6, 10, "ss"), (6, 11, "1b"),
     (6, 12, "2b")),                                                            # Feldman 2009
    ((4, 4, "c"), (4, 7, "2b"), (4, 12, "1b"), (5, 3, "p"), (5, 4, "3b"),
     (5, 12, "1b"), (6, 3, "lf"), (6, 4, "cf"), (6, 9, "ss"), (6, 10, "ss"),
     (6, 11, "rf")),                                                            # Gossage 1982
    ((4, 4, "c"), (4, 5, "2b"), (4, 12, "1b"), (5, 3, "p"), (5, 4, "3b"),
     (5, 11, "2b"), (5, 12, "1b"), (6, 3, "lf"), (6, 4, "cf"), (6, 9, "ss"),
     (6, 10, "ss"), (6, 11, "rf")),                                             # Gossage 1982
    ((4, 3, "p"), (4, 4, "c"), (4, 10, "ss"), (4, 11, "1b"), (5, 3, "lf"),
     (5, 4, "3b"), (5, 5, "ss"), (5, 10, "cf"), (5, 11, "rf"), (6, 7, "2b")),   # Guardado 2009
    ((4, 3, "lf"), (4, 11, "rf"), (5, 4, "c"), (5, 7, "2b"), (5, 10, "ss"),
     (6, 3, "p"), (6, 4, "3b"), (6, 9, "ss"), (6, 10, "cf"), (6, 11, "1b")),   # McCarthy 2009
    ((4, 4, "c"), (4, 11, "p"), (5, 10, "ss"), (5, 11, "1b"), (5, 12, "2b"),
     (6, 3, "lf"), (6, 4, "3b"), (6, 8, "2b"), (6, 9, "ss"), (6, 10, "cf"),
     (6, 11, "rf")),                                                            # Mingori 1973
    ((4, 3, "rf"), (4, 4, "ss"), (4, 5, "ss"), (5, 2, "1b"), (5, 3, "p"),
     (5, 4, "3b"), (5, 12, "1b"), (6, 3, "lf"), (6, 4, "cf"), (6, 8, "2b"),
     (6, 10, "c"), (6, 12, "2b")),                                              # Mingori 1973
    ((4, 3, "rf"), (4, 7, "2b"), (4, 11, "lf"), (5, 3, "1b"), (5, 6, "ss"),
     (5, 10, "cf"), (5, 11, "p"), (6, 3, "ss"), (6, 4, "3b"), (6, 10, "c")),   # Reed 2017
    ((4, 3, "rf"), (5, 3, "2b"), (5, 4, "c"), (5, 10, "ss"), (5, 11, "p"),
     (6, 3, "1b"), (6, 4, "3b"), (6, 5, "2b"), (6, 9, "ss"), (6, 10, "cf"),
     (6, 11, "lf")),                                                            # Slowey 2009
    ((4, 3, "lf"), (4, 7, "2b"), (4, 10, "cf"), (4, 11, "1b"), (5, 2, "ss"),
     (5, 3, "p"), (5, 4, "3b"), (5, 7, "ss"), (5, 11, "c"), (5, 12, "c"),
     (6, 11, "rf")),                                                            # Zamora 1975
    ((4, 3, "2b"), (4, 5, "2b"), (4, 10, "c"), (4, 11, "p"), (5, 3, "1b"),
     (5, 4, "ss"), (5, 5, "ss"), (5, 10, "3b"), (5, 11, "lf"), (6, 3, "rf"),
     (6, 4, "cf")),                                                             # Zamora 1975
    ((4, 3, "p"), (4, 4, "c"), (4, 6, "2b"), (4, 10, "3b"), (4, 11, "1b"),
     (5, 3, "lf"), (5, 4, "cf"), (5, 11, "rf"), (6, 6, "ss"), (6, 11, "ss"),
     (6, 12, "2b")),                                                            # Zamora 1975
)
for _template in _X_TEMPLATES:
    _got: dict[str, int] = {}
    for _col, _dice, _pos in _template:
        _got[_pos] = _got.get(_pos, 0) + DICE_WEIGHTS[_dice]
    assert _got == X_BUDGET, _template
    assert len({(c, d) for c, d, _p in _template}) == len(_template)


def _x_text(pos: str) -> str:
    if pos == "c":
        return "CATCHER'S CARD X"
    kind = "FLYBALL" if pos in _X_OUTFIELD else "GROUNDBALL"
    return f"{kind} ({pos}) X"


def _reduced_cells(template, x_target: int):
    """The subset of a template's cells holding exactly `x_target` chances
    whose fielder mix stays closest to the real budget's proportions, or
    None when no subset adds up (an extreme reliever's shrunken block)."""
    weights = [DICE_WEIGHTS[d] for _c, d, _p in template]
    best = None
    for mask in range(1, 1 << len(template)):
        if sum(w for i, w in enumerate(weights) if mask >> i & 1) != x_target:
            continue
        got: dict[str, int] = {}
        for i, (_c, d, pos) in enumerate(template):
            if mask >> i & 1:
                got[pos] = got.get(pos, 0) + weights[i]
        cost = sum((got.get(pos, 0) - share * x_target / X_CHANCES_PER_PITCHER_CARD) ** 2
                   for pos, share in X_BUDGET.items())
        if best is None or cost < best[0]:
            best = (cost, [cell for i, cell in enumerate(template) if mask >> i & 1])
    return best[1] if best else None


def _x_blocks(x_target: int, rng: random.Random,
              ) -> list[list[tuple[tuple[int, int], str]]]:
    """Candidate X blocks holding `x_target` chances, in the order to try:
    the real cards' standard layouts (_X_TEMPLATES) shuffled per player,
    or for a block reduced to fit an extreme card, each layout's closest
    exact-sum subset."""
    if x_target <= 0:
        return []
    templates = list(_X_TEMPLATES)
    rng.shuffle(templates)
    blocks = []
    for template in templates:
        cells = (list(template) if x_target == X_CHANCES_PER_PITCHER_CARD
                 else _reduced_cells(template, x_target))
        if cells:
            blocks.append([((col, dice), _x_text(pos)) for col, dice, pos in cells])
    return blocks


def _spread_cells(columns: tuple[int, ...], phase: int) -> list[tuple[int, int]]:
    """Round-robin cells across columns with staggered row order.

    The placement loop breaks weight ties by list order, so an order that
    rotates columns spreads a category over the whole card instead of
    stacking it in one column (real cards mix strikeouts/walks/outs across
    all three columns).
    """
    rotated = []
    for i, col in enumerate(columns):
        offset = (phase + i * 4) % len(_CENTER_OUT)
        seq = _CENTER_OUT[offset:] + _CENTER_OUT[:offset]
        rotated.append([(col, d) for d in seq])
    return [cell for trio in zip(*rotated) for cell in trio]


def _preferred_cells(columns: tuple[int, ...]) -> dict[str, list[tuple[int, int]]]:
    """Cell preference order per category (column, dice_sum).

    Hits stay clustered in one column (real cards do this — Mays's HRs all
    sit in column 3); strikeouts and walks spread across columns.
    """
    a, b, c = columns
    hits = ([(b, d) for d in _CENTER_OUT] + [(c, d) for d in _CENTER_OUT]
            + [(a, d) for d in _CENTER_OUT])
    return {HR: hits, TRIPLE: hits, DOUBLE: hits, SINGLE: hits,
            WALK: _spread_cells((c, a, b), 2),
            SO: _spread_cells((a, c, b), 0)}


# League-typical fallback when no player profile is available
_DEFAULT_PROFILE = {"single_2star": 0.30, "single_star": 0.17,
                    "double_2star": 0.32, "gb_a": 0.70, "plus_plus": 1}


# Shares of the */** hit variants: the means of the official basic batter
# cards in data/real_cards, each player counted once (37 cards of 27
# players: SINGLE** .349, SINGLE* .179, DOUBLE** .398 of single/double
# chances, standard errors .04/.03/.06; Virdon's eleven seasons would
# otherwise outvote everyone else).
# Isolated power used to set them, but on the real
# cards it predicts worse than these constants and with the wrong sign
# (corr(ISO, share) -0.20 / -0.12 / -0.41; Judge 2024, ISO .379, prints
# SINGLE** on .11 of his singles), and running speed doesn't predict them
# either, so every batter gets the real-card mean.
SINGLE_2STAR_SHARE = 0.35
SINGLE_STAR_SHARE = 0.18
DOUBLE_2STAR_SHARE = 0.40


def hit_profile(stats: dict, pa: float | None = None, *,
                catcher: bool = False) -> dict:
    """How this player's hits and outs should read, beyond raw frequencies.

    In play, ** means runners automatically advance two bases, * pins them
    to one, and no asterisk allows a running gamble. The */** mix is the
    real cards' mean (see SINGLE_2STAR_SHARE); GIDP tendency drives the
    groundball-A (double play) share; speed drives the count of ++
    groundouts (which favor the offense when the infield is in or a
    runner is held).
    """
    pa = pa or effective_pa(stats) or 1

    def clamp(v, lo, hi):
        return max(lo, min(hi, v))

    gidp = stats.get("GIDP", 0) or 0
    gidp_missing = "GIDP" in (stats.get("missing") or []) or (
        gidp == 0 and "GIDP" not in stats)
    speed = ratings.running_rating(stats, catcher=catcher)  # 8 .. 17
    return {
        "single_2star": SINGLE_2STAR_SHARE,
        "single_star": SINGLE_STAR_SHARE,
        "double_2star": DOUBLE_2STAR_SHARE,
        "gb_a": _DEFAULT_PROFILE["gb_a"] if gidp_missing
                else clamp(0.17 + 26.0 * gidp / pa, 0.15, 1.0),
        "plus_plus": 3 if speed >= 15 else (2 if speed >= 13 else 1),
    }


def pitcher_hit_profile(stats: dict, league: dict) -> dict:
    """Hits allowed read like league-average contact; ++ never appears on
    pitcher cards (rulebook 6.1: batters' cards only)."""
    raw = league.get("raw") or {}
    ab = raw.get("AB", 0) or 1
    iso = (raw.get("2B", 0) + 2 * raw.get("3B", 0) + 3 * raw.get("HR", 0)) / ab
    tbf = stats.get("TBF", 0) or 1
    gidp = stats.get("GIDP", 0) or 0
    profile = dict(_DEFAULT_PROFILE)
    profile["single_2star"] = max(0.10, min(0.55, 0.10 + 1.6 * iso))
    profile["single_star"] = max(0.05, min(0.32, 0.32 - 1.1 * iso))
    profile["double_2star"] = max(0.15, min(0.55, 0.15 + 1.2 * iso))
    if gidp:
        profile["gb_a"] = max(0.15, min(1.0, 0.17 + 26.0 * gidp / tbf))
    profile["plus_plus"] = 0
    return profile


def advanced_grounders(profile: dict, league: dict, kind: str) -> dict:
    """Share the groundball-A budget between the two advanced cards.

    The official advanced sides have 148 / 290.3 pitcher groundball
    chances at A and 266.8 / 1007.45 non-A batter chances at C.
    Basic puts all ordinary DP grounders on the batter. Transfer the
    league-average number to the pitcher, preserving the batter's GIDP
    differences down to the floor at zero. X results stay separate.
    """
    pitcher_a = .51
    if kind == "pitcher":
        return {"A": pitcher_a, "B": .37, "C": .12}
    pit = average_pitcher_chances(league)[OUT] * _OutFlavors._MIX["pitcher"][0]
    bat = average_batter_chances(league)[OUT] * _OutFlavors._MIX["batter"][0]
    moved = pitcher_a * max(0., pit) / bat if bat > 0 else 0.
    a = max(0., profile["gb_a"] - moved)
    return {"A": a, "B": (1 - a) * .735, "C": (1 - a) * .265}


def _quota(weights: list[float], shares: dict[str, float],
           forced: dict[int, str] | None = None) -> list[str]:
    """Give each piece (a chance weight) one key of `shares` so that the
    chance-weighted mix comes as close to the shares as whole pieces allow.

    Pieces go largest first (ties in the given order) to the key with the
    largest remaining deficit against share x total, then single moves and
    pairwise swaps run while they shrink the total miss. `forced` pins
    pieces (index -> key); they count toward their key's quota.
    """
    forced = forced or {}
    keys = [k for k, v in shares.items() if v > 0]
    norm = sum(shares[k] for k in keys)
    total = sum(weights)
    target = {k: shares[k] / norm * total for k in keys}
    placed = {k: 0.0 for k in keys}
    out: list = [None] * len(weights)
    for i, key in forced.items():
        out[i] = key
        placed.setdefault(key, 0.0)
        placed[key] += weights[i]
        target.setdefault(key, 0.0)
    free = sorted((i for i in range(len(weights)) if i not in forced),
                  key=lambda i: -weights[i])
    for i in free:
        key = max(keys, key=lambda k: target[k] - placed[k])
        out[i] = key
        placed[key] += weights[i]

    def gain(moves) -> float:
        """Drop in total |placed - target| from applying (weight, from, to)."""
        delta = dict.fromkeys({k for _w, a, b in moves for k in (a, b)}, 0.0)
        for w, a, b in moves:
            delta[a] -= w
            delta[b] += w
        return sum(abs(placed[k] - target[k]) - abs(placed[k] + d - target[k])
                   for k, d in delta.items())

    for _round in range(len(weights) + 1):
        best = (1e-9, None)
        for x, i in enumerate(free):
            for k in keys:
                if k != out[i]:
                    g = gain([(weights[i], out[i], k)])
                    if g > best[0]:
                        best = (g, [(i, k)])
            for j in free[x + 1:]:
                if out[j] != out[i]:
                    g = gain([(weights[i], out[i], out[j]),
                              (weights[j], out[j], out[i])])
                    if g > best[0]:
                        best = (g, [(i, out[j]), (j, out[i])])
        if best[1] is None:
            break
        for i, k in best[1]:
            placed[out[i]] -= weights[i]
            placed[k] += weights[i]
            out[i] = k
    return out


class _OutFlavors:
    """Out texts in the style of real cards, allocated by quota.

    Every out piece of a card (whole cells and the open d20 tails of
    split cells) is known before any text is chosen, so the card's out
    content is allocated, not drawn: the out type of each piece by _quota
    against the card type's mix, then the A/B/C letter and the fielder
    within each type the same way. Every card therefore realizes the mix
    (and the groundball-A share of its profile) as closely as its pieces
    allow, instead of scattering around it cell by cell.

    Chance-weighted from the real cards in data/real_cards (non-X outs):
    batter cards 55% groundball / 22% flyball / 10% lineout (the max-effort
    one included) / 12% popout / 1% foulout (measured on the 23 basic
    batter grids: .550/.217/.103/.119/.011), grounders A or B only (A
    share = profile gb_a), flyballs
    97% B / 3% A; pitcher cards 26/48/10/16/0 (their grounders are mostly X
    chances), grounders 40% B / 60% C (no A), flyballs 83% B / 17% C.
    Fielders: grounders as calibrated with the mix (batter cards mostly
    ss/3b, pitcher cards mostly 2b/1b); flyballs, lineouts and popouts
    follow the official basic cards' chance-weighted fielders.
    """

    _TYPES = ("groundball", "flyball", "lineout", "popout", "foulout")
    _MIX = {"batter": (55, 22, 10, 12, 1), "pitcher": (26, 48, 10, 16, 0)}
    _LETTERS = {"batter": {"flyball": {"A": 3, "B": 97}},
                "pitcher": {"groundball": {"B": 40, "C": 60},
                            "flyball": {"B": 83, "C": 17}}}
    _FIELDERS = {
        "batter": {"groundball": {"ss": 38, "3b": 29, "2b": 15, "1b": 8, "p": 10},
                   "flyball": {"lf": 39, "cf": 37, "rf": 24},
                   "lineout": {"2b": 40, "3b": 35, "1b": 14, "ss": 11},
                   "popout": {"ss": 35, "3b": 27, "2b": 26, "1b": 12},
                   "foulout": {"c": 1}},
        "pitcher": {"groundball": {"ss": 14, "3b": 11, "2b": 40, "1b": 22, "p": 14},
                    "flyball": {"cf": 39, "rf": 36, "lf": 25},
                    "lineout": {"ss": 63, "1b": 17, "3b": 10, "2b": 10},
                    "popout": {"1b": 56, "ss": 21, "2b": 16, "3b": 7},
                    "foulout": {"c": 1}},
    }
    MAX_LINEOUT = "max lineout"   # forced kind: lineout into as many outs as possible

    def __init__(self, rng: random.Random, card_type: str, profile: dict):
        self.rng = rng
        self.kind = "batter" if card_type == "batter" else "pitcher"
        self.profile = profile

    def mix(self) -> dict[str, float]:
        return dict(zip(self._TYPES, self._MIX[self.kind]))

    def letters(self, out_type: str) -> dict[str, float] | None:
        if out_type == "groundball" and "advanced_grounders" in self.profile:
            return self.profile["advanced_grounders"]
        if out_type == "groundball" and self.kind == "batter":
            a = self.profile["gb_a"]
            return {"A": a, "B": 1.0 - a}
        return self._LETTERS[self.kind].get(out_type)

    def allocate(self, weights: list[float],
                 forced: dict[int, str] | None = None) -> list[str]:
        """Out texts for pieces of the given chance weights (in the order
        given; callers shuffle equal weights for variety). `forced` pins
        pieces to MAX_LINEOUT."""
        forced = forced or {}
        types = _quota(weights, self.mix(),
                       {i: "lineout" for i in forced})
        texts = [""] * len(weights)
        for out_type in self._TYPES:
            idx = [i for i, t in enumerate(types) if t == out_type]
            if not idx:
                continue
            sub = [weights[i] for i in idx]
            fielders = _quota(sub, self._FIELDERS[self.kind][out_type])
            letter_shares = self.letters(out_type)
            letters = (_quota(sub, letter_shares) if letter_shares
                       else [""] * len(idx))
            for i, pos, letter in zip(idx, fielders, letters):
                if i in forced:
                    texts[i] = f"lineout ({pos}) into as many outs as possible"
                elif out_type == "foulout":
                    texts[i] = f"foulout ({pos})"
                elif letter:
                    texts[i] = f"{out_type} ({pos}){letter}"
                else:
                    texts[i] = f"{out_type} ({pos})"
        return texts


class _HitVariants:
    """The */** mix on hit texts (see hit_profile).

    Variants are allocated by largest-deficit quota as each hit cell is
    placed. Cells are whole (real cards never split a hit cell between
    variants), so with only one to four cells per category the realized
    mix can only approximate the profile: the first, largest cell goes to
    the largest share (Mays 1965 prints DOUBLE** on .86 of his doubles
    against a .54 share). An exact whole-cell assignment does no better
    in practice, so the greedy stays.
    """

    def __init__(self, rng: random.Random, profile: dict,
                 hr_text: str = "HOMERUN"):
        p = profile
        self._hr_text = hr_text
        self._shares = {
            SINGLE: {"SINGLE**": p["single_2star"], "SINGLE*": p["single_star"],
                     "SINGLE": 1.0 - p["single_2star"] - p["single_star"]},
            DOUBLE: {"DOUBLE**": p["double_2star"],
                     "DOUBLE": 1.0 - p["double_2star"]},
        }
        self._placed = {SINGLE: {t: 0.0 for t in self._shares[SINGLE]},
                        DOUBLE: {t: 0.0 for t in self._shares[DOUBLE]}}

    def text(self, cat: str, amount: float = 1.0) -> str:
        if cat in self._shares:
            placed = self._placed[cat]
            total = sum(placed.values()) + amount
            deficit = {t: self._shares[cat][t] * total - placed[t]
                       for t in placed}
            choice = max(deficit, key=deficit.get)
            placed[choice] += amount
            return choice
        return {HR: self._hr_text, TRIPLE: "TRIPLE", WALK: "WALK",
                SO: "strikeout", HBP: "HBP"}[cat]


def _hbp_cells(n: int, free: dict, rng: random.Random) -> list[tuple[int, int]]:
    """Whole cells worth exactly `n` chances for HBP, on the edge rows the
    real advanced cards use (2/12, then 3/11 or 4/10): one weight-1 cell
    first, then the largest edge weight that fits (Judge 2024's 3 = 1 + 2,
    Posada 2003's 4 = 1 + 3), spread over different columns."""
    chosen: list[tuple[int, int]] = []
    used_cols: set[int] = set()
    remaining = n
    while remaining > 0:
        want = 1 if not chosen else min(3, remaining)
        pool = [c for c in free if c not in chosen]
        cands = [c for c in pool if DICE_WEIGHTS[c[1]] == want]
        if not cands:
            fits = [c for c in pool if DICE_WEIGHTS[c[1]] <= remaining]
            if not fits:
                break
            top = max(DICE_WEIGHTS[c[1]] for c in fits)
            cands = [c for c in fits if DICE_WEIGHTS[c[1]] == top]
        fresh = [c for c in cands if c[0] not in used_cols] or cands
        cell = rng.choice(sorted(fresh))
        chosen.append(cell)
        used_cols.add(cell[0])
        remaining -= DICE_WEIGHTS[cell[1]]
    return chosen


def _place_categories(targets: dict[str, float], prefs: dict, free: dict,
                      placed: dict, text) -> dict[str, float]:
    """Place the hit/BB/SO targets on the free cells (mutating `free` and
    `placed`, whose split cells keep their unused d20 tail open for outs).
    `text(cat, amount)` gives each placement's text. Returns the chances
    placed per category."""
    got = {cat: 0.0 for cat in _PLACE_ORDER}

    def assign_full(cell, label):
        placed[cell] = [(label, 1, 20)]
        free.pop(cell)

    def open_tail(cell) -> int:
        return placed[cell][-1][2] + 1

    drift = 0.0   # placed minus target over the categories done so far
    for cat in _PLACE_ORDER:
        t = targets.get(cat, 0.0)
        # Full cells, largest usable weight first, following preference order.
        while t > _EPSILON:
            cell = None
            best_w = 0
            for cand in prefs[cat]:
                if cand in free:
                    w = DICE_WEIGHTS[cand[1]]
                    if w <= t + _EPSILON and w > best_w:
                        cell = cand
                        best_w = w
            if cell is None:
                break
            assign_full(cell, text(cat, best_w))
            t -= best_w
            got[cat] += best_w
        if t > _EPSILON:
            # One d20 split. Its miss also lands on the out total, so a
            # candidate is judged by the worse of its own miss and the
            # running miss of everything placed so far; among cells that
            # do equally well, the lightest wastes the least capacity on
            # its unused tail. Placing nothing is a candidate for a sliver
            # (one on a 2-chance row can miss by more than the sliver).
            best = None
            if t < 0.1 and any(c in free for c in prefs[cat]):
                worst = max(t, abs(drift - t))
                best = ((round(worst * 20), 0, worst, t), None, 0)
            for cand in prefs[cat]:
                if cand not in free:
                    continue
                w = DICE_WEIGHTS[cand[1]]
                near = round(20.0 * t / w)
                for r in {max(1, min(20, near + k)) for k in (-1, 0, 1)}:
                    err = w * r / 20.0 - t
                    worst = max(abs(err), abs(drift + err))
                    key = (round(worst * 20), w, worst, abs(err))
                    if best is None or key < best[0]:
                        best = (key, cand, r)
            _key, cell, r = best if best else (None, None, 0)
            if cell is None and t < 0.1:
                t = 0.0
            elif cell is not None:
                amount = DICE_WEIGHTS[cell[1]] * min(r, 20) / 20.0
                if r >= 20:
                    assign_full(cell, text(cat, amount))
                else:
                    placed[cell] = [(text(cat, amount), 1, r)]  # tail filled later
                    free.pop(cell)
                t -= amount
                got[cat] += amount
        if t > _EPSILON:
            # Crowded card, no free cell left. Real cards never print more
            # than two results in one cell (0 of 2,904 cells on the 88 real
            # grids), so a remainder may only take over whole unused tails
            # of one-result split cells — leaving no room for an out after
            # it — one tail at a time, each time the tail that lands closest
            # to what's left, while that beats stopping. Whatever is left is
            # dropped and the out total absorbs it.
            while t > _EPSILON:
                best = None
                for cell in placed:
                    if len(placed[cell]) != 1 or open_tail(cell) > 20:
                        continue
                    amount = DICE_WEIGHTS[cell[1]] * (21 - open_tail(cell)) / 20.0
                    err = abs(amount - t)
                    if err < t and (best is None or err < best[0]):
                        best = (err, cell, amount)
                if best is None:
                    break
                _err, cell, amount = best
                placed[cell].append((text(cat, amount), open_tail(cell), 20))
                t -= amount
                got[cat] += amount
        drift += got[cat] - targets.get(cat, 0.0)
    return got


_PLACE_ORDER = (HR, TRIPLE, DOUBLE, SINGLE, WALK, SO)
# An X block is kept when the rest of the card then lands within this many
# chances of every target; otherwise the other real blocks are tried.
_X_FIT = 0.05


def _placement_miss(targets: dict[str, float], fixed: float,
                    got: dict[str, float]) -> float:
    """Largest |placed - target| over the placed categories and OUT, given
    `fixed` chances (X/HBP/reserved) already on the card."""
    miss = max(abs(got[c] - targets.get(c, 0.0)) for c in got)
    outs = CHANCES_PER_CARD - fixed - sum(got.values())
    return max(miss, abs(outs - targets.get(OUT, 0.0)))


def layout_card(targets: dict[str, float], *, card_type: str, name: str,
                year: int | None, team: str | None, stats: dict,
                header_lines: list[str], profile: dict | None = None,
                seed_extra: str = "", hr_text: str = "HOMERUN") -> Card:
    """Place chance targets on a 3x11 grid deterministically.

    The same player/year always produces the same card (the RNG that picks
    cosmetic out locations is seeded from name+year). `profile` (see
    hit_profile) controls the */**/++/DP-letter mix. `hr_text` is how home
    runs print ("N-HR" on advanced pitcher grids). Whole HBP chances
    (advanced batter grids) go on edge rows before anything else. Batter
    grids keep two 1-chance rows (dice 2/12) for the max-effort lineout and
    the injury, as every real card does; out texts are allocated by quota
    once every out piece is known (_OutFlavors).
    """
    profile = profile or dict(_DEFAULT_PROFILE)
    rng = random.Random(f"{name}|{year}|{card_type}|{seed_extra}")
    flavors = _OutFlavors(rng, card_type, profile)
    variants = _HitVariants(rng, profile, hr_text)
    columns = PITCHER_COLUMNS if card_type == "pitcher" else BATTER_COLUMNS
    prefs = _preferred_cells(columns)

    free: dict[tuple[int, int], None] = {
        (col, d): None for col in columns for d in DICE_WEIGHTS}
    # cell -> list of (text, lo, hi) segments; partially used cells keep
    # their unused d20 tail open until the final out-filling pass.
    placed: dict[tuple[int, int], list[tuple[str, int, int]]] = {}

    def assign_full(cell, text):
        placed[cell] = [(text, 1, 20)]
        free.pop(cell)

    def open_tail(cell) -> int:
        """First unused d20 slot of a partially used cell (21 = none)."""
        return placed[cell][-1][2] + 1

    # X block first (pitcher only, see _x_blocks); with several candidate
    # blocks the first that leaves the rest of the card on target is used.
    if card_type == "pitcher":
        x_target = int(round(targets.get(XCHANCE, 0)))
        best = None
        for block in _x_blocks(x_target, rng):
            trial = dict(free)
            for cell, _text in block:
                trial.pop(cell)
            got = _place_categories(targets, prefs, trial, {}, lambda c, a: c)
            miss = _placement_miss(targets, x_target, got)
            if best is None or miss < best[0] - 1e-9:
                best = (miss, block)
            if miss <= _X_FIT:
                break
        for cell, text in (best[1] if best else []):
            assign_full(cell, text)

    hbp = int(round(targets.get(HBP, 0)))
    if hbp > 0:
        for cell in _hbp_cells(hbp, free, rng):
            assign_full(cell, variants.text(HBP))

    # Batter grids: hold 1-chance rows for the max-effort lineout and the
    # injury (as many as the out total allows) so residual hit/BB/K splits,
    # which favor light rows, can't take them all.
    reserved: list[tuple[int, int]] = []
    if card_type == "batter":
        room = targets.get(OUT, 0.0)
        ones = sorted(c for c in free if DICE_WEIGHTS[c[1]] == 1)
        rng.shuffle(ones)
        while ones and len(reserved) < 2 and room >= 1.0 - _EPSILON:
            fresh = [c for c in ones if c[0] not in {r[0] for r in reserved}]
            cell = (fresh or ones)[0]
            ones.remove(cell)
            reserved.append(cell)
            free.pop(cell)
            room -= 1.0

    _place_categories(targets, prefs, free, placed, variants.text)

    # Outs fill every remaining cell (the reserved rows included) and every
    # open tail, allocated by quota over all of them at once. Equal-weight
    # pieces are shuffled so layouts of the same chances differ.
    for cell in reserved:
        free[cell] = None
    pieces = [(cell, 1) for cell in free]
    pieces += [(cell, open_tail(cell)) for cell in placed if open_tail(cell) <= 20]
    rng.shuffle(pieces)
    pieces.sort(key=lambda p: -DICE_WEIGHTS[p[0][1]] * (21 - p[1]) / 20.0)
    weights = [DICE_WEIGHTS[cell[1]] * (21 - lo) / 20.0 for cell, lo in pieces]
    forced = {}
    if card_type == "batter":
        # the max-effort lineout: a reserved 1-chance row, else the largest
        # out piece (a card with under one chance of outs)
        if reserved:
            forced[pieces.index((reserved[0], 1))] = _OutFlavors.MAX_LINEOUT
        elif pieces:
            forced[0] = _OutFlavors.MAX_LINEOUT
    for (cell, lo), text in zip(pieces, flavors.allocate(weights, forced)):
        if lo == 1:
            assign_full(cell, text)
        else:
            placed[cell].append((text, lo, 20))

    # Build columns dict
    card_columns: dict[int, dict[int, list[Split]]] = {c: {} for c in columns}
    for (col, dice), entries in placed.items():
        card_columns[col][dice] = [
            Split(lo=lo, hi=hi, text=text) for text, lo, hi in entries]

    card = Card(name=name, card_type=card_type, team=team, year=year,
                header_lines=header_lines, stats=stats, columns=card_columns)
    _decorate(card, rng, profile, reserved[1] if len(reserved) > 1 else None)
    return card


def _decorate(card: Card, rng: random.Random, profile: dict,
              injury_cell: tuple[int, int] | None) -> None:
    """Batter-card flourishes seen on every real card: exactly one
    'plus injury' result and a speed-dependent number of ++ groundouts
    (which favor the offense when the infield is in or a runner is being
    held). The injury goes on its reserved 1-chance row (where real cards
    put it: 17 of 22 on rows 2/12); without one, on the largest out split,
    else a strikeout. ++ goes on groundball-A splits only, shortstop and
    second base first (real cards: 51 of 54 on A grounders, all to ss/2b).
    """
    if card.card_type != "batter":
        return
    if injury_cell is None:
        def size(item):
            _col, d, s = item
            return DICE_WEIGHTS[d] * s.fraction
        splits = list(card.iter_splits())
        outs = [x for x in splits if x[2].category == OUT and not _MAX_RE.search(x[2].text)]
        strikeouts = [x for x in splits if x[2].category == SO]
        pick = max(outs or strikeouts or [], key=size, default=None)
        if pick is not None:
            pick[2].injury = True
    else:
        for split in card.columns[injury_cell[0]][injury_cell[1]]:
            split.injury = True
    gb_a = [s for _, _, s in card.iter_splits()
            if s.text.startswith("groundball") and s.text.endswith("A")]
    rng.shuffle(gb_a)
    gb_a.sort(key=lambda s: not s.text.startswith(("groundball (ss)",
                                                   "groundball (2b)")))
    for split in gb_a[: profile.get("plus_plus", 0)]:
        split.text += "++"


_MAX_RE = re.compile(r"as many outs")


# --- top-level API -----------------------------------------------------------

def _batting_display_stats(stats: dict) -> dict:
    h = hits_from_stats(stats)
    ab = stats.get("AB", 0)
    out = {"BA": round(h / ab, 3) if ab else None, "AB": ab}
    missing = set(stats.get("missing") or ())
    for key in ("2B", "3B", "HR", "RBI", "BB", "SO", "SB", "CS"):
        # an unrecorded count prints '-', not a misleading 0
        out[key] = None if key in missing else stats.get(key, 0)
    tb = (h - stats.get("2B", 0) - stats.get("3B", 0) - stats.get("HR", 0)
          + 2 * stats.get("2B", 0) + 3 * stats.get("3B", 0) + 4 * stats.get("HR", 0))
    obp_den = ab + stats.get("BB", 0) + stats.get("HBP", 0) + stats.get("SF", 0)
    out["SLG"] = round(tb / ab, 3) if ab else None
    out["OBP"] = round((h + stats.get("BB", 0) + stats.get("HBP", 0)) / obp_den, 3) \
        if obp_den else 0.0
    return out


def _pitching_display_stats(stats: dict) -> dict:
    out = {}
    missing = set(stats.get("missing") or ())
    for key in ("W", "L", "ERA", "GS", "SV", "IP", "H", "BB", "SO", "HR"):
        if key in stats:
            out[key] = None if key in missing else stats[key]
    return out


_FIELD_NAMES = {"IBB": "intentional walks", "SF": "sacrifice flies",
                "HBP": "hit-by-pitches", "SO": "strikeouts"}
# Untracked fields that change a card of each type: batter rates use all
# four; a pitcher's use his own IBB/SO and the league's IBB/SO (its BB and
# K rates feed the formula). Pitcher HR and batters faced are reported
# where they're imputed (_pitching_rates).
_RELEVANT = {"batter": {"IBB", "SF", "HBP", "SO"}, "pitcher": {"IBB", "SO"}}
_LEAGUE_GAP = re.compile(r"^(\w+) not tracked in ")


def _missing_data_warnings(stats: dict, card_type: str = "batter",
                           league: dict | None = None) -> list[str]:
    """One plain-English line for the stats this season didn't record
    (league-wide or for this player, merged by field and limited to the
    ones that matter to this card type), plus the caught-stealing note for
    a base stealer. Other league notes pass through."""
    fields, passthrough = set(), []
    for note in (league or {}).get("warnings", []):
        m = _LEAGUE_GAP.match(note)
        if m:
            fields.add(m.group(1))
        else:
            passthrough.append(note)
    missing = set(stats.get("missing") or [])
    fields |= missing
    fields &= _RELEVANT[card_type]
    # An unrecorded strikeout count is replaced by the league rate
    # (impute_unrecorded), not zero; a league-only SO gap with the
    # player's own count recorded needs no note (the league's K rate then
    # comes from its pitchers' totals, which the league note explains).
    imputed_so = "SO" in fields and "SO" in missing
    fields.discard("SO")
    warnings = list(passthrough)
    year = stats.get("year") or (league or {}).get("year")
    when = f"in {year}" if year else "this season"
    if fields:
        names = ", ".join(f"{_FIELD_NAMES[f]} ({f})"
                          for f in sorted(fields, key=list(_FIELD_NAMES).index))
        warnings.append(f"not recorded {when}: {names}; the card treats them as 0")
    partial = ((set(stats.get("partial") or ()) & _RELEVANT[card_type])
               - fields - {"SO"})
    if partial:
        names = ", ".join(f"{_FIELD_NAMES[f]} ({f})"
                          for f in sorted(partial, key=list(_FIELD_NAMES).index))
        warnings.append(f"recorded for only part of the season (not by every "
                        f"team he played for): {names}; the rest counts as 0")
    if imputed_so:
        # one line instead of the league note(s) plus this one (a traded
        # player's blended league carries a note per league)
        league_notes = [w for w in warnings
                        if w.startswith("batter strikeouts weren't recorded")]
        warnings = [w for w in warnings if w not in league_notes]
        source = " (taken from its pitchers' totals)" if league_notes else ""
        warnings.append(f"strikeouts (SO) weren't recorded for this player "
                        f"{when}: the card uses the league strikeout rate{source}")
    if card_type == "batter" and "SB" in missing:
        warnings.append(f"stolen bases weren't recorded {when}: stealing is the "
                        f"neutral C and running is estimated without steals")
    elif card_type == "batter" and "CS" in missing and (stats.get("SB") or 0) > 0:
        warnings.append(
            "caught-stealing not tracked this season: stealing rating "
            "estimated from steal volume (capped at A)")
    return warnings


def generate_batter_card(stats: dict, league: dict,
                         position_ratings: list[tuple[str, int, int]] | None = None,
                         ) -> tuple[Card, list[str]]:
    """Generate a batter card. Returns (card, warnings).

    `position_ratings` is [(position, fielding rating, games)] from
    stratogen.fielding.position_ratings().
    """
    targets, warnings = batter_chance_targets(stats, league)
    warnings = _missing_data_warnings(stats, "batter", league) + warnings
    card = layout_card(
        targets, card_type="batter",
        name=stats.get("name", "UNKNOWN").upper(),
        year=stats.get("year"), team=stats.get("team"),
        stats=_batting_display_stats(stats),
        header_lines=ratings.batter_header_lines(stats, position_ratings or []),
        profile=hit_profile(stats, catcher=_is_catcher(position_ratings)),
    )
    return card, warnings


def _is_catcher(position_ratings) -> bool:
    """Primary position C (the header's running rating uses the same test)."""
    return bool(position_ratings) and position_ratings[0][0] == "C"


def generate_pitcher_card(stats: dict, league: dict,
                          fielding_rating: int = 3) -> tuple[Card, list[str]]:
    targets, warnings = pitcher_chance_targets(stats, league)
    warnings = _missing_data_warnings(stats, "pitcher", league) + warnings
    card = layout_card(
        targets, card_type="pitcher",
        name=stats.get("name", "UNKNOWN").upper(),
        year=stats.get("year"), team=stats.get("team"),
        stats=_pitching_display_stats(stats),
        header_lines=ratings.pitcher_header_lines(stats, fielding_rating),
        profile=pitcher_hit_profile(stats, league),
    )
    return card, warnings
