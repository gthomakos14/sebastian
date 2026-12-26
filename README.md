# Sebastian

Pulls one player's Lichess games and explains, in plain language, what keeps going wrong and why.
The design and phases are in [docs/PLAN.md](docs/PLAN.md).

**Status:** phase 1, steps 1 and 2. `sync` fetches games and evaluates them with Stockfish.
Mistake detection and the other commands are not built yet.

## Setup

You need [uv](https://docs.astral.sh/uv/) and [Stockfish](https://stockfishchess.org/download/).

1. Put the Stockfish binary at `engines/stockfish`, or install it on your `PATH` and change `path` in the config.
2. Copy `sebastian.example.toml` to `sebastian.toml` and set `player`.
3. [Create a Lichess token](https://lichess.org/account/oauth/token) with no scopes and export it:

   ```sh
   export LICHESS_TOKEN=lip_...
   ```

## Use

```sh
uv run sebastian sync --analyze 10   # fetch everything, evaluate the 10 newest games
uv run sebastian sync                # fetch new games, evaluate all that are waiting
```

Results are JSON on stdout and progress is on stderr. You can stop a sync with Ctrl-C at any time:
finished evaluations are saved, and the next run continues from there.

To run it from another folder, set `SEBASTIAN_CONFIG` to the full path of `sebastian.toml`.

## Tests

```sh
uv run pytest
```

Engine tests use `engines/stockfish` or the one on your `PATH`, and are skipped if there is none.
Set `STOCKFISH` to use a different binary.
