# strat-o-gen — notes for Claude

A local web app (Flask, pure Python) that generates statistically accurate,
printable Strat-O-Matic baseball cards (basic side and advanced L/R platoon
side) for any player-season in the bundled Lahman database, plus a game
engine that plays them. `README.md` is the full reference (how generation
works, accuracy numbers, limitations, layout); `STRAT_CARD_MAKER_SPEC_v2.md`
is the original spec. Read the README sections you need before changing a
model.

## The owner

The owner is the only user. There is no CI, and they don't read the code
or run the tests: keeping the suite green and the README's numbers true is
your job. They launch the app on Windows (`Start Strat-O-Gen.vbs`), so keep
runtime pure Python with Flask as the only dependency. When you need them
to change a setting, give one copy-paste block. Summaries should be brief
and plain.

## Branch

As of 2026-12 all recent work lives on `ccr-d372cee0-gfq9do` (PR #13), about
100 commits ahead of `main`, unmerged. Work there (or merge it first) —
`main` is far behind.

## Commands

```bash
python3 -m pip install flask pytest       # once (or use a venv; see README)
python3 -m pytest -q                      # ~25 s, ~1,320 tests, must stay green
                                          # ("no tests ran" = Flask missing)
python3 app.py --no-browser               # web app on http://localhost:5001
python3 generate_card.py "Willie Mays" 1965 [--advanced] [--pitcher]
python3 tools/engine_sweep.py             # engine vs 248 real league-seasons (minutes)
python3 tools/validate_card.py --all      # check every real-card transcription
```

## How the project works (principles that have held up)

- **Real cards are ground truth.** `data/real_cards/` holds 14 plain-text
  cards and 108 JSON sides (73 cards). The generator inverts the
  scorer (`stratogen/benchmark.py`): a card's exact expected rates against
  a league-average opponent must reproduce the player's season, and a
  generated card may trail the real one by at most 0.002 per PA in any
  category.
- **Fit on evidence, verify out of sample.** Constants are fitted to the
  real cards with leave-one-out or held-out checks, and players with many
  cards (Bill Virdon has eleven seasons) are weighted once per player so
  one man doesn't outvote everyone. When a refit doesn't beat the current
  fit out of sample, keep the current one and say so. The engine's
  constants are fitted on training seasons (years divisible by 4) and
  verified on the other 186 (`tools/engine_sweep.py`).
- **Tests are bounded at the achieved level**, with the numbers and the
  misses written in the docstring. When new evidence moves a number,
  re-measure and update bound, docstring and README together.
- **Real cards aren't perfect.** A real card that misses a bar for a
  genuine reason gets a documented, per-category tolerance
  (`TOLERANCES` / `TOLERANCE_REASONS` in `tests/test_transcriptions.py`,
  `ADV_SIDE_EXEMPT` in `tests/test_platoon.py`), never a loosened bar.
- **Golden hashes** pin generated cards (`_BASIC_GOLDEN` in
  `tests/test_platoon.py`). When a change moves one, verify exactly what
  moved (targets, chances, warnings) and add a line to the changelog
  comment above the table before re-pinning.
- **No workarounds.** Fix the data or the model rather than special-casing
  around it; generation warns explicitly about what a card can't express.
- **Respect sites' bot protection** when fetching anything (see
  `docs/CARD_HUNTING.md`).

## Growing the card corpus

This is the main open line of work: the owner wants as many real cards as
possible. `docs/CARD_HUNTING.md` is the full brief (tools, format,
quality bar, what's already mined, open leads). Hunters can run as
parallel sub-agents, one source each in its own worktree; tell them to
commit and push often (a container restart once lost an unpushed batch).

### Merging a card batch

1. Merge the hunter's branch; run `python3 tools/validate_card.py --all`
   and `python3 -m pytest -q`.
2. Expect fallout, and handle it on the evidence, not by loosening tests.
   Past batches needed: corpus count pins (`test_loads_all_cards`,
   `tests/test_card_text.py`); the unofficial-card set; the
   `NO_MAX_EFFORT_LINEOUT` list; documented tolerances and
   `GENERATED_TRADEOFFS`; and refits whose tests compare to corpus
   means — the `*`/`**` hit shares (`test_hit_symbol_shares_are_the_real_card_means`),
   the platoon usage model (`test_share_model_against_printed_percentages`),
   stealing/running (`tests/test_ratings.py`), fielding
   (`tests/test_fielding.py`) and the advanced ratings
   (`tests/test_advanced_ratings.py`, where new cards land in the held-out
   test automatically).
3. If a generator constant changed, rerun `tools/engine_sweep.py` and
   compare with the README table.
4. Regenerate the inventory (`python3 tools/real_cards_inventory.py`
   into `data/real_cards/transcriptions/README.md`) and update the counts
   in README.md and that README.

## Known weak spots (documented, not yet fixed)

- Outfield arm ratings: 1/17 exact on held-out cards. Arms that deterred
  runners (Harper −4, Cespedes −5) read as average from assists.
- Starter endurance for workhorses: Drysdale 1965 prints 8, Cuellar 1971
  9; the formula gives 7 (complete games may matter; two cards aren't
  enough to fit).
- Fielding ratings from reputation (Virdon cf-1 for a decade reads as
  average); relievers printed pitcher-4 on average box scores.
- Catcher `T-1-N` formula is contradicted by Ramos 2010.
- Pitcher hold has no Lahman basis (a handedness prior).
- Platoon usage for individual players is a model (Lahman has no splits);
  real cards print each player's noisy actual split.

Each is described with numbers in the README's "Advanced-side ratings"
and "Known limitations" sections. Fix one only when new cards give
enough evidence to beat the current fit out of sample.
