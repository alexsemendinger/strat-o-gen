# Strat-O-Matic Card Maker

Generate statistically accurate, game-usable Strat-O-Matic baseball cards
for **any player season from 1871 to 2025** — batters and pitchers, every
era, fully offline.

## Quick start

**Windows:** double-click `Start Strat-O-Gen.vbs` (first time: see
[WINDOWS_SETUP.md](WINDOWS_SETUP.md)). The app starts in a minimized window
on the taskbar and your browser opens by itself; close that window to quit.
Starting it again while it runs just opens the browser again.

**Mac / Linux (with [uv](https://docs.astral.sh/uv/) — easiest):**
```bash
uv run app.py        # uv reads the script's dependency metadata and
                     # provisions Flask itself; no venv, no pip
```

**Mac / Linux (plain Python 3.9 or newer):**
```bash
python3 -m pip install flask     # 'python3 -m pip' ensures pip and python3
python3 app.py                   # match; bare 'pip' may be a different Python
```
If pip refuses with an "externally managed environment" error (newer
Homebrew/Debian Pythons; `--user` installs are refused too), use uv above
or a virtual environment:
```bash
python3 -m venv .venv && .venv/bin/python -m pip install flask
.venv/bin/python app.py
```
The app opens your browser once it is ready, at http://localhost:5001 (or
the next free port when another program has 5001). Options: `--port N`
(or `STRATOGEN_PORT=N`) and `--no-browser`.

**Command line:**
```bash
python3 generate_card.py "Willie Mays" 1965
python3 generate_card.py "Nolan Ryan" 1972               # pitchers get pitcher cards
python3 generate_card.py "Babe Ruth" 1918 --pitcher      # choose for a two-way season
python3 generate_card.py "Tom Seaver" 1969 --html seaver.html
python3 generate_card.py "Aaron Judge" 2024 --advanced   # L/R platoon side
python3 generate_card.py "Frank Thomas"                  # lists players, IDs, seasons
python3 generate_card.py --id thomafr04 2000             # pick one by ID
python3 generate_card.py --team NYA --year 1927          # printable team sheet
```

The only runtime dependency is Flask. The app works offline with the
bundled [Lahman database](https://sabr.org/lahman-database/), a small
[Gold Glove extract](data/lahman/README.md), and verified
[Retrosheet splits and pitcher workloads](data/retrosheet/README.md).
There are no additional setup steps for the historical data.

## What you get

- **36 sample cards** in six groups. Try Shohei Ohtani as both a batter
  and a pitcher in 2022, or compare seasons with the year picker and arrows.
  Each selection generates both sides from the same stats as a search.
- **Actual vs. basic vs. advanced** in one table. On the advanced side,
  open **Compare by opponent hand** to see the counts behind each grid
  when play-by-play is available. For example, Aaron Judge hit 16 homers
  against lefties and 42 against righties in 2024. The card reproduces
  both totals to the nearest homer.
- **Name autocomplete:** start typing and pick the player (career span and
  position shown; "Griffey Jr.", "A.J. Pierzynski" and curly apostrophes
  work). Pitchers default to their pitcher card; two-way seasons (Ruth
  1918, Ohtani) offer both.
- **Both sides of every card.** The basic side: the classic 3-column ×
  11-row grid with d20 splits, baserunning symbols (`SINGLE*`,
  `DOUBLE**`), groundball A/B/C ratings, X-chart chances on pitcher
  cards, stealing/running ratings, one injury result and one max-effort
  lineout per batter card, and the season record. The advanced side
  (`--advanced` on the command line): two full grids vs left- and
  right-handed opponents, each under a banner with its share of plate
  appearances ("28% AGAINST LEFT-HANDED PITCHERS") and, for batters, a
  Power-N/W rating, topped by the advanced ratings (error numbers, arms,
  bunting, hit & run, hold, wp/bk, endurance).
- **An honesty table for each side:** what the card produces over the
  season's effective plate appearances (or batters faced) against a
  league-average opponent, alongside the actual counts. Advanced projections
  use the printed matchup percentages and include HBP. The individual
  matchup tables use the actual number of opportunities on each side,
  so rounding can produce small differences.
- **Warnings** in plain English whenever the card can't fully capture the
  season (see *Known limitations* below) or the era's data is incomplete.
- **Team sets:** every card for a team-season (see *Team sets*).
- **Printing at real size:** a basic side prints 2.6 × 4.1 in (6.7 pt
  type, scaled down a little for a card whose entries wrap a lot, so
  every card comes out the real height), the advanced side's two grids
  side by side at 5.2 × 4.1 in; print the side shown or both; team sheets print 4 basic sides or 2 advanced sides
  per page (Letter or A4). Keep the browser's print scale at 100%.
- **Downloads:** "Save card" writes a standalone HTML file (both sides,
  printable, with the warnings and honesty tables); "Save card data"
  writes JSON `{"basic": ..., "advanced": ...}`, each side in the
  transcription schema of `data/real_cards/transcriptions` (`3col` with
  its stat record; `6col` from `card_json.advanced_card_to_json`).

Same player + year always produces the same card.

## Team sets

Real Strat-O-Matic is played with whole teams. In the app's **Team set**
tab, pick a season to list its teams (by league, in standings order, with
W-L), then a team: every card on the roster is made in well under a second
and shown as a grid (basic or advanced sides), with **Print sheets** (basic
sides, advanced sides, or both) and **Save team sheet** (a standalone
printable HTML file). Command line:
`python3 generate_card.py --team NYA --year 1927 [--sides basic|advanced|both] [--html FILE]`.

- **Who gets a card:** batters with about 50 plate appearances *for this
  team* over a 154-game season and pitchers with about 20 innings, scaled
  to the schedule (0.32 PA and 0.13 IP per team game, at least 10 PA /
  3 IP). Everyone else is listed under "Left out" with the reason.
- **Pitchers who batted** get only their pitcher card unless they also
  played 15+ games off the mound (Wes Ferrell); two-way players (Ruth
  1918, Ohtani) get both cards.
- **Traded players** use their full-season line, as Strat-O-Matic does;
  their card prints the set's team, and they are labeled in the set.

## How it works

Strat-O-Matic resolves each plate appearance on the batter's card or the
pitcher's card with equal probability (white die 1-3/4-6), with 2d6 picking
the row and a d20 resolving split chances. Each card carries 108
probability-weighted "chances"; a full batter+pitcher cycle is 216.

A card therefore encodes the player's **deviation from league average** —
the opposing average card supplies the baseline:

```
card_chances(outcome) = (2 × player_rate − league_rate) × 108
```

League rates are computed per year and league from the Lahman data (all
eras, including the Negro Leagues), so a 1908 card and a 2019 card are
built against their own run environments. Rates are per effective PA
(AB + BB − IBB + HBP + SF); for pitchers that means batters faced less
intentional walks and sacrifice hits. The verified play-by-play supplies
missing sacrifice totals for qualifying seasons. Otherwise
`simulate.pitcher_effective_pa` estimates them using each stint's own league.
Pooled leagues use the same pool of hitters and pitchers. Pitcher cards additionally carry the
standard 30-chance X-chart block (defense-dependent results, yielding
X_SINGLE_RATE = 4.1 singles per 30 with average defense, fitted to the
real cards — see below), shrunk
automatically for extreme modern relievers whose strikeouts don't fit or
who allowed fewer hits than the block's own singles. The block uses the
real cards' standard fielders — 30 chances split ss 7 / 2b 6 / 3b 3 /
c 3 / cf 3 / 1b 2 / lf 2 / p 2 / rf 2, as 42 of the 47 official real
pitcher grids print it (the other five are bigger relief blocks containing
it) — laid
out like one of the 32 distinct real layouts; a shrunken block keeps the
closest exact-sum share of each fielder. Where the play-by-play matches, the generator uses the pitcher's
actual doubles and triples allowed on both sides. It fits them into the
hits left after home runs and X-chart singles. Elsewhere, non-HR hits
follow the league's 1B/2B/3B mix with the X singles taken out of singles.

This formula was validated against real cards: hand-counting Barry Bonds's
2001 card gives 22 HR / 41 BB / 12 K chances; the formula predicts 21.8 /
40.2 / 12.1. Nolan Ryan's 1972 card carries 47 strikeout chances; the
formula predicts 46.1.

Below 50 PA (or batters faced) a season's rates are blended toward the
league's as if it had 50, so a 1-for-1 cup of coffee doesn't print 108
singles; real cards from 65 PA up match the unblended formula.

Outs are allocated, not drawn: once the hits, walks and strikeouts are
placed, every remaining out piece is assigned a type (batter cards 55%
groundball / 22% flyball / 10% lineout / 12% popout / 1% foulout, pitcher
cards 26/48/10/16/0, as measured on the real cards), a letter (the
player's groundball-A share from his GIDP rate) and a fielder by quota,
so every card realizes its mix. The max-effort lineout and the injury sit
on 1-chance rows (dice 2/12) as on every real card, and `++` goes on
groundball-A results.

## How we know the cards are good

`data/real_cards/` contains transcribed real cards used as ground truth:
14 in a plain-text format (`*.txt`) and the rest in a richer JSON format
(`transcriptions/`, capturing both the basic and advanced/platoon sides plus
situational symbols — see that directory's README and SYMBOLS.md): photos
of physical cards, Strat-O-Matic's own published card images and exact
365 card pages, and scans archived from collectors' blogs. The test
suite computes each card's **exact** expected outcome rates (no simulation
noise — the dice probabilities are summed in closed form) against a
league-average opponent and compares them to the player's actual season line:

- Real official basic batter cards land within **.000–.009 of the
  season batting average** (41 cards, median .005; BA compared on the
  season's own at-bats, so matching hits means matching BA). Extreme
  seasons cost more: the real Aaron Judge 2024 card under-prints his HR
  (basic side) and strikeouts (both sides), though a card can hold all of
  them — the generated one fits HR, BB and SO exactly. Chapman 2014's 52%
  strikeout rate is more than any 108-chance card can express, two
  tiny-sample cards (Choate 2014, Ramos 2010) and the two 1941 magazine
  facsimiles (intentional walks unrecorded that year) miss in one or two
  categories. Those cards are tolerated for exactly those categories,
  each with its reason (`tests/test_transcriptions.py`); every other
  category is held to the bars.
- Generated cards must stay **within 0.002 per PA of the real card in
  every category**: the 14 fixtures (`tests/test_benchmark.py`), the basic
  sides of the JSON cards with a real season
  (`tests/test_transcriptions.py`, two named trade-offs: Silvera 1949's
  and Rapp 1952's singles, where clamped extra-base hits come out of
  singles to keep total hits exact) and the advanced sides
  (`tests/test_platoon.py`). On
  the fixtures they currently match or beat the real card everywhere.
- That comparison is not neutral: generated cards are built by inverting
  the tester (same X hit rate, average cards, HBP and sacrifice handling),
  so an error in those assumptions counts against the real cards only.
  The tester's own parameters are checked against the real cards: the
  X hit rate the first 15 official pitcher cards implied was 4.15 ± 0.36
  per 30, which put the community figure of 4.9 2.1 standard errors high;
  fitted on 14 cards, the rate predicted the 15th card's hits allowed
  better than 4.9 on 13 of 15, so the constant is now 4.1. Over the 19
  cards now in the corpus the median is 4.01 (mean 3.66 ± 0.45, or 3.97 ±
  0.33 without Chapman 2014, whose card prints no hits at all and still
  allows too many).
- A deterministic sweep of ~600 random pool seasons (`tests/test_sweep.py`)
  checks validity, layout precision (every category within 0.11 chances
  of its target) and the batter-card conventions beyond the fixtures.
- Unofficial cards (uncertain provenance, probably genuine) are held to
  the same per-card bars, but left out of the aggregate accuracy guard.

Run the suite (with uv, nothing to install first):
```bash
uv run --with flask --with pytest python -m pytest
```
or in a virtual environment with Flask and pytest installed:
`python3 -m pytest`. (On Pythons that refuse a plain `pip install`
with an "externally managed environment" error, use uv or a venv.)

## Advanced (platoon) cards

`generate_advanced_batter_card` / `generate_advanced_pitcher_card`
(command line: `--advanced`, plus `--json FILE`) build the advanced side:
two full 108-chance grids — batters vs LHP/RHP, pitchers vs LHB/RHB — each
reproducing the player's line *in its matchup* against that matchup's
average opposing grid:

```
grid_chances = (2 × player_rate_in_matchup − league_rate_in_matchup) × 108
```

### Historical matchups

The web app, team sets and CLI use the same pipeline in `stratogen/service.py`.
The [offline extracts](data/retrosheet/README.md) cover American, National
and Federal League seasons from 1907 through 2025. They contain 106,510
verified full-season lines. **69,312 qualify for individual splits** after
requiring 50 effective opportunities and a nonzero printed percentage
against each hand. This includes all 2,333 eligible batter and pitcher
seasons in 2024–25. The opposing hand for a pitcher is the side from
which the batter hit.

- The importer checks counts against Lahman. A mismatched season, a stint
  that differs from the whole season, a very small sample or missing data
  uses the league model. The advanced side says which source it uses.
  Some games through 1968 include reconstructed plays. Before 1955 walks
  include intentional walks. In 1908–30 and 1939 sacrifice flies counted
  as sacrifices and are removed with bunts.
- Rounding the two percentages can change the weighted season line.
  `stratogen/splits.py` preserves the gap between left and right rates and
  centers them on the season total. With fewer than 50 opportunities on
  the smaller side the gap is blended toward the league model in proportion
  to sample size. A 20-opportunity side gets 40% of the observed effect.
- The other card alone can produce more of an outcome than the player
  had against that hand. Where possible the generator moves chances
  between grids to keep the season total. It protects batter home runs
  when reducing other hits and budgets for pitcher N-HR before placing X
  singles. Very crowded grids can still need a narrower split or scaling.
  HBP uses a pair of whole chances chosen for both the season and the
  individual matchups.
- On matching official cards, the mean absolute miss in printed left-side
  percentage fell from **5.07 to 0.91 points** across 19 hitters (26 cards,
  each player weighted once), and **3.17 to 1.17** across 12 pitchers.
  Power agrees on **48/52** labels, up from 44/52 for the same players
  with league splits. All categories meet the shared 0.002-per-PA bar
  against the printed sides. See `tests/test_historical_splits.py`.

Run `python3 tools/split_sweep.py` to measure how closely the generated
grids reproduce the 2024–25 matchups. The check covers **1,062 batter
and 1,271 pitcher seasons** with usable splits. It also validates the
layout of both sides of every card. For each opposing hand, multiply
the card's expected rate by the actual opportunities, then sum absolute
errors and divide by total opportunities. Lower numbers mean a closer
match to the season that supplied the data. This measures reconstruction
and says nothing about future performance.

| Absolute error per 1,000 opportunities | Hits | 2B | 3B | HR | Walks | Strikeouts |
|---|---:|---:|---:|---:|---:|---:|
| Batters, league model | 15.16 | 7.67 | 2.25 | 5.45 | 10.57 | 18.30 |
| Batters, recorded splits | 2.52 | 1.58 | 1.21 | 0.38 | 2.25 | 2.66 |
| Pitchers, league model | 18.71 | 12.75 | 3.98 | 8.05 | 13.78 | 22.61 |
| Pitchers, recorded splits | 1.27 | 2.23 | 1.42 | 2.77 | 1.82 | 1.51 |

### League model and shared rules

- **Estimated splits.** When individual splits are unavailable the
  generator uses the league-average platoon effect for that hand. A lefty
  hitter vs lefties strikes out 1.22× and homers 0.76× as often. Switch
  hitters bat opposite-handed with no modeled individual split. Each
  league-year's left/right/switch mix weights matchup rates so they
  reproduce the league line. The bare `generate_advanced_*` functions
  use this model unless supplied with observed counts. Use
  `service.make_cards` for automatic data selection.
- **Estimated percentages.** Batters face lefties at the league's LHP share,
  part-time righties more (platoon players start against lefties) unless
  they started most of the games they played (a regular who was hurt,
  called up or traded isn't platooned: games started / played from
  Appearances). Pitchers face left-side hitters (switch hitters included
  vs a righty) at the league share times a factor for hand and role:
  relievers are used against same-handed hitters and starters face
  stacked lineups (right-handed starters 1.04, right-handed relievers
  0.89, left-handed starters 0.81, left-handed relievers 1.30, mixed by
  the share of innings in relief). Mean error vs the real cards: 4.7
  points per batter (24 players; real splits swing — Virdon printed 7% to
  44% vs lefties across his seasons), 3.0 points over 13 official
  pitchers (4.3 leave-one-out).
- **Power N/W**, per batter grid: W below 1.35% HR per PA (capped at 1.35×
  the league rate in low-HR eras), and always when the N formula would
  clamp. Using league estimates, this matches 60 of 68 reference labels.
  A pitcher grid's
  N-HR is a `SINGLE**` for a W batter, so a W grid carries all of the
  batter's homers (2 × rate × 108): it never clamps, so a 0-HR season is
  exact.
- **Pitcher N-HR.** Only Power-N hitters (share 1 − w of a matchup's PA,
  found by applying the Power rule to the whole league-year) can homer on
  a pitcher's N-HR, so his deviation from the average pitcher's N-HR count
  is amplified by 1/(1 − w), with the extra taken from his singles
  (w capped at 0.75 for dead-ball leagues, warned). That reproduces his line
  against the matchup's real N/W mix, and the league closes exactly.
- **HBP:** batter grids carry 2 × HBP rate × 108 as whole chances on the
  edge rows real cards use; pitcher grids carry none.
- Lines too extreme for one grid get a narrower split (warned).
  `card_json.advanced_card_to_json` writes the transcriptions' JSON schema;
  `card_text.render_advanced_card` renders plain text. The web app, CLI and
  team sets print the advanced-side ratings in the header
  (`stratogen/advanced_ratings.py`, via `stratogen/service.py`); the bare
  `generate_advanced_*` functions carry the basic header lines.

`tests/test_platoon.py` holds generated advanced cards to at least the
basic card's accuracy on the archetypes, and to at least the real advanced
cards' accuracy on the corpus. The advanced grids protect batter home runs and
allow genuine zero-homer hitters. Pitchers who allowed very few home
runs face a floor. Since W hitters bring their own homers, a pitcher
cannot allow fewer than lg_HR × (1 + w) / 2 per PA in that matchup
(basic floor is lg_HR / 2). The generator warns about these misses.
The real SOM pitcher cards don't seem to compensate for W hitters at all,
which leaves their pitchers' HR inexact in play.

## Known limitations (shared with official cards)

A card can't hold negative chances, so when a player is *below* league
average in a category, the opposing average card supplies more of that
outcome than the player actually produced:

- A never-strikes-out batter (Gwynn) will strike out at about half the
  league rate in play — more than he really did.
- A 0-HR season still yields about half the league HR rate on the basic
  card. (Fixed on the advanced side: such a hitter is Power-W and exact.
  The cost moves to HR-stingy pitchers, see above.)
- An elite control pitcher (Maddux) walks more in play than his real rate.

The generator redistributes what it can (clamped hit deficits are absorbed
by other hit types to preserve batting average and total hits) and **warns
explicitly** about what it can't. The real-card benchmark shows official
cards have exactly the same behavior.

Other simplifications:
- League splits remain estimates wherever the historical data cannot
  establish a complete matching season. For example, the 1927 events show
  90 strikeouts for Babe Ruth and Lahman records 89.
- Fielding ratings (1-5 per position, printed on the card header) are
  computed from range factor, fielding percentage, and catcher
  caught-stealing rates vs same-position/same-season peers in comparable
  leagues (AL+NL together from 1901; each Negro or 19th-century league on
  its own), blended over the prior two seasons and shrunk for small
  samples. Pitchers' range is chances per nine innings, so relievers and
  starters share one scale. Every position played is listed, as on real
  cards. Agreement with every range rating printed on the real cards:
  basic sides (14 fixtures + dated JSON cards) **43/80 exact, 73/80
  within one** and advanced sides **27/62 exact, 54/62 within one**.
  Pitchers remain 10/17 exact and 15/17 within one. A player with fewer
  than 15 games in an unfamiliar defensive role across three seasons
  gets a 4 if he has at least 15 games elsewhere. A Gold Glove at that
  position in the current or preceding four seasons can improve a 3 or
  worse by one grade. The award alone helps just two players in the
  sample. Across 34 position players the mean absolute error dropped
  from 0.581 to 0.522 grades (0.537 refitting with each player held out).
  Box scores still miss scouting judgments, including some elite fielders
  and relievers rated 4 on otherwise average numbers.
  Before 1954 the fielding data has no AL/NL corner-outfield split: the
  bundled Appearances table names the spots a player actually played
  (games in left, center and right), and each spot is rated on his
  combined outfield line, so a pre-1954 outfielder carries the same
  rating at every spot he played.
- Baserunning symbols: the `*`/`**` shares are the real cards' means for
  every batter (SINGLE** .35, SINGLE* .18, DOUBLE** .40; 37 cards, each
  player counted once); isolated power,
  which used to set them, anti-correlates with the real cards' shares.
  GIDP tendency sets the groundball-A (double play) share and speed the
  `++` count. With whole cells and only a few hit cells per category, a
  card's realized `*`/`**` mix only approximates the shares.
- Stealing ratings cap at A for seasons where caught-stealing wasn't
  tracked (mostly pre-1951): success rate is unknowable, so volume alone
  decides and the card carries a warning. AA requires a measured elite
  rate. Where stolen bases weren't recorded at all (NL 1876-85, AA
  1882-85, UA 1884) stealing is the neutral C. On the 48 dated real
  batter cards: 45 exact, all within one grade (Carey 1953's 2-for-3
  cameo, Linz 1963's 1-for-7 and Conor Jackson 2008's 10-for-12 miss).
  Original printings that a modern printing of the same season supersedes
  are left out: the 1960s originals rated by the rules of their day
  (Virdon 1960: stealing B on the original, C on the modern card).
- Running (1-8 .. 1-17) comes from Bill James's speed score, catchers
  3.5 slower: on the 48 dated real batter cards 23 exact, 40 within ±1,
  mean error 0.90. Reputation ratings (Mays 1965's 1-17 at 34) and slow
  sluggers the speed score reads as average (Adcock 1957 and Howard 1971
  print 1-8) are the big misses.
- HBP isn't placed on basic cards (official basic cards drop it too: their
  walk chances fit BB alone far better than BB + HBP); advanced batter
  grids carry it, as the real advanced cards do. A hit-by-pitch magnet's
  basic card warns how far his on-base % will run low (Ron Hunt 1971:
  .402 → .322 in play).
- Errors/X-chart resolution assumes league-average defense.

## Game dynamics are tested too

Per-PA rates aren't the whole game, so `stratogen/game.py` is a
simplified basic-game engine that plays full innings with real
baserunners. It has two layers.

**Card rules.** `*`/`**` advancement (`**` on a single or a double moves
every runner exactly two bases, no further; `*` one base on a single);
the no-asterisk running gamble (d20 vs the rating of the lead runner
already on base, +2 with two outs; the batter-runner never goes);
groundball A = double play, B = force at second with the batter safe,
C = everyone moves up, with an unforced runner on third scoring on A/B
grounders only when they're hit to the middle infield; flyball A = every
runner tags, B = sacrifice fly, C = hold; "into as many outs as
possible" lineouts (a triple play with two on); X chances resolved as
singles, errors, or the batted-ball out they are (DP grounders and sac
flies included; lineout/popout X hold the runners); `N-HR` by the
batter's power rating. The groundball/flyball readings follow the basic
chart as SOM league rule sheets describe it; the official chart isn't
reproduced. Advanced (platoon) cards play too: a batter reads his grid
for the pitcher's throwing hand, a pitcher his grid for the batter's
effective hand (switch hitters bat opposite the pitcher), and a Power-W
batter reads the pitcher's `N-HR` as `SINGLE**`.

**League context.** What cards don't carry is added at each
league-season's own rates, from the Lahman league totals of the Teams,
Pitching and catchers' Fielding tables (`league_context(year, league)`,
cached): hit-by-pitch (taken from out readings, where card outs absorbed
it; advanced batter grids print it themselves); errors (56%
reached-on-error — about 37% of all errors, two-thirds of the ROE,
through the X chart, the rest from ordinary outs — and 44% extra-base
errors on hits; card outs come from AB−H, so they already contain every
ROE and nothing is counted twice); stolen-base attempts and success
scaled by the runner's `stealing-X` letter (multipliers measured from
1951-2024 player-seasons; CS imputed from nearby seasons where it wasn't
recorded); wild pitches, passed balls and balks; sacrifice bunts and
intentional walks (both outside the cards' plate appearances; pre-1931
SH that include sacrifice flies are corrected). Opportunity rates and
the two error/DP shares are small constants calibrated on **training**
league-seasons (every year divisible by 4, 62 of them) and verified on
the 186 **held-out** ones; they were last re-fit after the card changes
(quota-allocated outs, fixed `*`/`**` shares) and the `DOUBLE**` fix,
and verified again after the X hit rate moved to 4.1 and the `*`/`**`
shares were refitted on the larger corpus.

**Accuracy.** League-average lineups (27 independently laid-out average
batter cards against 4 average pitcher cards, 30,000 half-innings) vs
the real league, per nine innings (27 outs — real games average ~8.9
innings), all 248 AL/NL seasons 1901-2024:

| era | train R sim/real | held-out R sim/real |
|---|---|---|
| 1901-1919 | 1.001 (sd 0.040) | 0.996 (sd 0.041) |
| 1920-1941 | 1.013 (0.027) | 1.004 (0.024) |
| 1942-1960 | 1.015 (0.012) | 1.013 (0.017) |
| 1961-1976 | 1.010 (0.016) | 1.015 (0.012) |
| 1977-1992 | 1.024 (0.021) | 1.015 (0.018) |
| 1993-2009 | 1.013 (0.015) | 1.019 (0.017) |
| 2010-2024 | 1.004 (0.025) | 1.011 (0.024) |
| all | 1.011 (sd 0.024), range 0.961-1.081 | 1.010 (sd 0.025), range 0.927-1.072 |

All but one of the 248 seasons land within ±8% (the extremes are 1916 NL
at +8.1% and 1901 AL at −7.3%); 94% of the training and 95% of the
held-out seasons are within ±5%. On the held-out seasons the other rates
average 0.99-1.02 of real; SB, CS, HBP, E, WP, SH and GIDP are within ±10%
in 95-100% of seasons, PB in 89% and IBB in 78%. Reproduce with
`python3 tools/engine_sweep.py` (a few minutes; `--out` saves per-season
detail). Double plays turned run 0.89 of real by design: the engine
turns DP grounders and max-effort lineouts only, not strike-'em-out-
throw-'em-out, liners or flies doubling a runner off, or outfield
assists. Weak spots: the dead-ball era drifts with the year (1901-1907
seasons score up to 7% low, 1914-1919 up to 8% high), sacrifice flies run
~6% high, and balks are noisy.

Before the league layer, the engine scored about 13% below real (sd 6%,
as low as −35%); a 0.75-1.05 band hid the gap. Adding the mechanics one
at a time (runs per 27 outs, 1901-2024 mean, in % of real runs): rule
fixes and card recalibration +1%, HBP +4%, errors +9%, WP/PB/BK +3%,
steals −2% (caught stealing outweighs stolen bases), sacrifice bunts
−2.5%, IBB +1%. In the dead-ball era errors alone are worth +22%.

The test suite pins each base-running rule with unit tests and checks
fifteen sampled seasons (three of them training) for runs within ±9%
per season and no era bias, SB/CS/HBP/E/GIDP/WP/PB/SH near the league's
rates (DP turned near its 0.89 expectation; per-season bands never
tighter than three standard errors of the season's event count), era
ordering, and that symbols, running and stealing ratings measurably move
scoring. League-average advanced cards (`average_advanced_card`, the
league's L/R/switch mix with Power-W batters, against an average lefty
and righty) score within the same ±9% in three sampled seasons. Not
simulated: pickoffs, hit-and-run, outfield arms, and infield-in /
holding decisions.

## Advanced-side ratings

`stratogen/advanced_ratings.py` uses Lahman and Retrosheet to estimate
the extra ratings printed on the *advanced* side.
The app displays them in the card header. The comparisons below use the
dated official JSON transcriptions. The first 19 advanced sides were the
original calibration sample and the next 19 are shown separately for
ratings that still use that fit. Where both sets informed a change the
table gives the combined results and available leave-one-player-out
(LOO) checks. The undated and Hall of Fame composite cards are excluded.
The four unofficial pitchers supply weaker checks only.

| Rating | Basis | Agreement |
|---|---|---|
| Error `eN` (fielders) | Errors per full game × season length (154/162): an absolute rate, not peer-relative. Cameo positions pool two prior seasons, then are floored at 2× the league rate; catchers net out 0.055 throwing errors per steal attempt | 11/19 exact, 16/19 within 1, all within 3; held out 10/19, 16/19 (Ramos 2010, a 21-game catcher with no errors, prints e8) |
| Error `eN` (pitchers) | Errors per 9 IP × season length | 7/7 exact (unofficial 4/4 within 1); held out 3/4, 4/4 within 1 |
| Outfield arm `(±N)` | Position-adjusted assists relative to each year's regulars, combining up to three seasons weighted by the square root of expected assists | 8/23 exact, 18/23 within one, up from 3 and 13. Player-weighted mean error 1.00 vs 1.97. LOO refitting both slope and window gives 1.14. Judge 2024 still reads 0 vs −4. |
| Catcher arm `c-N(±N)` | Caught-stealing % vs league (assists when steals weren't recorded) | 1/2 exact, 2/2 within 1; held out: Ramos 2010 prints −1, ours +1 |
| Catcher `T-1-N` | 7 + 2 × arm. The app flags this as a rough estimate | 1/2 exact in the original sample. Ramos 2010 prints T-1-12 with arm −1, contradicting this rule. |
| Passed balls `pb-N` | Passed balls per season ÷ 4 | 2/2 exact |
| Bunting A-D | Sacrifice hits vs league expectation (+3 pseudo-bunts) | 12/12 exact (LOO 9/12, 12/12 within 1); held out 11/19, 18/19 within 1 |
| Hit & run A-D | Strikeout rate vs league (contact) | 12/12 exact (LOO 11/12, 12/12 within 1); held out 14/19, 19/19 within 1; A cut unfitted |
| Pitcher `wp-N` | Wild pitches per 216 IP | 6/7 exact, 7/7 within 1; held out 4/4 |
| Pitcher `bk-N` | Balks per 300 IP | 6/7 exact, 7/7 within 1; held out 4/4 |
| Pitcher `hold ±N` | Steal success and frequency with runners aboard relative to the season, stabilized with one prior attempt. Falls back to LHP −3 / RHP 0 | 6/11 exact, 8 within one. Mean absolute error 0.91, LOO 1.18 vs 2.27 for handedness alone. Choate 2014 still reads +1 vs +5. |
| Pitcher bunting | Own sacrifice bunts vs pitchers' league rate. No plate appearances gives C | 7/7 exact, then 3/4 |
| `starter(N)` | Typical outing for a primary starter from median outs per start, shrunk toward a four-start prior. Season IP estimates for secondary starters or missing data | 7/7 exact including Drysdale 1965 (8) and Cuellar 1971 (9) |
| `relief(N)` | Upper quartile of relief outing length, mean as fallback. Dual-role pitchers get ⌈starter/2⌉ | 9/9 exact. Both sides agree on roles with all 32 dated official pitcher sides. Secondary roles require two starts or three relief outings. |
| `relief(N)/X` suffix | N without saves, otherwise nearest integer to 1.7 ln SV capped at 6 | 8/8 exact. Only Mendoza (6 saves, /3) and Gossage (30, /6) constrain the scale. |

Range (1-5), stealing and running come from `fielding.py` and
`ratings.py` (see *Known limitations* for their agreement on every real
card; on these advanced sides range is 19/34 exact, 32/34 within 1). The stealing detail (`*2-6,9/- (15-12)`) is parsed
(`parse_stealing_detail`) but not generated: the corpus doesn't pin down
its meaning.

## Repository layout

```
app.py                  Web app (Flask): page, JSON API, quiet launcher
templates/index.html    The page
static/                 Page script (app.js), styles (app.css), icon
generate_card.py        Command-line interface (cards, team sheets)
start_windows.bat       Windows launcher (finds Python, installs Flask once)
Start Strat-O-Gen.vbs   Windows double-click launcher (minimized window)
stratogen/
  service.py            The one card pipeline (web, CLI, team sets): both
                        sides, warnings, honesty tables, team sets, files
  examples.py           Curated sample selections
  splits.py             Verified matchup counts, rounding and rate balancing
  pitcher_usage.py      Verified pitching workloads and baserunning data
  model.py              Card data model, chance accounting, validation
  card_text.py          Parser/serializer for the plain-text card format
  card_json.py          JSON transcriptions: loader (both sides) + export
  lahman.py             Offline stats, league averages, handedness, teams,
                        rosters, name autocomplete (1871-2025)
  simulate.py           Statistical tester (exact expected rates + Monte Carlo)
  platoon.py            Platoon model: matchup rates, splits, shares, Power
  generate.py           Chance targets, clamping/redistribution, card layout
                        (basic cards and advanced platoon grids)
  benchmark.py          Scoring vs the real-card fixtures (both sides)
  game.py               Game engine: innings, baserunners, league running game
  ratings.py            Stealing/running ratings (fitted to real cards)
  fielding.py           Fielding ratings 1-5 (calibrated to real cards)
  advanced_ratings.py   Advanced-side ratings: e, arms, bunt, hold, wp/bk, endurance
  render.py             Card HTML, print CSS, stat formatting, honesty
                        tables, printable sheets
data/
  lahman/               Bundled Lahman database (gzipped CSVs)
  retrosheet/           Verified split and pitching extracts, build instructions
  real_cards/           Transcribed real cards = ground truth fixtures
    *.txt               14 cards in the plain-text format
    transcriptions/     73 more in JSON: 108 sides (basic + advanced, symbols)
tests/                  pytest suite (parser, data, benchmark, platoon, app,
                        CLI, service)
tools/
  retrosheet.py         Rebuild the two offline extracts from local events
  split_sweep.py        Compare reconstructed matchups with the league model
  validate_card.py      Check new real-card transcriptions (structure, record, bars)
  claim_card.py         Claim a card before transcribing (parallel hunters)
  engine_sweep.py       Engine vs all 248 AL/NL league-seasons (README table)
  real_cards_inventory.py  Inventory table for the transcriptions README
  som365/               Convert saved Baseball 365 card pages to corpus files
docs/CARD_HUNTING.md    How to find and transcribe more real cards
CLAUDE.md               Working notes for Claude Code sessions
```

`STRAT_CARD_MAKER_SPEC_v2.md` is the original project spec, kept for
reference; where it conflicts with this README, the README reflects what
was actually built.

## Updating for a new season

Download the new CSV release from https://sabr.org/lahman-database/ (every
January) and copy `Batting.csv`, `Pitching.csv`, `People.csv`,
`Teams.csv`, `Fielding.csv` and `Appearances.csv` into `data/lahman/` —
plain `.csv` files work; no need to gzip (when both `X.csv` and
`X.csv.gz` exist the newer one is read). Appearances names the corner
outfield spots for seasons without split fielding (before 1954).
`FieldingOFsplit.csv` isn't in the CSV release; export it from the Access
(.mdb) release with mdbtools (`mdb-export lahman.mdb FieldingOFsplit`) —
without it the new season's outfielders are still listed at the spots
they played (from Appearances) but rated on their combined outfield line.
The app's year bound updates automatically from the data.
You can also refresh the [optional AwardsPlayers.csv](data/lahman/README.md)
and [Retrosheet extracts](data/retrosheet/README.md). New seasons without
these supplements still work using the league model.

## Credits

- **Strat-O-Matic** is a registered trademark of the Strat-O-Matic Game
  Company; this is an independent fan project for personal use.
- Card-formula reverse engineering builds on Bruce Bundy's community
  research (somworld.com / cba-bb.net).
- Statistics: the Lahman Baseball Database (SABR), CC BY-SA 3.0.

The information used here was obtained free of charge from and is
copyrighted by Retrosheet. Interested parties may contact Retrosheet at
"www.retrosheet.org".
