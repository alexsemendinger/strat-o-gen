# Fielding and strategy reference

These optional rules are an original model for comparing baseball decisions.
The ordinary league simulation uses average defense and leaves these calls off.
A manager's choice stays in effect whenever its situation recurs. Compare runs,
outs and errors over many innings, since an individual roll can reverse the
apparent benefit.

## Manager's calls

| Call | When it applies | What happens |
| --- | --- | --- |
| Pickoffs | First occupied, second open, before a steal | A successful pickoff adds an out and removes the runner. A third out preserves the next batter for the next inning. |
| Hold the runner | First occupied, second open | Steal attempts fall by 25%. Add the pitcher's signed hold minus two points to the runner's chance on a 20-point scale. A grounder marked `++` can get through the vacated space. |
| Hit and run | A lone runner on first and fewer than two outs | The runner breaks with the pitch. This replaces a separate steal attempt or sacrifice bunt. A wild pitch, passed ball or balk can change the situation before contact. |
| Infield in | Third occupied and fewer than two outs | On a groundout, hold the runner at third and take the out at first. With bases loaded, force the runner out at home instead. The defense gives up the double play and risks a `++` hit. |

**Positioning takes precedence.** When either hold or infield in applies, a
`++` grounder becomes a single advancing existing runners two bases, as
documented in [the supplied notation](../data/real_cards/transcriptions/SYMBOLS.md).
The engine first resolves hit-by-pitch, errors and X chances. A single `+`
receives no special treatment. Unconfirmed marks such as triangles, diamonds,
bullets and underlines have no new triggers.

### Hit and run outcomes

| Reading | Effect |
| --- | --- |
| Grounder | Good timing turns the result into a productive groundout. The runner takes second. A mistimed play uses the normal reading, including possible double play. |
| Unmarked single | Good timing sends the runner to third. Otherwise use the usual advancement decision. A printed star or pair of stars always governs. |
| Strikeout | Score the strikeout and resolve the runner's steal against the catcher and hold. A failed steal is a double play. |
| Lineout | The runner is doubled off first. |
| Other readings | Use normal play, including forced advances on walks. |

The model assigns timing probabilities of 90%, 75%, 60%, 45% and 30%
to hit-and-run grades A through E. A missing grade uses C. These probabilities
and the hold adjustment are estimates for comparing decisions.

## Fielding

A named defender affects only his assigned position. Missing defenders use
average range, the season's error rate and a neutral arm. For an outfielder
listed in several positions, the first printed outfield arm travels with him.

| Rating | Effect |
| --- | --- |
| Range 1–5 | On an X reading multiply the ordinary single probability by the fielder's rating divided by three. Range 3 gives average coverage. `CATCH-X` uses the catcher. |
| Error `eN` | On an X reading with errors enabled, use 5% × N divided by the position's reference errors, capped at the probability remaining after hits. A missing error rating retains the league's X error probability. |
| Catcher arm | Add the signed rating to steal success on the 20-point scale. After any hold adjustment the final probability stays between 1% and 99%. |
| Outfield arm | Add the signed rating to the lead runner's speed on an unmarked single or double before deciding whether to take another base. Use the named outfielder, or the three outfielders' rounded mean for an unlocated hit. A negative arm deters attempts and improves the throw. |

Reference errors per 162 full games, rounded from the 2008–2024 AL and NL
Lahman fielding lines, are 12 for pitchers, 10 for catchers, 9 at first,
12 at second, 19 at short, 18 at third and 5 at each outfield spot. Using
this modern scale in earlier eras is an approximation.

The pickoff probability starts at **0.71%** per opportunity and is multiplied
by `1 − pitcher hold / 10`. Retrosheet shows 1,603 pickoffs in 226,223
opportunities across 1908, 1928, 1948, 1968, 1988, 2008 and 2024. Count a
new plate appearance with first occupied and second open. Count pickoffs
of the runner on first in that configuration, excluding plays already
scored as caught stealing. Individual rates vary widely. The hold multiplier
is a modeling choice. See [data sources](../data/retrosheet/README.md).

## Python example

```python
from stratogen.game import GameSimulator
from stratogen.lahman import default_db
from stratogen.service import make_cards
from stratogen.strategy import Fielder, Strategy

db = default_db()
hitters = make_cards(db, "judgeaa01", 2024, "batter").advanced
pitcher = make_cards(db, "skenepa01", 2024, "pitcher").advanced
calls = Strategy(
    pickoffs=True, hold=True, hit_and_run=True, infield_in=True,
    defense={"p": pitcher, "ss": Fielder(1, error=8), "rf": Fielder(2, arm=-4)},
)
# A repeated hitter isolates this matchup. A list of nine cards also works.
for plan in (None, calls):
    sim = GameSimulator([hitters] * 9, pitcher, seed=7, strategy=plan)
    print(sim.game_rates(2000))
```

Pass cards or explicit ratings at `p`, `c`, `1b`, `2b`, `3b`, `ss`,
`lf`, `cf` and `rf`. Cards must list the assigned position.
`game_rates` reports events per nine innings. Look for `PO` (pickoffs),
`H&R` and `H&R_DP`, `held`, `infield_in`, `position_hit` and
`home_force`, alongside `SB`, `CS`, `XB_try`, `XB_out`, `DP` and `R`.
A missing event count means zero.
