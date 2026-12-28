import copy
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sebastian.db import connect

# A finished game in the shape Lichess exports: one more clock than moves.
GAME = {
    "id": "game0001",
    "rated": True,
    "variant": "standard",
    "speed": "blitz",
    "perf": "blitz",
    "createdAt": 1_790_000_000_000,
    "lastMoveAt": 1_790_000_300_000,
    "status": "mate",
    "players": {
        "white": {"user": {"name": "Opponent", "id": "opponent"}, "rating": 1500},
        "black": {"user": {"name": "Sebastian", "id": "sebastian"}, "rating": 1520},
    },
    "winner": "black",
    "opening": {"eco": "A00", "name": "Barnes Opening: Fool's Mate", "ply": 4},
    "moves": "f3 e5 g4 Qh4#",
    "clocks": [18003, 18003, 17900, 17800, 17700],
    "clock": {"initial": 180, "increment": 2, "totalTime": 260},
}


def ms(*args):
    return int(datetime(*args, tzinfo=UTC).timestamp() * 1000)


@pytest.fixture(autouse=True)
def no_real_settings(tmp_path, monkeypatch):
    """Keep the tests away from the real sebastian.toml and .env."""
    monkeypatch.setenv("SEBASTIAN_CONFIG", str(tmp_path / "sebastian.toml"))
    monkeypatch.delenv("LICHESS_TOKEN", raising=False)


@pytest.fixture
def make_game():
    def make(**overrides):
        return copy.deepcopy(GAME) | overrides

    return make


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def conn(db_path):
    connection = connect(db_path, window_months=6)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def stockfish():
    local = Path(__file__).parent.parent / "engines" / "stockfish"
    path = os.environ.get("STOCKFISH") or shutil.which("stockfish")
    if not path and local.exists():
        path = str(local)
    if not path:
        pytest.skip("Stockfish not found: put it on PATH or set STOCKFISH")
    return path
