# To-do list

Last updated: 2026-12-28. The design and the reasons behind it are in [PLAN.md](PLAN.md); this file only tracks progress.

**Now:** phase 1, step 5. 12 of 800 games are evaluated.

## Next up

- [x] Commit the work since `65801ef`: the `.env` fix, mistake detection, the plan edits and this file
- [ ] Run `uv run sebastian sync` to evaluate the other games (about 90 minutes; Ctrl-C is safe, and the next run continues)
- [ ] Look at the five hung pieces found so far and note any that seem wrong:
  [19...Qxf2](https://lichess.org/QkV6l3I6/black#38),
  [29...cxb6](https://lichess.org/pvH16t4x/black#58),
  [26...Rxe1](https://lichess.org/sy2dBtkx/black#52),
  [13.Qxe5](https://lichess.org/yJVY6Ae0/white#25),
  [15.h3](https://lichess.org/yJVY6Ae0/white#29)
- [ ] Start step 5 below

## Phase 1: backend

- [x] 1. Fetch and store: `sync` downloads the last 6 months into SQLite, with clock times
- [x] 2. Evaluate: 1M nodes and 3 lines take about 9 seconds per game, so the node count stays
- [x] 3. Define the rules for each mistake type, with test positions
- [x] 4. Detect mistakes by both players and store them during `sync`
- [ ] 5. Finish the CLI
  - [ ] `eval`: evaluation, best lines and facts for a position
  - [ ] `whatif`: the same for a move that was not played
  - [ ] `patterns`: recurring mistakes by time control, compared with opponents
  - [ ] `verify`: whether each move in an explanation is legal and comes from the game or an engine line

## Phase 2: AI in the terminal

- [ ] Skill file that says when to call each command and to state only what the output supports
- [ ] `explain(facts, question)` with an adapter for each agent, picked in the config
- [ ] Check that move explanations pass `verify` and that trend claims match `patterns`

## Phase 3: frontend

- [ ] Local Python server that connects the board to the database and engine
- [ ] Board UI in TypeScript with Chessground: step through any stored game with its evaluations and best lines

## Phase 4: AI in the frontend

- [ ] Ask questions from the board, with answers checked before they are shown
- [ ] Opening goals, with sources named
- [ ] Endgame goals, with sources named

## Known gaps

- [ ] **Mistakes with no type:** 112 of the 157 found so far, including 38 of 63 blunders. The tool knows they were bad but not why.
- [ ] **Missed win of material can be too generous:** [13.e4](https://lichess.org/sy2dBtkx/black#25) counts as one, although the other side gives the bishop up for an attack and the game stays even. Decide after more games are evaluated.
- [ ] **Promotions:** letting a pawn promote is labeled a hung piece. It may deserve its own type.
- [ ] **Draws by repetition:** each position is evaluated without the moves before it, so repeating moves in a won game is not seen as a thrown-away win.
