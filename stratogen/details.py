"""Optional advanced-card estimates. See docs/CARD_DETAILS.md for validation.

These are display annotations only. They never change an outcome, supply an
alternate reading or tell the engine when to attempt a steal.
"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from .model import Card, DICE_WEIGHTS, HR, OUT, SINGLE, SO

GLYPHS = {"diamond": "◆", "downTriangle": "▼", "upTriangle": "△",
          "omega": "Ω", "questionMark": "?", "bullet": "●"}

NOTE = ("Show estimated symbols and stealing details. "
        "These annotations do not change the simulation.")


@lru_cache(maxsize=1)
def _roll_options():
    """Group all 2d6 subsets by probability mass (numerator out of 36)."""
    options = defaultdict(list)
    for mask in range(1 << 11):
        rolls = tuple(r for r in DICE_WEIGHTS if mask & (1 << (r - 2)))
        options[sum(DICE_WEIGHTS[r] for r in rolls)].append((mask, rolls, _compact(rolls)))
    return options


def _compact(rolls):
    """Use commas for pairs, ranges for longer runs."""
    parts = []
    i = 0
    while i < len(rolls):
        j = i + 1
        while j < len(rolls) and rolls[j] == rolls[j - 1] + 1:
            j += 1
        if j - i > 2:
            parts.append(f"{rolls[i]}-{rolls[j - 1]}")
        else:
            parts.extend(map(str, rolls[i:j]))
        i = j
    return ",".join(parts) or "-"


@lru_cache(maxsize=None)
def _roll_pair(first, second):
    """Disjoint sets of the requested mass, favoring short printed lists.

    Break ties in favor of tight clusters, then the first set on low sums
    and the second on high ones.
    """
    options = _roll_options()
    best = None
    for mask, a, before in options[first]:
        for other, b, after in options[second]:
            if mask & other:
                continue
            span = a[-1] - a[0] + (b[-1] - b[0] if b else 0)
            # Count printed endpoints, so 12 isn't penalized for two digits.
            length = sum(before.count(c) + after.count(c) for c in ",-")
            rank = (length, span, sum(a) - sum(b), before, after)
            if best is None or rank < best:
                best = rank
    # 2d6 admits all pairs with first >= 1, second >= 0, sum <= 36.
    return f"{best[3]}/{best[4]}"


def stealing_detail(stats: dict) -> str | None:
    """Estimate the two roll lists and d20 numbers from a batting line.

    A recorded zero and an unknown count are different. In particular, do
    not assume a perfect success rate in seasons without caught stealing.
    """
    incomplete = set(stats.get("missing") or ()) | set(stats.get("partial") or ())
    sb, cs = stats.get("SB"), stats.get("CS")
    if incomplete & {"SB", "CS"} or sb is None or cs is None:
        return None
    if sb == 0:
        return "-/- (---)"
    # Singles, walks and HBP are a proxy for chances to run. Pinch runners
    # with no recorded arrivals at first cannot be estimated this way.
    first_base = (stats.get("H") or 0) + (stats.get("BB") or 0) + (stats.get("HBP") or 0)
    first_base -= sum(stats.get(key) or 0 for key in ("2B", "3B", "HR"))
    if first_base <= 0:
        return None
    attempts = sb + cs
    success = sb / attempts
    activity = attempts / first_base
    star = sb >= 10 or activity >= .08
    high = min(20, max(13, round(20 * success)) + (2 if star else 0))

    # The lower the success rate, the more total dice chances the examples
    # allocate per attempt. Below 60%, some of them go after the slash.
    if success < .60:
        scale = 370 if success <= 1 / 3 else 200
        low = max(1, round(10 * success))
    else:
        if high == 13 or (star and high == 15):
            scale = 120 if star else 130
        else:
            scale = 72 / (1 + .1 * (high - 15))
        low = min(high - 1, 15, round(9 + 18 * activity)) if activity >= .10 else 6
    total = min(36, max(1, round(scale * activity)))
    before = total if success >= .60 else max(1, round(total * success / .65))
    rolls = _roll_pair(before, total - before)
    return f"{'*' if star else ''}{rolls} ({high}-{low})"


def _choose(costs, target, singles=()):
    """Closest weighted subset. Prefer common readings, then fewer cells."""
    best = {(0, 0): (0, ())}
    for key, cost in costs.items():
        weight = DICE_WEIGHTS[key[1]]
        for (total, hits), (penalty, cells) in list(best.items()):
            new = (total + weight, hits + (weight if key in singles else 0))
            if new[0] > target + 3:
                continue
            candidate = (penalty + weight * cost, cells + (key,))
            if new not in best or (candidate[0], len(candidate[1])) < (
                    best[new][0], len(best[new][1])):
                best[new] = candidate
    choice = min(best, key=lambda p: (abs(p[0] - target), p[0], abs(p[1] - 2),
                                      best[p][0], len(best[p][1])))
    return best[choice][1]


def grid_markers(card: Card) -> dict[tuple[int, int], tuple[str, ...]]:
    """Return optional display markers for one advanced grid, by column/roll.

    Keep the ordinary readings intact. Reserve △ for transcriptions since a
    generated grid has no alternate split for it. Never mark a fielding X,
    injury or max-effort result.
    """
    batter = card.card_type == "batter"
    marks = defaultdict(list)
    diamonds, singles, others, bullets = {}, {}, {}, {}
    chances = card.chances()
    for col in sorted(card.columns):
        for roll, pieces in sorted(card.columns[col].items()):
            key = col, roll
            if any(s.injury or "as many outs" in s.text for s in pieces):
                continue
            hr = any(s.category == HR for s in pieces)
            if hr and all(s.category == HR or (
                    s.text.startswith("flyball") and s.text.endswith("B")) for s in pieces):
                diamonds[key] = 0
            if len(pieces) != 1:
                continue
            piece = pieces[0]
            text = piece.text
            if piece.category == SINGLE:
                singles[key] = int("*" in text)
            if not batter and piece.category in (SO, OUT):
                bullets[key] = int(piece.category != SO)
            if piece.category != OUT:
                continue
            if text.startswith("flyball") and text.endswith("B"):
                if batter:
                    marks[key].append("questionMark")
                if "(cf)" not in text:
                    diamonds[key] = 1
            if text.startswith("groundball"):
                if batter and text.endswith("C") and ("(1b)" in text or "(2b)" in text):
                    marks[key].append("underline:C")
                if not batter and text.endswith("A"):
                    marks[key].append("underline:A")
            if batter:
                others[key] = int(not text.startswith(("popout (ss)", "popout (2b)")))
            elif text.startswith("flyball") and text.endswith("C"):
                others[key] = 0
            elif text.startswith("groundball") and text.endswith("A"):
                others[key] = 1

    for key in _choose(diamonds, min(8, round(chances[HR]))):
        marks[key].insert(0, "diamond")
        others.pop(key, None)
        bullets.pop(key, None)
    # Every marked grid in the corpus devotes five chances to ▼, normally
    # two on a single and three on an out.
    if chances[SINGLE] >= 3:
        for key in _choose({**singles, **others}, 5, singles):
            marks[key].insert(0, "downTriangle")
            singles.pop(key, None)
            bullets.pop(key, None)
    if batter:
        for key in _choose(singles, 4):
            marks[key].insert(0, "omega")
    else:
        for key in _choose(bullets, 10):
            marks[key].append("bullet")
    return {key: tuple(value) for key, value in marks.items()}
