"""Stores downloaded games and the positions in them."""

import sqlite3
from collections.abc import Callable, Iterable

import chess

from sebastian.positions import position_key

ANALYZED_VARIANTS = {"standard", "chess960"}
UNFINISHED = {"created", "started"}
OVERLAP_MS = 24 * 60 * 60 * 1000


def fetch_games(
    conn: sqlite3.Connection,
    username: str,
    export: Callable[[int], Iterable[dict]],
    now: int,
    window_months: int,
) -> dict[str, int]:
    """Store every game that finished since the last sync and return the counts.

    `export` takes a start time in milliseconds and returns games from then on.
    """
    player_id = username.lower()
    with conn:
        conn.execute("INSERT OR IGNORE INTO players (id, name) VALUES (?, ?)", (player_id, username))
    since, synced_from = _start_time(conn, player_id, now, window_months)

    counts = {"fetched": 0, "new": 0, "ongoing": 0}
    synced_through = now
    for game in export(since):
        if game["status"] in UNFINISHED:
            # Never stored, so never evaluated: engine help in a live game is cheating.
            # The next sync starts from here, however long the game takes.
            counts["ongoing"] += 1
            synced_through = min(synced_through, game["createdAt"])
            continue
        counts["fetched"] += 1
        counts["new"] += store_game(conn, player_id, game)

    # Only a complete download moves the range forward.
    with conn:
        conn.execute(
            "UPDATE players SET synced_from = ?, synced_through = ? WHERE id = ?",
            (synced_from, synced_through, player_id),
        )
    return counts


def _start_time(conn: sqlite3.Connection, player_id: str, now: int, window_months: int) -> tuple[int, int]:
    """Return where to fetch from, and the start of the range stored afterwards."""
    window_start = conn.execute(
        "SELECT unixepoch(?, 'unixepoch', ?) * 1000", (now // 1000, f"-{window_months} months")
    ).fetchone()[0]
    synced_from, synced_through = conn.execute(
        "SELECT synced_from, synced_through FROM players WHERE id = ?", (player_id,)
    ).fetchone()
    if synced_from is None or window_start < synced_from:
        return window_start, window_start
    return synced_through - OVERLAP_MS, synced_from


def store_game(conn: sqlite3.Connection, player_id: str, game: dict) -> bool:
    """Store one finished game. Returns False if it was already there."""
    color = _player_color(game, player_id)
    player = game["players"][color]
    opponent = game["players"]["black" if color == "white" else "white"]
    opening = game.get("opening") or {}
    clock = game.get("clock") or {}
    row = {
        "player_id": player_id,
        "id": game["id"],
        "created_at": game["createdAt"],
        "last_move_at": game.get("lastMoveAt"),
        "variant": game["variant"],
        "speed": game["speed"],
        "rated": int(game["rated"]),
        "status": game["status"],
        "winner": game.get("winner"),
        "player_color": color,
        "player_rating": player.get("rating"),
        "opponent": opponent.get("user", {}).get("name"),
        "opponent_rating": opponent.get("rating"),
        "opponent_ai": opponent.get("aiLevel"),
        "opening_eco": opening.get("eco"),
        "opening_name": opening.get("name"),
        "clock_initial": clock.get("initial"),
        "clock_increment": clock.get("increment"),
        "initial_fen": game.get("initialFen"),
        "moves": game.get("moves", ""),
    }
    with conn:
        inserted = conn.execute(
            f"INSERT OR IGNORE INTO games ({', '.join(row)}) VALUES ({', '.join(':' + name for name in row)})", row
        ).rowcount
        if inserted and game["variant"] in ANALYZED_VARIANTS:
            conn.executemany(
                "INSERT INTO positions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ((player_id, game["id"], *position) for position in _positions(game)),
            )
    return bool(inserted)


def _player_color(game: dict, player_id: str) -> str:
    for color, side in game["players"].items():
        if side.get("user", {}).get("id") == player_id:
            return color
    raise ValueError(f"{player_id} did not play in game {game['id']}")


def _positions(game: dict) -> Iterable[tuple]:
    board = chess.Board(game.get("initialFen") or chess.STARTING_FEN, chess960=game["variant"] == "chess960")
    # Lichess adds a final clock after the last move, so there can be more clocks than moves.
    clocks = game.get("clocks") or []
    moves = game.get("moves", "").split()
    for ply, san in enumerate(moves):
        move = board.parse_san(san)
        clock = clocks[ply] if ply < len(clocks) else None
        yield ply, position_key(board), _side(board), board.uci(move), board.san(move), clock, None
        board.push(move)
    outcome = "checkmate" if board.is_checkmate() else "stalemate" if board.is_stalemate() else None
    yield len(moves), position_key(board), _side(board), None, None, None, outcome


def _side(board: chess.Board) -> str:
    return chess.COLOR_NAMES[board.turn]
