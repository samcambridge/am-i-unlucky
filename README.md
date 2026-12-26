# am-i-unlucky

*Spoiler: probably not. But your replays can tell you a lot more than that.*

Python tools to analyse **your own** [Endstep](https://endstep.cc) replays:
turn your games into readable logs, a game-by-game table and a handful of
statistics (mulligans, lands in hand, game length, mana luck, card usage).

They came out of a two-month project where I reviewed ~350 of my Pauper matches
with an AI assistant before a big tournament. This repo has the replay
parser and the analyses that turned out to be worth keeping. **No data is
included** – you bring your own replays, and nothing leaves your computer.

- Python 3.9+, standard library only (`matplotlib` only for charts)
- Works for any player and any deck – your name is read from each replay
- Works for any format Endstep records (built and tested on Pauper)

---

## Contents

1. [Quick start](#quick-start)
2. [Getting your replays](#getting-your-replays)
3. [The scripts](#the-scripts)
   - [to_markdown.py – readable game logs](#to_markdownpy--readable-game-logs)
   - [games.py – one record per game](#gamespy--one-record-per-game)
   - [stats.py – win rate by mulligans, lands, game length](#statspy--win-rate-by-mulligans-lands-game-length)
   - [luck.py – were you really unlucky?](#luckpy--were-you-really-unlucky)
   - [card_usage.py – drawn, cast, stuck in hand](#card_usagepy--drawn-cast-stuck-in-hand)
4. [Reviewing games with an AI assistant](#reviewing-games-with-an-ai-assistant)
5. [Writing your own analysis](#writing-your-own-analysis)
6. [The replay format](#the-replay-format)
7. [Reading the numbers (please read)](#reading-the-numbers-please-read)
8. [Limitations](#limitations)
9. [Privacy](#privacy)
10. [FAQ](#faq)
11. [Contributing](#contributing)
12. [License](#license)

---

## Reliability baseline

This fork adds regression tests using synthetic replay records (no private games).
Run them locally:

```sh
python -m unittest discover -s tests -v
```

Game records distinguish wins, losses, draws, unknown results and unfinished games.
Only confirmed wins and losses contribute to win rates. A missing play/draw
indicator is excluded from the play/draw split.

Deck provenance is recorded separately as `deck_source`:
- `sideboard_submit`: indexes resolved against the immediately preceding pool.
- `inferred_first_60_of_75`: the original game-one assumption, explicitly labelled.
- `unknown`: not enough evidence; the deck field is omitted.

Never assume a later game's deck is the same as the previous one when the
sideboard action is absent. A nonstandard-size sideboard pool is not silently
truncated for the game-one inference.

Win-rate tables now display Wilson 95% confidence intervals. Small samples,
including 0–1 and 1–0 records, correctly show considerable uncertainty.

Real-world validation against anonymized replay files is still needed; the
synthetic fixtures do not establish full compatibility with Endstep versions.

## Quick start

```bash
git clone --branch reliability-baseline https://github.com/samcambridge/am-i-unlucky.git
cd am-i-unlucky

# put your downloaded replays in a folder, e.g. replays/
python scripts/games.py replays/ -o games.json      # build the game table
python scripts/stats.py games.json                  # print the statistics
python scripts/luck.py replays/                     # check your mana luck
python scripts/card_usage.py replays/               # per-card usage table
python scripts/to_markdown.py replays/*.esreplay -d logs/   # readable logs
```

On Windows use `py` instead of `python` and `replays\` instead of `replays/`.

For charts:

```bash
pip install matplotlib
python scripts/stats.py games.json --charts charts/
```

---

## Getting your replays

1. On Endstep, open your match history.
2. Use the download button on a replay. Repeat for the matches you want.
3. Put all the files in one folder (for example `replays/` inside this repo –
   it is already in `.gitignore`, so you can't commit it by accident).

Accepted files: `.esreplay`, `.jsonl.gz` and plain `.jsonl` – it's the same
format, compressed or not. The scripts detect compression by the file content,
not by the extension.

Tips:

- **Download regularly.** Endstep only keeps your recent games, so older
  replays disappear from the history.
- **More is better.** A few games are enough for logs; for statistics you
  want at least 100–200 games (see [Reading the numbers](#reading-the-numbers-please-read)).
- Replays from different decks can sit in one folder. Use `--deck-has` in
  `stats.py` to look at one deck at a time.
- You can open a downloaded replay again on Endstep ("Open a replay file")
  to watch the game while reading the log.

---

## The scripts

All scripts take `--help`.

### Compare deck variants while testing

Save each exact registered deck and sideboard once under a stable label (A, B,
C, etc.), including changes to card quantities or sideboard-only changes. Keep
these lists locally, for example in the ignored `variants/` folder. A normal
match uses one build label, not a new label for every sideboard submission.

For the simplest workflow, copy the exported replay into `replays/` as
`B_012.esreplay` (build B, match 012). Then:

```bash
python scripts/games.py replays/ --build-prefix --numbered -o games.json
python scripts/stats.py games.json --by-build
```

Alternatively, keep original file names and create a local `manifest.csv`:

```csv
replay,build,matchup
A_001.esreplay,A,Spy
B_002.esreplay,B,Mono-Blue Terror
```

```bash
python scripts/games.py replays/ --manifest manifest.csv --numbered -o games.json
python scripts/stats.py games.json --by-build
```

Build labels and optional archetypes are supplied by you; they are not inferred
or verified against the actual deck recorded in a replay. Unlabelled replays
remain separate. The report separates recorded and decided games, and breaks
down labels by matchup, game number and play/draw. Keep opposing builds and
play/draw distributions comparable; a handful of games can identify recurring
problems but cannot establish a small win-rate advantage. Games within a match
are related, so game-level confidence intervals are descriptive only. Do not
commit real replays, manifest files, or deck lists.

### to_markdown.py – readable game logs

```bash
python scripts/to_markdown.py REPLAY [REPLAY ...] [-d OUT_DIR] [--numbered]
```

Turns each replay into a Markdown text log of the whole match. Players are
shown as **ME** and **OPP** (both names are replaced everywhere, including
in log lines where Endstep capitalises the nick).

What the log contains:

- mulligans and the exact hand you kept (`[MULLIGAN]`, `[KEEP_HAND]`)
- your recorded deck after a valid sideboard submission (`[MY DECK FOR GAME n]`), or an explicit unknown label if missing or invalid
- at the start of every main phase 1: life totals, your hand, hand/library/graveyard
  sizes, and both boards (creatures with power/toughness, tapped, summoning sick,
  counters; lands and how many are untapped; other permanents)
- attackers and blockers in every combat
- spells cast, abilities activated, triggers, damage, life changes
- cards leaving the battlefield, going to graveyard/exile, returning to hand
- at the end: a list of all cards the opponent cast in the match

Example (shortened):

```text
## GAME 1: Game started. ME goes first.
  [KEEP_HAND] hand: Ramosian Rally, Plains, Novice Inspector, Search Party Captain, Ramosian Rally, Salt Road Packbeast, Plains
  · HAND_KEPT: ME kept 7.
  · HAND_KEPT: OPP kept 7.

### Turn 3 (ME)
  STATE life ME 20 / OPP 20 | ME hand(6): Ramosian Rally, Plains, Search Party Captain, ... | OPP hand 7 lib 52 gy 0 | ME lib 52 gy 0
  ME creatures[Novice Inspector 1/2] lands 1 (1 untapped: Plains) other[Clue Token]
  OPP creatures[] lands 1 (0 untapped: Goldmire Bridge)
  · LAND_PLAYED: ME played Plains
  · ATTACKERS_DECLARED: ME declared 1 attacker
  ATTACKING: Novice Inspector 1/2
  · BLOCKERS_DECLARED: OPP declared 0 blockers
  · PLAYER_LIFE_CHANGED: OPP's life: 20 -> 19
  · ABILITY_ACTIVATED: ME activated Clue Token

### Turn 4 (OPP)
  · LAND_PLAYED: OPP played Vault of Whispers
  · SPELL_CAST: OPP cast Navigator's Compass
```

Notes:

- Turn numbers are global (turn 1 = first player's first turn, turn 2 = the
  other player's first turn, ...).
- The `STATE` line is taken at the start of main phase 1, i.e. after the draw
  and before the land drop of that turn.
- Some noisy events (mana payments, priority passes, shuffles) are left out
  on purpose, so the log stays readable.
- `--numbered` names the logs `game_001.md`, `game_002.md`, ... instead of
  after the input file. Use it if you want to share logs – see [Privacy](#privacy).

### games.py – one record per game

```bash
python scripts/games.py REPLAY_DIR [-o games.json] [--numbered]
```

Reads every replay in the folder and writes one JSON record per game. This
table is the input for `stats.py`, and the easiest starting point for your own
analysis (load it in Python, pandas, a notebook, or a spreadsheet after
converting).

One record looks like this (comments added):

```jsonc
{
  "match": "2026-11-06-20-00_casual_xxx_win.esreplay",
  "n": 1,                 // game number in the match (1, 2, 3)
  "on_play": true,        // you went first
  "mulls": 0,             // number of mulligans you took
  "kept": 7,              // cards you kept
  "kept_lands": 2,        // lands in the hand you kept
  "kept_hand": ["Plains", "Novice Inspector", "..."],
  "win": true,            // null if the game has no result (e.g. unfinished file)
  "end_turn": 12,         // global turn number when the game ended
  "end_reason": "concede",
  "deck": ["Plains", "Plains", "..."],   // your exact 60 for this game (after sideboarding)
  "turns": [ ... ]        // one entry per YOUR turn, see below
}
```

Each entry of `turns`:

| field | meaning |
|---|---|
| `turn` | global turn number |
| `land_played` | did you play a land this turn |
| `main1.lands_bf` | your lands on the battlefield at the start of main phase 1 (before the land drop) |
| `main1.untapped_lands` | of those, untapped |
| `main1.creatures_bf` | your creatures on the battlefield |
| `main1.hand_lands` | lands in your hand |
| `main1.hand_spells` | non-land cards in your hand as `[name, mana value]` |
| `main1.lib` | cards left in your library |
| `main1.lands_seen` | lands you have seen so far (hand + battlefield + graveyard + exile, no tokens) |
| `end_untapped`, `end_lands_bf`, `end_hand_lands`, `end_hand_spells` | the same, at the end of your turn – e.g. to find turns where you left mana unused |

Examples of questions you can answer from this table in a few lines of Python:
how often you miss a land drop by turn 4, how much mana you leave unused,
win rate on the play vs on the draw for a given deck, which opening hands you
keep and how they do.

### stats.py – win rate by mulligans, lands, game length

```bash
python scripts/stats.py games.json [--deck-has "Card A" "Card B"] [--charts OUT_DIR]
```

Prints four tables, each with wins-losses, win rate and a 95% interval:

- **Cards kept** – how often you keep 7 / 6 / 5 and how you do with each
- **Lands in a kept 7** – games without a mulligan, by the number of lands in the hand
- **Game length** – by the number of your turns (≤5, 6–8, 9–12, 13+)
- **Play / draw**

Example output (illustrative numbers; older display format):

```text
695 finished games

Cards kept (after mulligans)
       7:  539 games   402-137   74.6% (+- 3.7)
       6:  127 games    73-54    57.5% (+- 8.6)
       5:   26 games    10-16    38.5% (+-18.7)

Lands in a kept 7 (no mulligan)
       1:  177 games   141-36    79.7% (+- 5.9)
       2:  212 games   169-43    79.7% (+- 5.4)
       3:  125 games    83-42    66.4% (+- 8.3)
       4:   23 games     9-14    39.1% (+-19.9)

Game length (your turns)
     <=5:  354 games   298-56    84.2% (+- 3.8)
     6-8:  221 games   133-88    60.2% (+- 6.5)
    9-12:   94 games    50-44    53.2% (+-10.1)
     13+:   26 games     5-21    19.2% (+-15.1)

(+-x) = 95% interval. Differences smaller than that are probably noise.
```

Options:

- `--deck-has "Card A" "Card B"` – only games where your deck contains all
  the listed cards. Use one or two signature cards to pick a deck out of a
  mixed folder.
- `--charts OUT_DIR` – also saves `lands_in_hand.png` and `game_length.png`
  (needs `matplotlib`).

### luck.py – were you really unlucky?

```bash
python scripts/luck.py REPLAY_DIR
```

The opening-hand check compares the number of lands in each first seven-card
hand against its hypergeometric expectation. Decks with unclassified card types
are skipped, not assumed to contain spells.

Post-keep draw luck is deliberately not estimated in this fork yet. Counting
cards removed from the library as draws inflates the estimate when a player
fetches, tutors or mills. Validated draw-event extraction is required before
reintroducing the statistic.

```bash
python scripts/luck.py REPLAY_DIR --library-delta
```

The optional report shows descriptive net library depletion and visible-land
change through the fifth own turn, but **does not** label these as actual draws
or compare them to a random-draw distribution.

Notes: the opening hand includes hands you then mulliganed when recorded.
A land is classified by its observed card type; an unclassified name is
excluded from opening-hand probability estimates.


### card_usage.py – drawn, cast, stuck in hand

```bash
python scripts/card_usage.py REPLAY_DIR [--name-filter REGEX]
```

A Markdown table, one row per card:

| column | meaning |
|---|---|
| games drawn | games in which the card was in your hand at some point |
| drawn | copies seen in your hand |
| cast | copies cast or played (lands count as played) |
| % cast | cast / drawn |
| in hand at end | copies still in your hand when the game ended |
| lost games: drawn / in hand at end | the same, for lost games only |

Cards that are often stuck in your hand in lost games are worth a look
(too expensive? situational? dead in some matchups?). It's a hint, not proof –
in a game you lose quickly, everything is "stuck in hand".

`--name-filter` keeps only replay files whose name matches the regex, e.g.
`--name-filter "2026-12"` for one month (if your files are named by date).

---

## Reviewing games with an AI assistant

This is how I used the logs, and it's the part I'd recommend most:

1. Convert the match: `python scripts/to_markdown.py replays/that_match.esreplay -d logs/`
2. Paste the log into a chat with an AI assistant (Claude, ChatGPT, ...), or
   point an AI coding assistant at the `logs/` folder.
3. Ask **one narrow question** at a time, for example:
   - "In game 2, turn 9 – was there a better attack?"
   - "Did I lose game 3 to mana, to the matchup, or to a decision?"
   - "Which of my sideboard cards did I actually draw and cast?"
4. Check the answer against the log and the card text. AI assistants get
   card interactions wrong more often than you'd think – always verify
   with the Oracle text and, if needed, the Comprehensive Rules.

For questions over many games, give the assistant `games.json` (or let it
write a small script against it) instead of dozens of logs.

---

## Writing your own analysis

`endstep/replay.py` gives you the game state at every step:

```python
import sys; sys.path.insert(0, '.')          # run from the repo root
from endstep.replay import Replay, is_land

r = Replay('replays/some_match.esreplay')
print(r.me, 'vs', r.opponent)                # player names from the header

for rec, state in r.walk():                  # every record + the state after it
    if rec.get('k') != 'event':
        continue
    e = rec['event']
    if e['type'] == 'SPELL_CAST':
        me = r.player(state)                 # your player object
        opp = r.player(state, mine=False)    # opponent's player object
        print(e['message'], '| my life', me['life'], '| opp lands',
              sum(map(is_land, filter(None, opp['battlefield']))))
```

Useful fields on a player object: `name`, `life`, `hand` (your cards; the
opponent's hand is hidden, use `handSize`), `battlefield`, `graveyard`,
`exile`, `librarySize`, `manaPool`.
Useful fields on a card: `id`, `name`, `types`, `cmc`, `power`, `toughness`,
`tapped`, `hasSummoningSickness`, `counters`, `attachedCards`, `isAttacking`,
`isBlocking`, `isToken`.
Lists can contain `null` for hidden cards – filter them out (`filter(None, ...)`).

Events you'll use most: `GAME_STARTED`, `TURN_BEGAN` (has `playerName`,
`turnNumber`), `TURN_PHASE` (has `phase`, e.g. `MAIN1`,
`COMBAT_DECLARE_BLOCKERS`), `LAND_PLAYED`, `SPELL_CAST`, `ABILITY_ACTIVATED`,
`ATTACKERS_DECLARED`, `BLOCKERS_DECLARED`, `CARD_ZONE_CHANGE`,
`PLAYER_LIFE_CHANGED`, `MULLIGAN`, `HAND_KEPT`, `GAME_OUTCOME`
(message `Winner: <name>`, plus `endReason`).

The quickest way to learn the event types is to print them from one replay:

```python
from collections import Counter
print(Counter(rec['event']['type'] for rec, _ in r.walk() if rec.get('k') == 'event'))
```

---

## The replay format

What I worked out from the files (Endstep may change it – the header has a
`formatVersion`):

- **File:** gzip-compressed JSON Lines, one JSON object per line.
- **Line 1 – header:** `format` (`endstep-replay`), `formatVersion`, `seat`
  (your seat), `players` (`name`, `seat`, `isBot`), `formatId` (e.g. `Pauper`),
  `result`, `games`, `complete`, `recordedAt`.
- **Then records**, each with a `k` field:
  - `key` – a full snapshot of the game state (`state`)
  - `diff` – a patch to the previous state (`patch`)
  - `event` – an entry of the game log (`event`: `type`, `message`, and extra
    fields depending on the type)
  - `action` – a decision you made (`action`: `type` such as `MULLIGAN`,
    `KEEP_HAND`, `SIDEBOARD_SUBMIT`)
  - `chapter` – chapter markers (not used by these scripts)
- **Patch format:**
  - `{"s": value}` – set the value
  - `{"o": {key: patch, ...}}` – patch the listed keys of an object
  - `{"d": [keys]}` – delete those keys from an object (not the whole object!)
  - `{"a": [items]}` – rebuild an array; each item is `{"v": obj}` (a new
    object), `{"id": x}` (keep the existing element with that id) or
    `{"id": x, "p": patch}` (keep it and patch it)
- **Cards move between zones**, so an element referenced by id may come from
  another zone. The reader keeps a registry of every card seen, by id.
- **Sideboarding:** the state has a `pendingAction` with `contextType:
  "sideboard"` and `cardOptions` (your whole 75). The `SIDEBOARD_SUBMIT`
  action lists indexes into *that* list. The pool is re-ordered at every
  sideboarding, so always resolve indexes against the pool shown right
  before the submit (a bug I had for a while: game 3 decks were wrong).

---

## Reading the numbers (please read)

Magic has a lot of variance, and a few hundred games is a small sample.

- **Look at the interval.** 60% vs 70% over 50 games each is not a real
  difference. The ±x printed by `stats.py` is a 95% interval; if two
  intervals overlap a lot, assume noise.
- **Correlation is not causation.** "Hands with 3 lands win less" can mean
  3-landers are bad, *or* that you keep weak 3-landers and mulligan weak
  1-landers. Your own keep/mulligan rules shape these numbers.
- **Selection effects.** Long games are lost more often – but often because
  the matchup was already bad, not because the game was long.
- **Opponents matter.** Casual games, ranked games and tournaments have
  different opponents. Don't mix them if you want to compare decks.
- **Most ideas will end "in the noise".** That's normal and still useful:
  it stops you from changing your deck because of three bad games.

Use the numbers as questions ("why do I lose my long games?"), then look at
the actual games.

---

## Limitations

- **Your side only.** A replay is recorded from your seat: your hand and your
  sideboarding are there, the opponent's hand, library and sideboarding are
  not. You only see the opponent's cards once they are revealed or played.
- **Decks are read from the sideboard screen.** If a match has no sideboard
  screen (probably Bo1 games), `deck` is missing for that game and those games
  are skipped by `--deck-has` and `luck.py`.
- **Snapshots are per main phase 1.** Things that happen in the middle of a
  turn are in the event log, not in the `turns` snapshots.
- **Not every event type is handled.** The scripts use the common ones;
  unusual cards may produce events that the logs show raw or leave out.
- **Format may change.** If Endstep changes the replay format, the reader
  may need an update. Broken files are skipped with a message instead of
  stopping the whole run.
- Built and tested on ~800 Pauper games of one player. Bug reports with a
  (privacy-checked) example are welcome.

---

## Privacy

- The scripts only read the files you pass them. No network access, no
  account, no upload.
- Your replays contain **your opponents' nicknames**. Before sharing any
  output:
  - `to_markdown.py` already replaces both names with ME/OPP inside the log;
  - file names come from your replay files and may contain nicks – use
    `--numbered` on `to_markdown.py` and `games.py` to get neutral names;
  - `games.json` contains your decklists – fine to share if you want to.
- Don't commit your replays. `replays/`, `*.esreplay`, `*.jsonl.gz`,
  `games.json`, `logs/` and `charts/` are in `.gitignore`.
- Please don't share other people's replays without their consent.

---

## FAQ

**Do I need to know Python?**
No, only how to run a command in a terminal. Install Python 3.9 or newer and
run the commands from [Quick start](#quick-start).

**Does it work for formats other than Pauper?**
It should – nothing is Pauper-specific. It was only tested on Pauper.

**Does it download replays for me?**
No. Use the download button on Endstep. The tools only read local files.

**Can I see what my opponent sideboarded?**
No, it's not in your replay. You can see which new cards they cast in games 2
and 3 (the list at the end of each log helps).

**Is there a simulator / AI that plays the games?**
No. I built one during the project and dropped it – a hand-written simulator
is a lot of work and too inaccurate to trust. Reviewing real games gave much
better results.

**Is this an official Endstep tool?**
No, it's a fan project, not affiliated with Endstep.

---

## Contributing

Issues and pull requests are welcome – especially:

- events or card types that the logs show wrongly
- new analyses that worked for you (please include how you checked they're
  not just noise)
- support for new replay format versions

Please never attach replays with other players' names in an issue; run them
through `to_markdown.py --numbered` first, or cut the relevant part.

---

## License

MIT – see [LICENSE](LICENSE). Not affiliated with Endstep.
