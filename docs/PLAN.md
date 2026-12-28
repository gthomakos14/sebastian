# Lichess analysis tool: project plan

Last updated: 2026-12-26

## Goal and scope

The tool pulls one player's Lichess games and explains, in plain language, what keeps going wrong and why.

- **Patterns:** recurring mistakes and tendencies over the last 6 months, separated by time control.
- **Questions:** direct answers about a specific position in a specific game.
- **Openings and endgames:** the goals of a specific opening or endgame.
- **Audience:** a single user to start. Opening it to others is a possible later step, not a requirement now.

## Phases

The work runs in four phases, with the AI tested in the terminal before any frontend is built.

| Phase | Builds | Done when |
| --- | --- | --- |
| 1. Backend | Game data on disk; CLI with Stockfish evaluations, best lines and a first set of extracted facts | `eval`, `whatif`, `patterns` and `verify` return the expected results for a set of positions with known answers, and syncing keeps the 6-month window current |
| 2. AI in the terminal | A skill file that lets an agent answer questions about specific moves and trends across games | Move explanations pass `verify`, and trend claims match `patterns` output |
| 3. Frontend | A UI similar to the Lichess analysis board | Any stored game can be stepped through with its evaluations and best lines |
| 4. AI in the frontend | Questions asked from the board, plus the goals of openings and endgames | Answers are checked before display, and opening and endgame answers name their source |

### Phase 1 build order

1. **Fetch and store:** `sync` pulls the last 6 months into SQLite, clock times included.
2. **Evaluate:** run Stockfish on about 10 games first to get real timing, then adjust the node count if needed.
3. **Define the rules:** write down exactly what counts as each mistake type, and build test positions with known answers.
4. **Detect mistakes:** add the four mistake types and check them against the test positions.
5. **Finish the CLI:** add `eval`, `whatif`, `patterns` and `verify` on top.

### Phase 4 sources

Stockfish cannot supply the goals of an opening or endgame, so phase 4 needs other sources:

- **Openings:** the Lichess opening explorer gives move popularity and results. Ideas and plans come from the Wikibooks [Chess Opening Theory](https://en.wikibooks.org/wiki/Chess_Opening_Theory/How_to_navigate_this_wikibook), looked up by position; if a position has no page, use the last earlier one that does. Names come from the [Lichess openings dataset](https://github.com/lichess-org/chess-openings).
- **Endgames:** the [Lichess tablebase](https://lichess.org/blog/W3WeMyQAACQAdfAL/7-piece-syzygy-tablebases-are-complete) gives exact results with seven or fewer pieces. Technique comes from Wikipedia articles on specific endgames, such as [rook and pawn versus rook](https://en.wikipedia.org/wiki/Rook_and_pawn_versus_rook_endgame), matched by the pieces left on the board. General principles come from Capablanca's [Chess Fundamentals](https://www.gutenberg.org/ebooks/33870).
- **Personal notes:** a short file for each opening played regularly fills gaps in the general sources.
- **Storage:** sources are saved locally with their links so answers can cite them. Wikibooks and Wikipedia text needs attribution if the tool is shared.

## Locked decisions

Stockfish decides what is true about a position; the AI model only explains it.

| Area | Decision | Reason |
| --- | --- | --- |
| Core language | Python and SQL | `chess` and `berserk` cover chess rules, engine control and Lichess; most of the work is a data pipeline |
| Board UI | TypeScript with Chessground | Asking about a position needs a board to step through |
| Engine | Stockfish as a separate process | It does the heavy compute, so the calling language does not limit speed |
| AI model | Explainer only | It works from engine output and derived facts, and can request more engine lines |
| Model hosting | Hosted, through an agent on an existing subscription | The tool runs locally, but the available hardware cannot run a strong enough local model |
| Agent interface | A CLI that prints JSON, with no default agent | Claude Code, Antigravity or any agent with a shell can run it |
| Verification | Code checks every move the model mentions | Each must be legal and come from the game or an engine line |
| Users | One, running locally | No accounts or hosting to build yet |
| Games | Every fetched game is kept; trends use a rolling 6-month window, siloed by time control | Trends stay current, and fast games do not distort slower ones |
| Game types | Rated and casual games in standard chess and Chess960; any other variant is stored but not analyzed | Only standard chess is played today, but regular Stockfish cannot evaluate most variants |
| Mistake measure | Drop in winning chances: 5, 10 or 15 percentage points for an inaccuracy, mistake or blunder, using the [Lichess formula](https://lichess.org/page/accuracy) | Centipawn loss overstates errors in positions already won or lost |
| First mistake types | Hung pieces, missed wins of material, allowed forced mates, thrown-away winning positions | Simple to compute; time-trouble errors may come later |
| Hung piece or missed win of material | A net swing of at least 2 points (pawn 1, knight or bishop 3, rook 5, queen 9) that happens within 3 moves, adjustable in config, and still holds at the end of the engine's best line. A line that stops during a series of captures counts material from before the series. Slower swings are recorded separately as material lost later, and forced mates get only the mate type | Catches a lost piece or a rook for a bishop; ignores single pawns, even trades and losses too far ahead to call a hung piece |
| Thrown-away win | A winning chance of at least 75% that falls to 50% or lower | 75% is an advantage of about three pawns |
| Trend baseline | Opponents in the same games | Similar ratings, and their moves are evaluated anyway |
| Search depth | 1M nodes per position with the top 3 lines, adjustable in config | A fixed node count with one thread per worker is repeatable |
| Storage | SQLite in WAL mode | The UI can read while the CLI writes |
| Sync trigger | Run by hand | Cron or a startup job can be added later |

## Architecture

Fact extraction is the hardest part: Stockfish says what is wrong with a move, not why.

```mermaid
flowchart TD
    lichess["Lichess API<br/>games and clock times"] --> ingest["Ingest<br/>Python, berserk, new games only"]
    ingest --> stockfish["Stockfish workers<br/>evaluations and best lines"]
    stockfish --> facts["Fact extraction<br/>hanging pieces, missed wins, mates"]
    facts --> store[("Store<br/>SQLite, all games, SQL pattern queries")]
    store --> ai["AI explainer<br/>explains supplied facts only"]
    ai <-->|what-if lines| stockfish
    ai --> check["Move check<br/>legal, from the game or an engine line"]
    check --> ui["Board UI<br/>TypeScript, Chessground"]
    ui -->|question about a position| ai
```

Pattern analysis and direct questions share this path. A question adds a loop in which the model asks Stockfish for lines not already stored. From phase 3, a small local Python server connects the board UI to the database and engine, because a browser cannot reach either directly.

## Keeping the data current

One `sync` command fetches new games, and a database view limits trends to the last 6 months. Nothing is deleted.

1. Fetch games since the last sync, with a small overlap. The first run fetches the last 6 months. Insert by game ID so a rerun never creates duplicates.
2. Evaluate any game not yet analyzed. An interrupted run resumes from there.

- **Window:** pattern queries read from a `recent_games` view that filters by date. The CLI builds the view from a config setting, 6 months by default. Older games stay in the same table, open to direct questions and long-term comparisons.
- **Time control:** stored on every game, and every pattern query groups by it. Clock times are saved too, but not analyzed.
- **Engine evaluations:** cached by position, node count, number of lines and engine version. Openings repeat, and recomputing evaluations is the slow part. Evaluations supplied by Lichess are ignored, so every position is measured the same way.

## Agent interface

All chess logic lives in the CLI, so changing agents never touches the core.

| Command | Returns |
| --- | --- |
| `eval` | Evaluation, best lines and extracted facts for a position |
| `whatif` | The same for a move that was not played |
| `patterns` | Recurring mistakes across games |
| `verify` | Whether each move in an explanation is legal and comes from the game or an engine line |
| `sync` | Counts of games fetched and analyzed |

- **Shared instructions:** one skill file says when to call each command and to state only what the output supports. Each agent's skill folder links to that file.
- **Headless adapters:** a single `explain(facts, question)` function hides each agent's own command, such as `claude -p` or `agy -p`. A config setting picks the adapter.
- **Verification:** headless runs check moves in code before showing an answer. In an interactive session the agent has to call `verify` itself, so the check is not guaranteed.

## Access and credentials

A personal Lichess token is enough for single-user use. Exporting a player's games needs one: as of 2026-12-27, Lichess returns 404 for anonymous requests, although its spec still lists a rate for them. The opening explorer has required one since 2026.

| Export request | Games per second |
| --- | --- |
| Anonymous | 25 |
| Any token | 30 |
| Token, downloading your own games | 60 |

Rates are the maximums in the [Lichess export spec](https://raw.githubusercontent.com/lichess-org/api/master/doc/specs/tags/games/api-games-user-username.yaml); actual speed may be lower.

- **Token:** grant no scopes unless a feature needs one, and load it from an environment variable, never the repo.
- **Second credential:** the agent signs in with its own subscription, so a single user needs no model API key. Opening the tool to others would need one, or each person's own agent.
- **If others join:** use "Log in with Lichess" (OAuth with PKCE) instead of asking people to paste tokens. Lichess [does not require registering an app](https://lichess.org/api) for this.

Two choices now keep that later step small:

1. Put a `player_id` on every game and analysis row. Key raw engine evaluations by position and engine settings so players can share them.
2. Get the token through one function, so its source can change from an environment variable to a login session.

## Open questions

None.
