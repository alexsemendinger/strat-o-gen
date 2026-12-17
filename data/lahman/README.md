# Fielding awards

`AwardsPlayers.csv.gz` contains only the 1,244 Gold Glove records from
1957–2025 in the [Lahman Baseball Database](https://sabr.org/lahman-database/)
(SABR, [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)).
The source was the [Lahman package's AwardsPlayers table via Rdatasets](https://github.com/vincentarelbundock/Rdatasets/blob/master/csv/Lahman/AwardsPlayers.csv).
The SHA-256 of the downloaded CSV was
`c3e767e56047c24b3130c2be01274eedcdc55dee3ced287fccddc4184ff4ac1b`.
The only changes were keeping rows with `awardID == "Gold Glove"`,
dropping the R row numbers, and compressing the CSV. This extract
shares the original CC BY-SA 3.0 license.

A full Lahman `AwardsPlayers.csv` works too. With no awards table, range
ratings still use the available fielding statistics and positional history.

For position players, a recent Gold Glove at a position can improve the
range rating there by one grade, up to 2. The five-season window ends in
the season being rated. Utility awards are ignored. Generic outfield awards
use the winner's most-played outfield position that season, as do awards
naming an outfield spot the winner didn't play. For example, the source
lists RF for Andrew Benintendi in 2021, but his fielding line has only LF.
The source values are preserved.

The effect is deliberately small. Among the current samples the award
alone changes ratings for just two players, DJ LeMahieu and Bill Virdon.
Granting every recent winner a 1 would worsen the average absolute error
per player. The leave-one-player-out checks in `tests/test_fielding.py`
give each player equal weight across both sides, all positions and seasons.
