"""Evaluates stored games with a pool of Stockfish processes."""

import sqlite3
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from queue import SimpleQueue

from sebastian.config import EngineConfig
from sebastian.engine import Engine, Line
from sebastian.positions import board_from_key

PENDING = """
SELECT p.game_id, p.position_key
FROM positions p
JOIN games g ON g.player_id = p.player_id AND g.id = p.game_id
LEFT JOIN evaluations e
    ON e.position_key = p.position_key AND e.engine = ? AND e.nodes = ? AND e.lines = ?
WHERE p.player_id = ? AND p.outcome IS NULL AND e.id IS NULL
ORDER BY g.created_at DESC, p.game_id, p.ply
"""


def evaluate_games(
    conn: sqlite3.Connection,
    player_id: str,
    settings: EngineConfig,
    max_games: int | None = None,
    progress: Callable[..., None] = lambda **_: None,
) -> dict:
    """Evaluate every position that has no result for these engine settings, newest games first.

    Each result is saved as it arrives, so an interrupted run continues where it stopped.
    """
    engines = [Engine(settings.path)]
    try:
        name = engines[0].name
        missing: dict[str, set[str]] = defaultdict(set)  # game -> positions still to evaluate
        rows = conn.execute(PENDING, (name, settings.nodes, settings.lines, player_id)).fetchall()
        for game_id, key in rows:
            missing[game_id].add(key)
        chosen = set(list(missing)[:max_games])
        keys = list(dict.fromkeys(key for game_id, key in rows if game_id in chosen))
        games_with: dict[str, list[str]] = defaultdict(list)
        for game_id, positions in missing.items():
            for key in positions:
                games_with[key].append(game_id)

        engines += [Engine(settings.path) for _ in range(min(settings.workers, len(keys)) - 1)]
        idle: SimpleQueue[Engine] = SimpleQueue()
        for engine in engines:
            idle.put(engine)

        def evaluate(key: str) -> list[Line]:
            engine = idle.get()
            try:
                return engine.evaluate(board_from_key(key), settings.nodes, settings.lines)
            finally:
                idle.put(engine)

        analyzed = 0
        pool = ThreadPoolExecutor(len(engines))
        try:
            searches = {pool.submit(evaluate, key): key for key in keys}
            for done, search in enumerate(as_completed(searches), start=1):
                key = searches[search]
                _save(conn, key, name, settings, search.result())
                for game_id in games_with[key]:
                    missing[game_id].discard(key)
                    analyzed += not missing[game_id]
                progress(positions_done=done, positions=len(keys), games_done=analyzed, games=len(chosen))
        finally:
            pool.shutdown(cancel_futures=True)
    finally:
        for engine in engines:
            engine.close()

    return {
        "engine": name,
        "analyzed": analyzed,
        "waiting": len(missing) - analyzed,
        "positions_evaluated": len(keys),
    }


def _save(conn: sqlite3.Connection, key: str, engine: str, settings: EngineConfig, lines: list[Line]) -> None:
    with conn:
        # Another sync running at the same time may have saved this position first.
        saved = conn.execute(
            """INSERT OR IGNORE INTO evaluations (position_key, engine, nodes, lines)
               VALUES (?, ?, ?, ?) RETURNING id""",
            (key, engine, settings.nodes, settings.lines),
        ).fetchone()
        if saved:
            conn.executemany(
                "INSERT INTO evaluation_lines VALUES (?, ?, ?, ?, ?, ?)",
                (
                    (saved["id"], rank, line.depth, line.cp, line.mate, " ".join(line.pv))
                    for rank, line in enumerate(lines, start=1)
                ),
            )
