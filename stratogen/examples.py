"""Season picks for the web app, all drawn from the bundled Lahman tables.

Keep this menu independent of database warm-up. Only the selected card runs
through the regular generator. The notes describe the player's actual season.
"""


def _group(label, *picks):
    return tuple(dict(group=label, player_id=pid, name=name, year=year,
                      kind=kind, note=note)
                 for pid, name, year, kind, note in picks)


EXAMPLES = (
    *_group("Standout seasons",
        ("ohtansh01", "Shohei Ohtani", 2024, "batter", "54 home runs and 59 stolen bases"),
        ("ruthba01", "Babe Ruth", 1927, "batter", "60 home runs for the Yankees"),
        ("gibsobo01", "Bob Gibson", 1968, "pitcher", "13 shutouts and a 1.12 ERA"),
        ("suzukic01", "Ichiro Suzuki", 2004, "batter", "262 hits in 161 games"),
        ("ryanno01", "Nolan Ryan", 1973, "pitcher", "383 strikeouts in 326 innings"),
        ("henderi01", "Rickey Henderson", 1982, "batter", "130 stolen bases in 149 games"),
    ),
    *_group("Two-way stars",
        ("ohtansh01", "Shohei Ohtani", 2022, "batter", "34 home runs and 95 runs batted in"),
        ("ohtansh01", "Shohei Ohtani", 2022, "pitcher", "219 strikeouts in 28 starts"),
        ("roganbu99", "Bullet Rogan", 1924, "batter", "Hit .396 for the Kansas City Monarchs"),
        ("roganbu99", "Bullet Rogan", 1924, "pitcher", "16 wins and 17 complete games"),
        ("ruthba01", "Babe Ruth", 1918, "batter", "11 triples and 11 home runs"),
        ("ruthba01", "Babe Ruth", 1918, "pitcher", "18 complete games in 19 starts"),
    ),
    *_group("Aces & closers",
        ("koufasa01", "Sandy Koufax", 1965, "pitcher", "382 strikeouts and 8 shutouts"),
        ("eckerde01", "Dennis Eckersley", 1990, "pitcher", "48 saves and only 4 walks"),
        ("riverma01", "Mariano Rivera", 1999, "pitcher", "45 saves and a 1.83 ERA"),
        ("martipe02", "Pedro Martinez", 2000, "pitcher", "284 strikeouts against 32 walks"),
        ("sabatcc01", "CC Sabathia", 2008, "pitcher", "253 innings across both leagues"),
        ("chapmar01", "Aroldis Chapman", 2014, "pitcher", "106 strikeouts in 54 innings"),
    ),
    *_group("Power & speed",
        ("robinja02", "Jackie Robinson", 1949, "batter", "66 extra-base hits and 37 steals"),
        ("mayswi01", "Willie Mays", 1956, "batter", "36 home runs and 40 steals"),
        ("aaronha01", "Hank Aaron", 1963, "batter", "44 home runs and 31 steals"),
        ("daviser01", "Eric Davis", 1987, "batter", "37 homers and 50 steals in 129 games"),
        ("cansejo01", "Jose Canseco", 1988, "batter", "42 home runs and 40 steals"),
        ("acunaro01", "Ronald Acuña", 2023, "batter", "41 home runs and 73 steals"),
    ),
    *_group("Early baseball",
        ("spaldal01", "Al Spalding", 1871, "pitcher", "31 starts for the Boston Red Stockings"),
        ("dunlafr01", "Fred Dunlap", 1884, "batter", "Hit .412 in the Union Association"),
        ("youngcy01", "Cy Young", 1904, "pitcher", "40 complete games in 41 starts"),
        ("cobbty01", "Ty Cobb", 1911, "batter", "24 triples and 83 stolen bases"),
        ("gibsojo99", "Josh Gibson", 1943, "batter", "Hit .466 for the Homestead Grays"),
        ("paigesa01", "Satchel Paige", 1944, "pitcher", "A 1.01 ERA in 16 starts for Kansas City"),
    ),
    *_group("Unusual lines",
        ("gaedeed01", "Eddie Gaedel", 1951, "batter", "Walked in his only plate appearance"),
        ("huntro01", "Ron Hunt", 1971, "batter", "Hit by a pitch 50 times"),
        ("kingmda01", "Dave Kingman", 1977, "batter", "26 home runs across four teams"),
        ("gwynnto01", "Tony Gwynn", 1994, "batter", "Hit .394 with only 19 strikeouts"),
        ("bondsba01", "Barry Bonds", 2001, "batter", "73 home runs and 177 walks"),
        ("raleica01", "Cal Raleigh", 2025, "batter", "60 home runs as a switch hitter"),
    ),
)
