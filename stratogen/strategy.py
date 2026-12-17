"""Optional baseball decisions for GameSimulator. See docs/STRATEGY.md.

A Strategy holds the calls for each eligible play. It stores no current
runner or inning, so the same object can be used for both teams or reruns.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import game
from .model import OUT, SINGLE, SO

# Per first-occupied, second-open PA, excluding pickoff-caught-stealing
# plays. 1,603 in 226,223 opportunities in the seven Retrosheet samples.
PICKOFF_RATE = 1603 / 226223

# Errors per 162 full games at each spot in 2008-24 AL/NL (Lahman).
_ERROR_NORM = {"p": 12, "c": 10, "1b": 9, "2b": 12, "ss": 19, "3b": 18,
               "lf": 5, "cf": 5, "rf": 5}
_ALIASES = {"pitcher": "p", "catcher": "c", "1st base": "1b",
            "2nd base": "2b", "3rd base": "3b", "shortstop": "ss",
            "leftfield": "lf", "centerfield": "cf", "rightfield": "rf"}
_OF = ("lf", "cf", "rf")
_FIELD = re.compile(r"^([a-z0-9 ]+)-([1-5])(?:\(([+-]?\d+)\))?(?: e(\d+))?", re.I)
_HOLD = re.compile(r"\bhold\s*([+-]?\d+)", re.I)
_CONTACT = re.compile(r"hit\s*(?:&|and)\s*run-([A-E])", re.I)
_TIMING = {"A": .9, "B": .75, "C": .6, "D": .45, "E": .3}


@dataclass(frozen=True)
class Fielder:
    """Lower numbers mean more range, a stronger arm or fewer errors."""
    rating: int = 3
    arm: int = 0
    error: int | None = None

    def __post_init__(self):
        if not isinstance(self.rating, int) or not 1 <= self.rating <= 5:
            raise ValueError("Fielding range must be 1 through 5")
        if not isinstance(self.arm, int) or not -6 <= self.arm <= 5:
            raise ValueError("Arm must be -6 through +5")
        if self.error is not None and (not isinstance(self.error, int)
                                       or not 0 <= self.error <= 99):
            raise ValueError("Error rating must be 0 through 99")

    @classmethod
    def from_card(cls, card, position):
        """Read basic or advanced headers. OF arm applies across all OF spots."""
        position = position.lower()
        positions = {}
        outfield_arm = 0
        for line in card.header_lines:
            m = _FIELD.match(line.strip())
            if not m:
                continue
            name, rating, arm, error = m.groups()
            pos = _ALIASES.get(name.lower(), name.lower())
            if pos in _OF + ("of",) and arm:
                outfield_arm = int(arm)
            positions[pos] = int(rating), int(arm or 0), int(error) if error else None
        item = positions.get(position)
        if position in _OF:
            item = item or positions.get("of")
        if not item:
            raise ValueError(f"{card.name} has no fielding rating at {position}")
        rating, arm, error = item
        return cls(rating, outfield_arm if position in _OF else arm, error)


_AVERAGE = Fielder()


@lru_cache(maxsize=512)
def _ratings(header):
    text = " ".join(header)
    hold, contact = _HOLD.search(text), _CONTACT.search(text)
    return int(hold[1]) if hold else 0, contact[1].upper() if contact else "C"


def _header(card):
    return _ratings(tuple(card.header_lines) if card is not None else ())


@dataclass
class Strategy:
    """Choose any combination of calls. Omitted defenders play at average."""
    pickoffs: bool = False
    hold: bool = False
    hit_and_run: bool = False
    infield_in: bool = False
    defense: dict = field(default_factory=dict)

    def __post_init__(self):
        fielders = {}
        for name, defender in self.defense.items():
            pos = name.lower()
            if pos not in _ERROR_NORM:
                raise ValueError(f"Unknown fielding position {name!r}")
            fielders[pos] = (defender if isinstance(defender, Fielder)
                             else Fielder.from_card(defender, pos))
        self.defense = fielders

    def x_rates(self, reading, hit, error):
        """Single and error probabilities for an X at the named position."""
        pos = "c" if "CATCH" in reading.text.upper() else reading.fielder
        defender = self.defense.get(pos)
        if defender is not None:
            hit *= defender.rating / 3
            if defender.error is not None:
                # Absolute season rates. An explicit zero-error context
                # remains error-free, as in isolated rules tests.
                error = (game.X_ERROR_RATE * defender.error / _ERROR_NORM[pos]
                         if error else 0)
        return hit, min(error, 1 - hit)

    def arm(self, reading):
        """For unlocated hits use the trio's mean, missing arms neutral."""
        if reading.fielder in _OF:
            return self.defense.get(reading.fielder, _AVERAGE).arm
        if reading.fielder is None:
            return round(sum(self.defense.get(p, _AVERAGE).arm for p in _OF) / 3)
        return 0

    def moving(self, state):
        return (self.hit_and_run and state.outs < 2 and state.bases[0] is not None
                and state.bases[1] is None and state.bases[2] is None)

    def _steal(self, state, pitcher, ctx, rng):
        runner = state.bases[0]
        p = game.steal_success_probability(ctx, getattr(runner, "stealing", None))
        adjustment = self.defense.get("c", _AVERAGE).arm
        if self.hold:
            adjustment += _header(pitcher)[0] - 2
        state.bases[0] = None
        if rng.random() < min(.99, max(.01, p + adjustment / 20)):
            state.bases[1] = runner
            state.events["SB"] += 1
        else:
            state.outs += 1
            state.events["CS"] += 1
            state.caught_stealing = True

    def before_pitch(self, state, pitcher, ctx, rng):
        """Return true if a runner made the last out before the next PA."""
        runner = state.bases[0]
        if runner is None or state.bases[1] is not None:
            return False
        if self.pickoffs:
            state.events["opp_pickoff"] += 1
            if rng.random() < PICKOFF_RATE * (1 - _header(pitcher)[0] / 10):
                state.bases[0] = state.fresh = None
                state.outs += 1
                state.events["PO"] += 1
                return state.outs == 3
        if self.moving(state):
            # Runner breaks on the pitch, not on a separate steal attempt.
            state.fresh = None
        elif state.fresh is runner and (self.hold or "c" in self.defense):
            state.fresh = None
            state.events["opp_steal"] += 1
            attempt = game.steal_attempt_probability(ctx, getattr(runner, "stealing", None))
            if self.hold:
                attempt *= .75
            if attempt and rng.random() < attempt:
                self._steal(state, pitcher, ctx, rng)
        return state.outs == 3

    def adjust(self, state, reading, category, stars, runner, batter, pitcher, ctx, rng):
        """After errors and X resolution, modify only the affected plays.

        None as the returned category means this method resolved the play.
        Other plays still use the ordinary engine for runner movement.
        """
        moving = self.moving(state)
        held = self.hold and state.bases[0] is not None and state.bases[1] is None
        drawn_in = self.infield_in and state.bases[2] is not None and state.outs < 2
        if held:
            state.events["held"] += 1
        if drawn_in:
            state.events["infield_in"] += 1
        if moving:
            state.events["H&R"] += 1
        if category == OUT and reading.kind == "groundball":
            if "++" in reading.text and (held or drawn_in):
                state.events["position_hit"] += 1
                return reading, SINGLE, 2
            if drawn_in:
                state.outs += 1
                if all(b is not None for b in state.bases):
                    state.events["home_force"] += 1
                    state.bases[:] = [runner, *state.bases[:2]]
                else:
                    state.move_up((1, 0))
                return reading, None, stars
        if moving:
            if category == SO:
                state.outs += 1
                state.events["SO"] += 1
                self._steal(state, pitcher, ctx, rng)
                if state.bases[1] is None:
                    state.events["DP"] += 1
                    state.events["DP_K_CS"] += 1
                    state.events["H&R_DP"] += 1
                return reading, None, stars
            if category == OUT and reading.kind == "lineout":
                state.outs += 2
                state.bases[0] = None
                state.events["H&R_DP"] += 1
                state.events["DP"] += 1
                state.events["DP_LINE"] += 1
                return reading, None, stars
            if ((category == OUT and reading.kind == "groundball")
                    or (category == SINGLE and stars == 0)):
                letter = _header(batter)[1]
                if rng.random() < _TIMING[letter]:
                    if category == SINGLE:
                        stars = 2
                    else:
                        reading = reading._replace(letter="C")
        return reading, category, stars
