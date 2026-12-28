"""The command line. Results are JSON on stdout; progress goes to stderr."""

import argparse
import json
import sys
import time
from contextlib import closing

from sebastian.config import Config, ConfigError, get_token, load_config
from sebastian.db import connect
from sebastian.detect import detect_mistakes
from sebastian.engine import EngineError
from sebastian.evaluate import evaluate_games
from sebastian.ingest import fetch_games
from sebastian.lichess import LichessError, export_games


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sebastian", description="Explains recurring mistakes in Lichess games.")
    commands = parser.add_subparsers(dest="command", required=True)
    sync_parser = commands.add_parser("sync", help="fetch new games and evaluate them")
    sync_parser.add_argument(
        "--analyze", type=_count, metavar="N", help="evaluate at most N games, newest first (default: all)"
    )
    args = parser.parse_args(argv)

    try:
        code, result = 0, sync(load_config(), args.analyze)
    except (ConfigError, EngineError, LichessError) as error:
        code, result = 1, {"error": str(error)}
    except KeyboardInterrupt:
        code, result = 130, {"error": "Interrupted. Finished work is saved; run sync again to continue."}
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return code


def _count(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def sync(config: Config, max_games: int | None) -> dict:
    with closing(connect(config.database, config.window_months)) as conn:
        started = time.monotonic()
        _status(f"Fetching games for {config.player}")
        fetched = fetch_games(
            conn,
            config.player,
            lambda since: export_games(config.player, get_token(), since),
            now=int(time.time() * 1000),
            window_months=config.window_months,
        )
        fetch_seconds = time.monotonic() - started
        _status(f"{fetched['new']} new games")

        started = time.monotonic()
        evaluated = evaluate_games(conn, config.player.lower(), config.engine, max_games, _Progress())
        detect_mistakes(conn, config.player.lower(), evaluated["engine"], config.engine, config.material_moves)
        evaluate_seconds = time.monotonic() - started

    return {
        "player": config.player,
        "games": {**fetched, "analyzed": evaluated["analyzed"], "waiting": evaluated["waiting"]},
        "positions_evaluated": evaluated["positions_evaluated"],
        "engine": {
            "name": evaluated["engine"],
            "nodes": config.engine.nodes,
            "lines": config.engine.lines,
            "workers": config.engine.workers,
        },
        "seconds": {"fetch": round(fetch_seconds, 1), "evaluate": round(evaluate_seconds, 1)},
    }


class _Progress:
    """Reports at most every five seconds, with an estimate of the time left."""

    def __init__(self) -> None:
        self.started = self.reported = time.monotonic()

    def __call__(self, positions_done: int, positions: int, games_done: int, games: int) -> None:
        now = time.monotonic()
        if now - self.reported < 5 and positions_done < positions:
            return
        self.reported = now
        left = (now - self.started) / positions_done * (positions - positions_done)
        _status(f"{games_done}/{games} games, {positions_done}/{positions} positions, {left / 60:.1f} min left")


def _status(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
