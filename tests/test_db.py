import sqlite3

import pytest

from sebastian.db import MIGRATIONS, connect


def add_game(conn, game_id, age):
    conn.execute(
        """INSERT INTO games (player_id, id, created_at, variant, speed, rated, status, moves, player_color)
           VALUES ('p', ?, unixepoch('now', ?) * 1000, 'standard', 'blitz', 1, 'mate', '', 'white')""",
        (game_id, age),
    )


def recent(conn):
    return [row["id"] for row in conn.execute("SELECT id FROM recent_games ORDER BY id")]


@pytest.fixture
def player(conn):
    conn.execute("INSERT INTO players (id, name) VALUES ('p', 'P')")
    return conn


def test_database_uses_wal_so_the_ui_can_read_during_writes(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_parent_folder_is_created(tmp_path):
    connect(tmp_path / "a" / "b" / "games.db", window_months=6).close()

    assert (tmp_path / "a" / "b" / "games.db").exists()


def test_recent_games_leaves_out_games_older_than_the_window(player):
    add_game(player, "new", "-5 months")
    add_game(player, "old", "-7 months")

    assert recent(player) == ["new"]


def test_changing_the_window_rebuilds_the_view_and_keeps_every_game(player, db_path):
    add_game(player, "new", "-5 months")
    add_game(player, "old", "-7 months")
    player.commit()

    with connect(db_path, window_months=12) as wider:
        assert recent(wider) == ["new", "old"]
    wider.close()


def test_a_game_must_belong_to_a_known_player(conn):
    with pytest.raises(sqlite3.IntegrityError):
        add_game(conn, "orphan", "-1 day")


def test_a_database_from_a_newer_version_is_refused(conn, db_path):
    conn.execute("PRAGMA user_version = 99")

    with pytest.raises(RuntimeError, match="99"):
        connect(db_path, window_months=6)


def test_a_version_1_database_is_upgraded_and_keeps_its_data(db_path):
    old = sqlite3.connect(db_path)
    old.executescript(MIGRATIONS[0] + "PRAGMA user_version = 1;")
    old.execute("INSERT INTO players (id, name) VALUES ('p', 'P')")
    add_game(old, "kept", "-1 day")
    old.commit()
    old.close()

    upgraded = connect(db_path, window_months=6)

    assert recent(upgraded) == ["kept"]
    assert upgraded.execute("SELECT count(*) FROM mistakes").fetchone()[0] == 0
    upgraded.close()
