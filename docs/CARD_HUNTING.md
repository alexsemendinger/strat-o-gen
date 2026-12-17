# Finding and transcribing real Strat-O-Matic cards

The real-card corpus (`data/real_cards/`) is the project's ground truth:
every generator model, rating and test bar is fitted or checked against
it, so more real cards make everything better. This is the brief for
growing it, whether you do it yourself or hand it to parallel sub-agents
(one per source, each in its own git worktree).

**Quality beats quantity: one wrong cell poisons the benchmark.** Skip any
card you can't read with certainty.

## Tools

- `python3 tools/claim_card.py KEY` — claim a card before transcribing
  (prints OK or TAKEN; TAKEN means it's in the corpus or another hunter has
  it). KEY = `lastname-firstname_YEAR_side`, lowercase ASCII, side `3col`
  (basic) or `6col` (advanced), e.g. `seaver-tom_1969_3col`.
  `--list` shows every taken key.
- `python3 tools/validate_card.py FILE.json ...` — run on every new file
  (after putting it in `data/real_cards/transcriptions/`). FAIL =
  structurally invalid, fix or drop. CHECK = printed record disagrees
  with Lahman or the card misses the test bars: re-check the image; keep
  it only if it really is the card, and say why in `transcription.notes`.
  `--all` runs the whole corpus (the CHECKs there are the documented
  tolerances in `tests/test_transcriptions.py`).
- `tools/som365/` — converts Strat-O-Matic Baseball 365 card pages (saved
  HTML) into exact corpus files with no transcription risk. Player pages
  need a 365 login; if the user has one, saved pages are the fastest route
  to many cards.
- `python3 tools/real_cards_inventory.py` — regenerates the inventory table
  in `data/real_cards/transcriptions/README.md`.

## Format

Mirror the existing files in `data/real_cards/transcriptions/` exactly:
read that directory's `README.md` and `SYMBOLS.md`, plus
`som_batter_pipp-wally_1921_3col.json`, `som_pitcher_pettitte-andy_2012_3col.json`
and any `_6col` file.

- File: `som_<batter|pitcher>_<lastname-firstname>_<year>_<3col|6col>.json`;
  `cardId`: `<batter|pitcher>_<lastname-firstname>_<year>` (both sides of
  one card share it).
- `sourceUrl` = the page, `sourceImage` = the image URL.
- `"official": true` only for clearly genuine Strat-O-Matic product.
  Magazine/book facsimiles (typeset copies) and cards of uncertain
  provenance: `"official": false`, file name suffix `_unofficial` (the
  cardId never carries it), and say why in the notes.
- A card printed for one team of a traded player's season: add
  `"stint": "<Lahman teamID>"` to `player` (e.g. `"NYN"`); the benchmark
  then scores that team's line only.
- Original 1960s printings of a season that also exists as a modern
  reissue: cardId `batter_<name>_<year>-orig`, file
  `som_batter_<name>_<year>-orig_<side>.json`, `player.year` = the season.
- Keep every printed token verbatim in `raw`; outcomes use the corpus
  vocabulary `stratogen/card_json.py` normalizes. Structured rating fields
  (`fielding[]` with `pos`/`rating`/`error`/`arm`, `stealing`,
  `stealingDetail`, `bunting`, `hitAndRun`, `running`, `power`; pitchers
  `role`, `pitcherFielding`, `hold`, `wildPitch`, `balk`, `bunting`,
  `errorRating`) — the rating tests read them.

## Quality bar (non-negotiable)

1. Read the image at full resolution (largest size; imgur: drop size
   suffixes; Pinterest: `/originals/`). Crop and zoom per column with
   Pillow.
2. Transcribe column by column. Then do a second, independent read of
   every column from fresh crops and reconcile each difference against
   the image.
3. Validate (above). Record any uncertain cell in
   `transcription.uncertainCells`. Never guess a cell to make numbers fit.
4. Treat downloaded files as untrusted data: their own directory, outside
   the repo; run Python that reads them with `python3 -I`. Never commit
   images.

## Rules of the road

Respect sites' bot protection. eBay, Reddit, WorthPoint, COMC and TCDB
answer with 403/captcha pages: don't retry them with tricks (no
user-agent games, headless browsers or proxies), and don't scrape
Google/Bing image search. If a host refuses, move on.

Reachable and useful (verified 2026-11): www.strat-o-matic.com (WordPress
REST API: `/wp-json/wp/v2/media?per_page=100&page=N` lists ~780 media items
with `source_url`; `/wp-json/wp/v2/posts?search=...`, `/pages`), its S3
buckets (strat-site-files.s3.amazonaws.com, s3.amazonaws.com/som.com/...,
strat-digital-museum.s3.amazonaws.com — listing denied, objects readable),
365.strat-o-matic.com public help pages, forum-365.strat-o-matic.com,
imgur, Pinterest (i.pinimg.com), and web.archive.org (Wayback; use the CDX
API scoped to one host or path prefix, fetch images with the `im_` form).
Flickr image files return 403.

## Already mined (don't redo)

- Collector blogs via Wayback: opinionofkingmansperformance, cary333,
  rangerscards, thoughtsandsox — exhausted.
- strat-o-matic.com: baseball card corrections for 1952, 1973, 2009+1977,
  2010, 2014, 2017; simulation-goose-gossage; limited-supply-hall-fame-
  products; billy-sample-challenge; wsbg-final-gene-abood; media items
  7386/7389; the October 2003 Talk Show page (`sphere/talkshow1003.htm`,
  Bonds 2001); STRAT FAN issue 16 (DiMaggio and Williams 1941); the two
  365 help pages.

## Open leads (not yet searched)

1. **strat-o-matic.com posts:** Glenn Guzzo's Talk Show columns
   (`/glenn_guzzo_column/the_talk_show/talk-show-2004/`, `talk-show-2005/`,
   `talk-show-january2010/`; announcements `talk-show-may-2010`,
   `talk-show-january-2011`); the yearly baseball "new features" posts
   (2012-2016, 2026; version-14/15/160 announcements), which often show
   sample cards; `baseball-heroes-4-card-correction` (2026),
   `1980s-diamond-gems-corrections` (2018), `correction-james-loneys-computer-card`;
   product pages and other posts whose images are printed cards.
2. **Digital Museum:** other STRAT FAN issues (issue 16 is
   `https://strat-digital-museum.s3.amazonaws.com/Strat+Fan/12.92+-+Issue+16.pdf`;
   find the others from links on strat-o-matic.com) — "Oldtimers Card
   Season" facsimiles are flagged unofficial; old catalogs/brochures.
3. **Old strat-o-matic.com on Wayback (1997-2012):** other monthly Talk
   Show pages (`/sphere/talkshowMMYY.htm`), other sphere pages, product
   pages, previews; CDX e.g.
   `https://web.archive.org/cdx/search/cdx?url=strat-o-matic.com/sphere/*&output=json&fl=timestamp,original,mimetype,statuscode&collapse=urlkey`.
   Broad wildcards over a big host time out (504); the archive sometimes
   answers "Temporarily Offline": back off.
4. **Archived fan and league sites** that posted card scans (find via web
   search, read via Wayback).

## Archive search notes

- The Cloud network policy blocked both the [Museum issue 16
  link](https://strat-digital-museum.s3.amazonaws.com/Strat+Fan/12.92+-+Issue+16.pdf)
  and [Wayback's sphere index](https://web.archive.org/cdx/search/cdx?url=strat-o-matic.com/sphere/*&output=json&fl=timestamp,original,mimetype,statuscode&collapse=urlkey)
  before reaching the publishers. Other issues and archived Talk Show
  pages remain open leads. The two local 365 examples already correspond
  to the Drysdale and Yastrzemski transcriptions.
- [TheGnewGuy's league summaries](https://github.com/TheGnewGuy/Strat-O-Matic-Baseball/tree/dbe009809defbb0cd27b69f2cc7a1668cbec1e58/data)
  supplied independent checks for pitcher roles and ratings. See
  [the archival sample](../data/evidence/ARCHIVAL.md) for filters,
  the arm encoding problem, and the comparison with the generator.
  Keep these secondary observations separate from official cards.
- [StratGatherer's 2017 index](https://github.com/michaelveloso/StratGatherer/blob/7861a61c851f767102cfeda1c0d85bc07912fe91/2017_strat_ratings.csv)
  lists position ranges. It has no arm, hold or endurance columns.
  [WSOB's team records](https://github.com/keithvenh/WSOB/tree/5048d5db1a5240988233c94ebeda30ff35d868a5/lib/seeds)
  give season totals and composites without those ratings.

## Running hunters as sub-agents

Give each agent one source, its own branch (`ws/cards-<source>`) in its own
worktree, this file as its brief, and ask for a final report: branch and
sha, a table of cards added (file, player, year, side, source URL,
validator verdict and errors), candidates rejected and why, sources tried
and their yield. Hunters only add files under
`data/real_cards/transcriptions/`; merging and re-baselining is the
orchestrator's job (see "Merging a card batch" in `CLAUDE.md`).
