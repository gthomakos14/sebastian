# Sebastian

Pulls one player's Lichess games and explains, in plain language, what keeps going wrong and why.
The design and phases are in [docs/PLAN.md](docs/PLAN.md).

**Status:** phase 1, steps 1 to 4. `sync` fetches games, evaluates them with Stockfish and stores the
mistakes both players made. The commands that show them (`eval`, `whatif`, `patterns`, `verify`) are not built yet.

## Setup

You need [uv](https://docs.astral.sh/uv/) and [Stockfish](https://stockfishchess.org/download/).

1. Put the Stockfish binary at `engines/stockfish`, or install it on your `PATH` and change `path` in the config.
2. Copy `sebastian.example.toml` to `sebastian.toml` and set `player`.
3. [Create a Lichess token](https://lichess.org/account/oauth/token) with no scopes and put it in a file named
   `.env` next to `sebastian.toml`. Git ignores this file.

   ```sh
   LICHESS_TOKEN=lip_...
   ```

   If `LICHESS_TOKEN` is also set in your shell, the shell's value is used.

## Use

```sh
uv run sebastian sync --analyze 10   # fetch everything, evaluate the 10 newest games
uv run sebastian sync                # fetch new games, evaluate all that are waiting
```

Results are JSON on stdout and progress is on stderr. You can stop a sync with Ctrl-C at any time:
finished evaluations are saved, and the next run continues from there.

To run it from another folder, set `SEBASTIAN_CONFIG` to the full path of `sebastian.toml`.

## Mistakes

A move is a mistake when it costs at least 5 percentage points of winning chances. `sync` stores each one in the
`mistakes` table, and what kind it was in `mistake_types`:

| Type | Meaning |
| --- | --- |
| `hung_piece` | The move loses at least 2 points of material within 3 moves |
| `missed_material` | The best move would have won at least 2 points within 3 moves |
| `material_later` | Either of these, but slower |
| `allowed_mate` | The other side now has a forced mate, and did not before |
| `thrown_win` | Winning chances fell from at least 75% to 50% or lower |

A move can have several types or none. The rules are in `src/sebastian/mistakes.py`, and `material_moves` in the
config changes the 3-move limit.

## Tests

```sh
uv run pytest
```

Engine tests use `engines/stockfish` or the one on your `PATH`, and are skipped if there is none.
Set `STOCKFISH` to use a different binary.
