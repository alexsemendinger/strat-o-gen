# Additional ratings checks

These small samples are for validation only. The generator never reads them.
See [archival sources](ARCHIVAL.md) for the older seasons.

## 2025 batters

The source is a community-maintained [2025 hitter ratings summary](https://github.com/mike14747/strat-ratings-guide/blob/a0f5b799571f5d81e24adf286b33f2249addbfdb/controllers/utils/modifyingFunctions/filesToModify/2025%20hitters.xlsx).
Its [project](https://github.com/mike14747/strat-ratings-guide/tree/a0f5b799571f5d81e24adf286b33f2249addbfdb)
converts season ratings for league analysis. This is secondary evidence.
A guide entry can differ from a physical printing. No underlying card
images or grids were used.

The workbook's SHA-256 was
`b6525271dfc7decb8cb35945e17763c94a4dffc1d536b00de8ee6cc69e055b50`.
Each `source` points to a worksheet and row. For instance, `2025ML!12`
means row 12 on sheet 2025ML. Column AL supplies fielding observations
and column AA supplies the bunting grade, counted once per hitter.
An outfielder's arm and error number count once across all outfield
spots. Blank fields indicate absent or already counted values.

The sheet contains 756 hitters. Excluding the 88 multi-team rows marked
M and requiring a unique match on normalized surname, first initial,
team and at-bats to a single Lahman batting stint gave **586 players**.
The remaining 82 unverified rows are omitted. The 580 matched fielders
account for 1,181 defensive positions. Six hitters have no fielding entry.

`ratings.csv` contains a systematic sample of 106 players (237 position
ratings). Membership is independent of the rating. Interpret the SHA-256
digest of the ASCII Lahman player ID as an unsigned big-endian integer
and take its remainder modulo 5. The sample contains bucket 0.

## Reproducing the checks

The first command scores the local sample. To repeat the full comparisons,
use a local copy of the linked workbook. The tool reads worksheet values
with the Python standard library and reports only aggregate counts.

```sh
python3 tools/check_ratings.py
python3 tools/check_ratings.py "2025 hitters.xlsx"
python3 tools/check_ratings.py "2025 hitters.xlsx" --trial --bucket 0 1
```

The full comparison checks the range model selected on earlier reference
cards. First average errors over a player's positions, then across players.
A multi-position player and a one-position player have equal weight.

| Range model | Exact out of 1,181 | Within one | Mean absolute error per player |
|---|---:|---:|---:|
| Prior box-score model | 365 | 1,014 | 0.841 |
| Add recent Gold Gloves only | 369 | 1,017 | 0.834 |
| Add unfamiliar role adjustment only | 431 | 1,037 | 0.789 |
| Both | 435 | 1,040 | 0.782 |

The final command compares the existing outfield arm estimate with a
three-season trial. The trial combines standardized annual log assist
ratios weighted by the square root of expected assists, divides their
sum by the square root of total expected assists and uses a slope of
−1.5. The 178 arms in buckets 2–4 informed the slope. Mean absolute
error improved from 1.449 to 1.247 there. On the other 116 arms the
trial was worse (1.457 versus 1.371), so the generator retains its
single-season estimate. The arm buckets apply to that comparison only.

## Catchers and bunting

For these three estimates we used a separate split. Players whose
Lahman ID has CRC32 divisible by three were set aside before selecting
parameters. This left 394 hitters for fitting (66 catchers) and 192 for
checking (33 catchers). Reproduce the comparison on the linked guide
with `python3 tools/check_ratings.py "2025 hitters.xlsx" --strategy`.
Without the workbook the same check uses the smaller bundled sample
(40 withheld players including four catchers).

| Rating | Exact before | Exact now | Within one now | Mean absolute error, before to now |
|---|---:|---:|---:|---:|
| Bunting | 165/192 | 174/192 | 188/192 | 0.177 to 0.120 |
| Throwing | 3/33 | 11/33 | 20/33 | 5.818 to 3.364 |
| Passed balls | 8/33 | 27/33 | 33/33 | 1.061 to 0.182 |

- In leagues with fewer than three sacrifices per 600 PA, credit a
  recorded bunt single as much as a sacrifice. Divide their sum by
  expected sacrifices plus three. The A/B/C cutoffs are 2, 1 and 0.6.
  Candidate fits varied the weights for hits and unsuccessful attempts
  and the three cutoffs. Unsuccessful attempts did not help. Keep the
  old league model for frequent-bunting eras and missing event data.
- The catcher T estimate uses 135 times throwing errors per steal
  attempt, rounded and capped at 1 to 20. All throwing errors count.
  Counting only errors on steal attempts missed other bad throws.
  We compared scales from 100 to 160. At fewer than 15 attempts a
  single error can move the grade about half the scale, so the app
  retains the arm estimate and shows a warning. Ramos 2010 still misses.
- For passed balls, subtract four from the full-season rate, then
  divide by 3.5 and round to the nearest point from 0 to 20. The
  calibration considered allowances from zero to eight and divisors
  from two to eight in half-point steps, preserving the two original
  catcher readings. Leaving one of the 66 training catchers out at a
  time still produced 45 exact and 65 within one.

These figures measure agreement with a secondary guide for one season.
The generator uses the baseball data alone to estimate each rating.
