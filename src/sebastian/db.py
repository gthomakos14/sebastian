"""The SQLite store."""

import sqlite3
from pathlib import Path

# One script per schema version. Never edit one that has been released: add another.
# Times are Unix milliseconds (UTC), as Lichess sends them.
MIGRATIONS = [
    """
CREATE TABLE players (
    id             TEXT PRIMARY KEY,  -- lower-case Lichess ID
    name           TEXT NOT NULL,
    synced_from    INTEGER,           -- games created in this range are stored
    synced_through INTEGER
) STRICT;

CREATE TABLE games (
    player_id       TEXT NOT NULL REFERENCES players (id),
    id              TEXT NOT NULL,
    created_at      INTEGER NOT NULL,
    last_move_at    INTEGER,
    variant         TEXT NOT NULL,
    speed           TEXT NOT NULL,     -- the time control that trends are split by
    rated           INTEGER NOT NULL,
    status          TEXT NOT NULL,
    winner          TEXT,              -- 'white', 'black', or NULL for no winner
    player_color    TEXT NOT NULL,
    player_rating   INTEGER,
    opponent        TEXT,              -- NULL for anonymous opponents and the computer
    opponent_rating INTEGER,
    opponent_ai     INTEGER,           -- computer level, or NULL for a person
    opening_eco     TEXT,
    opening_name    TEXT,
    clock_initial   INTEGER,           -- seconds
    clock_increment INTEGER,           -- seconds
    initial_fen     TEXT,              -- NULL for the standard start
    moves           TEXT NOT NULL,     -- SAN, separated by spaces
    PRIMARY KEY (player_id, id)
) STRICT, WITHOUT ROWID;

CREATE INDEX games_by_date ON games (player_id, created_at);

-- One row per position in each analyzed game, and the move played from it.
-- The last position has no move.
CREATE TABLE positions (
    player_id    TEXT NOT NULL,
    game_id      TEXT NOT NULL,
    ply          INTEGER NOT NULL,     -- moves played before this position
    position_key TEXT NOT NULL,
    side_to_move TEXT NOT NULL,
    move_uci     TEXT,
    move_san     TEXT,
    clock_after  INTEGER,              -- mover's time left after the move, in centiseconds
    outcome      TEXT,                 -- 'checkmate' or 'stalemate'; there is nothing to evaluate
    PRIMARY KEY (player_id, game_id, ply),
    FOREIGN KEY (player_id, game_id) REFERENCES games (player_id, id)
) STRICT, WITHOUT ROWID;

CREATE INDEX positions_by_key ON positions (position_key);

-- Raw engine output, shared by all games and players that reach a position.
CREATE TABLE evaluations (
    id           INTEGER PRIMARY KEY,
    position_key TEXT NOT NULL,
    engine       TEXT NOT NULL,        -- name and version, as the engine reports it
    nodes        INTEGER NOT NULL,
    lines        INTEGER NOT NULL,     -- lines asked for
    UNIQUE (position_key, engine, nodes, lines)
) STRICT;

CREATE TABLE evaluation_lines (
    evaluation_id INTEGER NOT NULL REFERENCES evaluations (id),
    rank          INTEGER NOT NULL,    -- 1 is the best line
    depth         INTEGER NOT NULL,
    cp            INTEGER,             -- centipawns for White; NULL when there is a forced mate
    mate          INTEGER,             -- moves to mate; negative when Black mates
    pv            TEXT NOT NULL,       -- UCI moves, separated by spaces
    PRIMARY KEY (evaluation_id, rank),
    CHECK ((cp IS NULL) <> (mate IS NULL))
) STRICT, WITHOUT ROWID;
""",
    """
-- Games already searched for mistakes, and what the result was based on.
CREATE TABLE analyses (
    player_id TEXT NOT NULL,
    game_id   TEXT NOT NULL,
    engine    TEXT NOT NULL,
    nodes     INTEGER NOT NULL,
    lines     INTEGER NOT NULL,
    rules     TEXT NOT NULL,
    PRIMARY KEY (player_id, game_id),
    FOREIGN KEY (player_id, game_id) REFERENCES games (player_id, id)
) STRICT, WITHOUT ROWID;

-- Moves by either side that cost at least 5 points of winning chances.
CREATE TABLE mistakes (
    player_id  TEXT NOT NULL,
    game_id    TEXT NOT NULL,
    ply        INTEGER NOT NULL,       -- the position the move was played from
    by_player  INTEGER NOT NULL,       -- 0 when the opponent made it
    severity   TEXT NOT NULL,          -- 'inaccuracy', 'mistake' or 'blunder'
    win_before REAL NOT NULL,          -- winning chances of the side that moved, in percent
    win_after  REAL NOT NULL,
    PRIMARY KEY (player_id, game_id, ply),
    FOREIGN KEY (player_id, game_id, ply) REFERENCES positions (player_id, game_id, ply)
) STRICT, WITHOUT ROWID;

-- What kind of mistake it was. A move can have several types, or none.
CREATE TABLE mistake_types (
    player_id TEXT NOT NULL,
    game_id   TEXT NOT NULL,
    ply       INTEGER NOT NULL,
    type      TEXT NOT NULL,           -- see mistakes.py
    points    INTEGER,                 -- material: negative if lost, positive if it could have been won
    piece     TEXT,                    -- the piece taken, or the pawn that promoted
    square    TEXT,
    moves     INTEGER,                 -- moves until the material or the mate
    PRIMARY KEY (player_id, game_id, ply, type),
    FOREIGN KEY (player_id, game_id, ply) REFERENCES mistakes (player_id, game_id, ply)
) STRICT, WITHOUT ROWID;
""",
]


def connect(path: Path, window_months: int) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")

    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        conn.close()
        raise RuntimeError(f"{path} uses schema version {version}; this program only knows up to {len(MIGRATIONS)}")
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        conn.executescript(f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;")

    _build_recent_games(conn, window_months)
    return conn


def _build_recent_games(conn: sqlite3.Connection, window_months: int) -> None:
    """Rebuild the view only when the window changed, so reads stay read-only."""
    sql = (
        "CREATE VIEW recent_games AS SELECT * FROM games "
        f"WHERE created_at >= unixepoch('now', '-{int(window_months)} months') * 1000"
    )
    current = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'recent_games'").fetchone()
    if current is None or current["sql"] != sql:
        conn.executescript(f"BEGIN; DROP VIEW IF EXISTS recent_games; {sql}; COMMIT;")
