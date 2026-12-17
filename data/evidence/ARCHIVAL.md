# Historical league ratings

[archival.csv](archival.csv) samples 49 pitchers and three catchers from
[TheGnewGuy's public league summaries](https://github.com/TheGnewGuy/Strat-O-Matic-Baseball/tree/dbe009809defbb0cd27b69f2cc7a1668cbec1e58/data).
These are secondary reports of ratings. The original printed cards have
not been checked. Each row links to a specific source revision and line.
Blank fields mean unverified. A zero in a role column means the report
lists no such job. The generator never reads these files.

## Selecting the sample

1. Check the 1965 Baltimore and 1997 Cleveland base pitching tables and
   the twelve 1997 Plano pitching summaries. For Plano, compare the
   player with the same name in the corresponding
   [XP1997 season file](https://github.com/TheGnewGuy/Strat-O-Matic-Baseball/tree/dbe009809defbb0cd27b69f2cc7a1668cbec1e58/data/Save/data).
   Use the season file for MLB totals because the Plano summary reports
   league play. The two reports agree on both endurance numbers and on
   hold after converting the old index to a rating with
   [9 minus the index](https://github.com/TheGnewGuy/Strat-O-Matic-Baseball/blob/dbe009809defbb0cd27b69f2cc7a1668cbec1e58/BaseballDoc.cpp#L776).
2. Require a unique Lahman pitcher for the year, normalized name and
   throwing hand. Match full-season W, L, SV, H, ER, HR, SO, BB and
   innings rounded to the nearest inning. Of 205 records, seven lacked
   a name and hand match and 19 disagreed on totals, including partial
   seasons. Five Cleveland duplicates agreed on all four ratings. Keep
   one per player, preferring base tables.
3. Keep all seven qualifying pitchers from 1965. Sort the 167 pitchers
   from 1997 by Lahman ID, take the first and every fourth after that.
   Include the three Baltimore catchers with matching name, batting
   hand, AB, H, HR, BB and SO. Only the 1965 tables supply usable range
   and error ratings here. The [author reports mixed encodings for
   arms](https://github.com/TheGnewGuy/Strat-O-Matic-Baseball/blob/dbe009809defbb0cd27b69f2cc7a1668cbec1e58/BaseballDoc.cpp#L45-L50),
   so all arm fields are blank. The Cleveland 1965 pitching summary
   assigns every pitcher identical starter and relief ratings and was
   excluded as incomplete.

## What changed

The previous three-appearance rule missed five of 49 relief roles.
In 1997 the summaries give Ken Cloude a relief rating for one outing in
ten, and Pedro Astacio for two in 33. Randy Johnson's one outing in 30
earns none. The official cards give Drysdale 1965 no relief role for
two in 44, and Feldman 2009 both roles for three in 34. A secondary
role now requires at least two starts and at least 5% of appearances
in relief. This separates the observations, though the records do
not establish an exact threshold. Both roles match on all 174 screened
pitchers and all 32 dated official sides. These observations informed
the role rule, so the role check is in sample.

## Rating checks

Run `python3 tools/check_archival.py` on the bundled sample. The hold
and starter models were fitted before examining these records. Relief
agreement includes the new role rule. Missing roles count as zero.

| Rating | Exact | Within one | Mean absolute error |
|---|---:|---:|---:|
| Pitcher hold | 8/49 | 25/49 | 1.78 |
| Starter endurance | 19/26 | 26/26 | 0.27 |
| Relief endurance | 23/39 | 39/39 | 0.41 |
| Pitcher bunting | 29/49 | 43/49 | 0.53 |
| Pitcher range | 3/7 | 4/7 | 1.29 |
| Pitcher errors | 7/7 | 7/7 | 0.00 |

On the same 49 pitchers, revision `f3615cc` had a mean hold error of
2.65, 10/26 exact starters and 19/39 exact relievers. In the larger
screening set the current estimates match 80/95 starter and 84/121
relief numbers, all within one. Hold still misses by several points
for some pitchers, including Jim Corsi and Carlos Pérez.

The catcher throwing estimates miss on all three records. Charlie Lau,
John Orsino and Dick Brown have reported T limits of 15, 11 and 14.
The unreliable arm fields preclude checking a direct T vs arm
relationship. Keep these as diagnostic observations.
