"""Bounded, repeatable batting comparisons for the team-set page.

The same advanced cards face each other in both trials. Each pair of
batches starts at the top of the order with the same random seed. Calls
can change the number of dice rolls, so compare *whole batches*, not
individual plays, to estimate Monte Carlo noise in the difference.
"""

from __future__ import annotations

import math
from statistics import mean, stdev

from . import game, service
from .strategy import Fielder, Strategy


BATCHES = 48
INNINGS = 135
OPTIONS = ("pickoffs", "hold", "hit_and_run", "infield_in", "defense")
POSITIONS = ("c", "1b", "2b", "3b", "ss", "lf", "cf", "rf")
EVENTS = ("R", "DP", "SB", "CS", "PO", "H&R", "XB_out")


def _fielders(candidates, roster, excluded):
    """Assign the most-used available defense, one position per player.

    There are only eight spots besides the pitcher. Keep the best lineup
    for each subset after considering each player, so a utility man can
    cover second while a specialist takes short. For a traded player,
    prorate his position games by the share of games with this team.
    Unfilled positions use the engine's average fielder.
    """
    best = {frozenset(): (0, {})}
    for card in sorted(candidates, key=lambda c: c.player_id):
        if card.player_id in excluded:
            continue
        row = roster[card.player_id]
        share = row["batting"]["G"] / max(1, row["season_bat_g"])
        previous = list(best.items())
        positions = {p.lower(): n for p, n in row["positions"]}
        for pos in POSITIONS:
            games = positions.get(pos) or (positions.get("of") if pos.endswith("f") else 0)
            if not games:
                continue
            try:
                Fielder.from_card(card.advanced, pos)
            except ValueError:  # a position played but absent from the header
                continue
            for taken, (total, assignments) in previous:
                if pos in taken:
                    continue
                new = taken | {pos}
                score = total + games * share
                if new not in best or score > best[new][0]:
                    best[new] = score, {**assignments, pos: card}
    return max(best.values(), key=lambda entry: (len(entry[1]), entry[0]))[1]


def _trials(lineup, pitcher, context, strategy):
    batches = []
    for seed in range(BATCHES):
        sim = game.GameSimulator(lineup, pitcher, context=context,
                                 seed=seed, strategy=strategy)
        batches.append(sim.game_rates(INNINGS))
    rates = {stat: mean(b.get(stat, 0) for b in batches) for stat in EVENTS}
    return rates, [b.get("R", 0) for b in batches]


def simulate(db, year: int, team: str, opponent: str, options: dict) -> dict:
    """The nine busiest eligible hitters against one opposing starter.

    Rank on *team* usage. Play the full-season cards from the printable set
    and use the batting team's league for rates outside the cards.
    """
    if team == opponent:
        raise service.CardError("Pick a different team to pitch.", status=400)
    if (not isinstance(options, dict) or set(options) - set(OPTIONS)
            or not all(isinstance(v, bool) for v in options.values())):
        raise service.CardError("Use true or false for each matchup option.", status=400)
    for team_id in (team, opponent):
        if not db.team(year, team_id):
            raise service.CardError(f"No team {team_id} in {year}.", status=404)

    batting = service.team_set(db, year, team)
    pitching = service.team_set(db, year, opponent)
    opponents = {p["player_id"]: p for p in db.team_roster(year, opponent)}
    arms = {pid: p["pitching"] for pid, p in opponents.items() if p["pitching"]}
    starters = [p.cards for p in pitching.pitchers if arms[p.cards.player_id]["GS"]]
    if not starters:
        raise service.CardError(f"{pitching.title} has no qualifying starter. "
                                "Choose another opponent.", status=422)
    pitcher = min(starters, key=lambda c: (-arms[c.player_id]["GS"],
                                           -arms[c.player_id]["IPouts"], c.player_id))
    pa = {p["player_id"]: p["batting"]["PA"] for p in db.team_roster(year, team)
          if p["batting"]}
    hitters = sorted((b.cards for b in batting.batters if b.cards.player_id != pitcher.player_id),
                     key=lambda c: (-pa[c.player_id], c.player_id))[:9]
    if len(hitters) < 9:
        raise service.CardError(f"{batting.title} has only {len(hitters)} eligible "
                                "batters for this matchup. Choose a team with nine.",
                                status=422)
    try:
        context = game.league_context(year, batting.team["league"])
    except (KeyError, ZeroDivisionError) as exc:
        raise service.CardError("Too little league data for this matchup.", status=422) from exc

    defenders = {}
    if options.get("defense"):
        defenders = _fielders([b.cards for b in pitching.batters], opponents,
                              {p.player_id for p in hitters} | {pitcher.player_id})
        defenders["p"] = pitcher
    lineup = [c.advanced for c in hitters]
    baseline, runs = _trials(lineup, pitcher.advanced, context, None)
    if any(options.values()):
        calls = {k: v for k, v in options.items() if k != "defense"}
        strategy = Strategy(defense={k: c.advanced for k, c in defenders.items()}, **calls)
        selected, changed = _trials(lineup, pitcher.advanced, context, strategy)
    else:
        selected, changed = baseline, runs
    differences = [b - a for a, b in zip(runs, changed)]
    return {
        "half_innings": INNINGS * BATCHES,
        "opponent": pitching.team["name"],
        "pitcher": pitcher.name,
        "starts": arms[pitcher.player_id]["GS"],
        "lineup": [b.name for b in hitters],
        "fielders": {pos.upper(): defenders[pos].name if pos in defenders else None
                     for pos in POSITIONS} if defenders else {},
        "baseline": baseline,
        "selected": selected,
        "run_delta": mean(differences),
        "standard_error": stdev(differences) / math.sqrt(BATCHES),
    }
