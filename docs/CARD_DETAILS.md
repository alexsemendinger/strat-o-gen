# Estimated advanced-side details

The optional symbols and stealing detail describe how a generated grid
might be annotated. They leave every ordinary result and d20 split intact.
The simulator uses the stealing letter, with no extra effect from the
detail. The HTML view can hide the estimates. The JSON export keeps them
in `ratings.stealingDetail` and the cells' `markers` arrays.

## Stealing

The model in `stratogen/details.py` estimates the star, two lists of 2d6
sums and two numbers in parentheses. It does not assign a rule to each
field. A list of sums can be spelled several ways for the same probability.
For example, a roll of 6 has five chances out of 36, as do 3 and 4 together.

The two inputs are the fraction of successful attempts and the number of
attempts per arrival at first (singles, walks and HBP). This proxy misses
pinch running and ignores whether second base was open. The examples
support a star at ten steals or an attempt rate of 8%. The higher number
tracks success on a 20-point scale, floored at 13, with two added for a
star, up to 20. Less successful runners have more rolls per attempt.
Below 60% success the estimate assigns some rolls to the second list.
Both lists together fit 36 chances. The lower number is usually 6.
Estimates for frequent base stealers are especially uncertain because no
printed detail in the dated sample has more than 18 successful steals.

Unknown or partial SB/CS data suppress the detail. A recorded zero for
steals gives `-/- (---)`. A runner with steals but no recorded arrivals at
first gets no estimate.

Of 25 official advanced sides with a printed detail, 18 match literally
and 20 match the star, both roll probabilities and both numbers. This
last figure is **81.9%** when each of 18 players gets equal weight.
The star agrees on all 25 and the number pair on 22. These are results
on the calibration sample. Linz and Pipp get different sums of the same
weight. Posada, Rizzuto and Yastrzemski miss one chance in the first list.
The lower number misses on Yastrzemski and Virdon's 1964 and 1965 cards.

## Cell marks

The fitter selects eligible cells by result and 2d6 weight, then chooses
the closest feasible combination. The table measures the marks recovered
when given the same underlying results as a transcription. A newly
generated grid can put a result on a different roll or give it a different
weight, so these figures measure placement on known grids only.

| Mark | Estimated placement | Agreement on supplied readings |
|---|---|---|
| `?` | Whole batter flyball B | 239 of 240 marked cells |
| Underlined C | Whole batter groundball C to first or second | 84 of 88 |
| Underlined A | Whole pitcher groundball A | 40 of 40 |
| ◆ | HR and corner flyball B, targeting rounded HR chances up to eight | 68 of 70 grids within one chance |
| ▼ | Five chances for grids with at least three singles chances, favoring two on a single and three on an out | 70 of 70 grids match the weight |
| ● | Ten pitcher chances, preferring strikeouts | 22 of 24 grids within one chance |
| Ω | A weak estimate of four batter chances on remaining singles | 13 of 52 grids match the weight |

For ◆, ▼ and Ω, the comparison covers 52 batter and 18 pitcher grids with
at least one symbol from that family (including △). The ● comparison
excludes a transcription using a different symbol set. A match on total
chances need not put marks on the same rolls. Across all supplied official
grids without an `@`, the exact positions show where the estimates are weak.

| Mark | Observed cells | Predicted cells | Same cell |
|---|---:|---:|---:|
| `?` | 240 | 240 | 239 |
| Underlined C | 88 | 88 | 84 |
| Underlined A | 40 | 40 | 40 |
| ◆ | 95 | 105 | 48 |
| ▼ | 138 | 166 | 97 |
| ● | 59 | 59 | 28 |
| Ω | 89 | 64 | 31 |

The sample cannot establish the trigger for every mark. In particular,
△ often introduces an alternate
reading. Transcribed △ markers can be displayed, but generation omits
them because it cannot establish which alternate split would belong there.

Run `python3 -m pytest -q tests/test_details.py` for the corpus checks
and all 666 pairs of disjoint roll weights with a positive first weight.
