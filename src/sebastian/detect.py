"""Finds the mistakes in evaluated games and stores them."""

import sqlite3
from itertools import pairwise

from sebastian.config import EngineConfig
from sebastian.mistakes import RULES_VERSION, Evaluated, find_mistake

# Games whose positions are all evaluated with these settings, but not yet judged with them.
READY = """
SELECT g.id, g.player_color FROM games g
WHERE g.player_id = :player
  AND EXISTS (SELECT 1 FROM positions p WHERE p.player_id = g.player_id AND p.game_id = g.id)
  AND NOT EXISTS (
      SELECT 1 FROM analyses a
      WHERE a.player_id = g.player_id AND a.game_id = g.id
        AND a.engine = :engine AND a.nodes = :nodes AND a.lines = :lines AND a.rules = :rules)
  AND NOT EXISTS (
      SELECT 1 FROM positions p
      LEFT JOIN evaluations e
          ON e.position_key = p.position_key AND e.engine = :engine AND e.nodes = :nodes AND e.lines = :lines
      WHERE p.player_id = g.player_id AND p.game_id = g.id AND p.outcome IS NULL AND e.id IS NULL)
"""

BEST_LINES = """
SELECT p.ply, p.side_to_move, p.move_uci, p.position_key, p.outcome, l.cp, l.mate, l.pv FROM positions p
LEFT JOIN evaluations e
    ON e.position_key = p.position_key AND e.engine = :engine AND e.nodes = :nodes AND e.lines = :lines
LEFT JOIN evaluation_lines l ON l.evaluation_id = e.id AND l.rank = 1
WHERE p.player_id = :player AND p.game_id = :game
ORDER BY p.ply
"""


def detect_mistakes(
    conn: sqlite3.Connection, player_id: str, engine: str, settings: EngineConfig, material_moves: int
) -> int:
    """Judge every evaluated game that has no result for these settings and rules. Returns how many."""
    source = {
        "player": player_id,
        "engine": engine,
        "nodes": settings.nodes,
        "lines": settings.lines,
        "rules": f"version {RULES_VERSION}, material within {material_moves} moves",
    }
    games = conn.execute(READY, source).fetchall()
    for game in games:
        _judge_game(conn, source | {"game": game["id"]}, game["player_color"], material_moves)
    return len(games)


def _judge_game(conn: sqlite3.Connection, source: dict, player_color: str, material_moves: int) -> None:
    rows = conn.execute(BEST_LINES, source).fetchall()
    mistakes, types = [], []
    for row, following in pairwise(rows):
        mistake = find_mistake(_evaluated(row), row["move_uci"], _evaluated(following), material_moves)
        if mistake is None:
            continue
        move = (source["player"], source["game"], row["ply"])
        by_player = int(row["side_to_move"] == player_color)
        mistakes.append((*move, by_player, mistake.severity, mistake.win_before, mistake.win_after))
        types += [(*move, t.type, t.points, t.piece, t.square, t.moves) for t in mistake.types]

    with conn:
        for table in ("mistake_types", "mistakes", "analyses"):
            conn.execute(f"DELETE FROM {table} WHERE player_id = :player AND game_id = :game", source)
        conn.execute("INSERT INTO analyses VALUES (:player, :game, :engine, :nodes, :lines, :rules)", source)
        conn.executemany("INSERT INTO mistakes VALUES (?, ?, ?, ?, ?, ?, ?)", mistakes)
        conn.executemany("INSERT INTO mistake_types VALUES (?, ?, ?, ?, ?, ?, ?, ?)", types)


def _evaluated(row: sqlite3.Row) -> Evaluated:
    return Evaluated(row["position_key"], row["cp"], row["mate"], tuple((row["pv"] or "").split()), row["outcome"])
