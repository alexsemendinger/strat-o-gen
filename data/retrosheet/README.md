# Historical matchups and pitching workloads

The information used here was obtained free of charge from and is
copyrighted by Retrosheet. Interested parties may contact Retrosheet at
"www.retrosheet.org".

These four offline tables summarize regular-season American, National and
Federal League games from 1907 through 2025. They use the
[December 2026 Retrosheet release maintained by Chadwick Baseball Bureau](https://github.com/chadwickbureau/retrosheet/tree/96130713c01dcd970e8aa9acf8d9e204ca199c8c),
the [Chadwick event parser](https://github.com/chadwickbureau/chadwick/tree/88308c6e68b6bae847e2bebbf9974f7c2d3bd96c)
and the bundled [Lahman database](https://sabr.org/lahman-database/)
for player IDs and independent checks. The app reads these files locally.

**Coverage varies.** Some early games have reconstructed play-by-play
(`.ED*` files through 1968). An exact season total cannot prove which
pitcher faced a particular batter in a reconstructed game. Even recent
sources can disagree, and the app falls back to estimates for missing
or incompatible lines. For example, the 1927 Babe Ruth events show 90
strikeouts, while his bundled season line shows 89. He gets no split row.

## What the tables measure

`splits.csv.gz` has 106,510 full-season lines, 69,066 batting and 37,444
pitching. The key is Lahman `playerID`, `yearID`, `kind` (batter or pitcher).
The `L_` and `R_` columns count effective PA, singles, doubles, triples,
homers, walks, strikeouts and hit batsmen against that **opposing** hand.
The final `TBF` column stores the pitcher's full batters faced count,
including sacrifices and intentional walks, so changes to Lahman's
`BFP` invalidate even an old season with no recorded `SH`. Batters leave
this column empty.
The parser uses the responsible batter and pitcher and applies hand
overrides and switch hitting. A missing opposing hand disqualifies that
line. The generator can use 69,312 lines with at least 50 effective PA
and two nonzero matchup percentages after rounding.

- Batters use AB + BB − IBB + HBP + SF. Pitchers use BFP − IBB − SH.
  Catcher interference counts toward BFP only. Sacrifice flies in
  1908–1930 and 1939 were recorded with sacrifices in Lahman and are
  excluded on both sides. Before 1955 the walk total includes intentional
  walks because Lahman does not distinguish them.
- The full line must match exactly one Lahman season for that Retrosheet
  ID. We check effective PA, hits, HR, walks, IBB, strikeouts, HBP and
  batting doubles and triples. For pitchers the full BF count must
  match even when Lahman omits SH. In those years we remove the actual
  sacrifices found in the events. Pitching doubles and triples allowed
  are only available in the events.

`pitching.csv.gz` has 42,657 pitcher-seasons. Every line agrees with
Lahman on appearances, starts and outs pitched. The same player can
qualify for one table and miss the other. Each appearance includes all
outs recorded with that pitcher on the mound, even on baserunning plays.
Zero-out appearances count. `startMedianOutsX2` stores twice the median
outs per start so half-out medians survive. `reliefP75Outs` is the
nearest-rank 75th percentile of outs per relief outing. `SB` and `CS`
count steals and caught stealings with that pitcher on the mound.
`PAWithRunners` counts plate appearances starting with any base occupied.
The catcher, runners and game situation also affect these figures.

`catching.csv.gz` has 6,465 catcher-seasons matched on errors, steals
allowed and caught stealing. It counts throwing errors in any of the
three event error fields. The model needs at least 15 matched steal
attempts. The numerator includes throwing errors on plays other than
steals, such as attempts to retire a batter at first.

`bunting.csv.gz` has 71,848 batting lines with 41,514 recorded bunt
singles. Each row matches Lahman on AB, H, SH and PA. A bunt single
requires both a single and the bunt flag in the event data. An unmarked
bunt is invisible here, even if the full-season totals agree.

## Rebuilding the tables

The developer tool needs a local Retrosheet checkout and Chadwick's
`cwevent`. With Git and GCC on Linux, run these commands from the
project root, using a new directory outside the project for the
source files. The generated CSVs are the only outputs needed by the app.

```bash
work=$(mktemp -d)
git clone https://github.com/chadwickbureau/retrosheet.git "$work/retrosheet"
git -C "$work/retrosheet" checkout 96130713c01dcd970e8aa9acf8d9e204ca199c8c
git clone https://github.com/chadwickbureau/chadwick.git "$work/chadwick"
git -C "$work/chadwick" checkout 88308c6e68b6bae847e2bebbf9974f7c2d3bd96c
(
    cd "$work/chadwick" || exit
    gcc -O2 -DVERSION='"0.12.0"' -DHAVE_STRUCT_TM_TM_GMTOFF -I src \
        src/cwlib/*.c src/cwtools/{output,cwevent,cwtools}.c -o "$work/cwevent"
)
python3 tools/retrosheet.py "$work/retrosheet/seasons" --cwevent "$work/cwevent"
python3 tools/bunt_hits.py "$work/retrosheet/seasons" --cwevent "$work/cwevent"
python3 -m pytest -q tests/test_retrosheet.py tests/test_historical_splits.py tests/test_enriched_cards.py tests/test_bunt_hits.py
```

For a quick check, append `--start 2024 --end 2025 --output "$work/check"`
to the first generator command. For the separate bunting command
use `--output "$work/bunting.csv.gz"` to specify the output file.
For a new season, update Lahman, select the matching Retrosheet release,
raise `--end`, check the new coverage and rerun the full suite.
