import pytest
from conftest import ms

from sebastian.ingest import fetch_games, store_game

NOW = ms(2026, 12, 26, 12)
DAY = 86_400_000


@pytest.fixture
def player(conn):
    conn.execute("INSERT INTO players (id, name) VALUES ('sebastian', 'Sebastian')")
    return conn


def positions(conn, game_id="game0001"):
    return conn.execute("SELECT * FROM positions WHERE game_id = ? ORDER BY ply", (game_id,)).fetchall()


class Lichess:
    """Stands in for the network: returns the given games and records what was asked."""

    def __init__(self, *games, fail_after=None):
        self.games, self.fail_after, self.since = games, fail_after, None

    def __call__(self, since):
        self.since = since
        for i, game in enumerate(self.games):
            if i == self.fail_after:
                raise ConnectionError("dropped")
            yield game


def fetch(conn, lichess, now=NOW, window_months=6):
    return fetch_games(conn, "Sebastian", lichess, now=now, window_months=window_months)


def test_game_details_are_stored_from_the_players_side(player, make_game):
    store_game(player, "sebastian", make_game())

    game = player.execute("SELECT * FROM games").fetchone()
    assert (game["player_color"], game["player_rating"]) == ("black", 1520)
    assert (game["opponent"], game["opponent_rating"], game["opponent_ai"]) == ("Opponent", 1500, None)
    assert (game["speed"], game["winner"], game["clock_initial"], game["clock_increment"]) == ("blitz", "black", 180, 2)
    assert (game["opening_eco"], game["created_at"]) == ("A00", 1_790_000_000_000)


def test_each_position_records_the_move_played_and_the_movers_clock(player, make_game):
    store_game(player, "sebastian", make_game())

    rows = positions(player)
    assert [row["move_san"] for row in rows] == ["f3", "e5", "g4", "Qh4#", None]
    assert [row["move_uci"] for row in rows] == ["f2f3", "e7e5", "g2g4", "d8h4", None]
    assert [row["clock_after"] for row in rows] == [18003, 18003, 17900, 17800, None]
    assert [row["side_to_move"] for row in rows] == ["white", "black", "white", "black", "white"]
    assert [row["outcome"] for row in rows] == [None, None, None, None, "checkmate"]


def test_games_without_clocks_are_stored(player, make_game):
    game = make_game(speed="correspondence")
    del game["clocks"], game["clock"]

    store_game(player, "sebastian", game)

    assert {row["clock_after"] for row in positions(player)} == {None}


def test_a_game_against_the_computer_records_its_level(player, make_game):
    game = make_game()
    game["players"]["white"] = {"aiLevel": 5}

    store_game(player, "sebastian", game)

    row = player.execute("SELECT opponent, opponent_ai FROM games").fetchone()
    assert tuple(row) == (None, 5)


def test_storing_the_same_game_twice_changes_nothing(player, make_game):
    assert store_game(player, "sebastian", make_game()) is True
    assert store_game(player, "sebastian", make_game()) is False
    assert len(positions(player)) == 5


def test_chess960_castling_is_read_from_the_starting_position(player, make_game):
    fen = "4k3/pppppppp/8/8/8/8/PPPPPPPP/5KR1 w K - 0 1"
    store_game(player, "sebastian", make_game(variant="chess960", initialFen=fen, moves="O-O a6", clocks=[]))

    first, second, _ = positions(player)
    assert first["move_uci"] == "f1g1"
    assert second["position_key"].startswith("4k3/pppppppp/8/8/8/8/PPPPPPPP/5RK1 b")


@pytest.mark.parametrize("variant", ["atomic", "fromPosition"])
def test_other_variants_are_stored_but_not_set_up_for_analysis(player, make_game, variant):
    store_game(player, "sebastian", make_game(variant=variant))

    assert player.execute("SELECT count(*) FROM games").fetchone()[0] == 1
    assert positions(player) == []


def test_a_game_the_player_was_not_in_is_refused(player, make_game):
    with pytest.raises(ValueError, match="game0001"):
        store_game(player, "someone-else", make_game())


def test_first_run_asks_for_the_whole_window(conn, make_game):
    lichess = Lichess(make_game())

    counts = fetch(conn, lichess)

    assert lichess.since == ms(2026, 6, 26, 12)
    assert counts == {"fetched": 1, "new": 1, "ongoing": 0}


def test_later_runs_ask_from_the_last_sync_with_a_day_of_overlap(conn, make_game):
    fetch(conn, Lichess(make_game()))
    again = Lichess(make_game())

    counts = fetch(conn, again, now=NOW + 5 * DAY)

    assert again.since == NOW - DAY
    assert counts == {"fetched": 1, "new": 0, "ongoing": 0}


def test_an_unfinished_game_is_not_stored_and_is_picked_up_once_it_ends(conn, make_game):
    started = NOW - 40 * DAY
    fetch(conn, Lichess(make_game(id="slow", status="started", createdAt=started)))
    assert conn.execute("SELECT count(*) FROM games").fetchone()[0] == 0

    later = Lichess(make_game(id="slow", createdAt=started))
    fetch(conn, later, now=NOW + 5 * DAY)

    assert later.since <= started
    assert conn.execute("SELECT count(*) FROM games").fetchone()[0] == 1


def test_a_dropped_download_keeps_its_games_and_is_retried_from_the_same_date(conn, make_game):
    with pytest.raises(ConnectionError):
        fetch(conn, Lichess(make_game(id="one"), make_game(id="two"), fail_after=1))
    assert conn.execute("SELECT count(*) FROM games").fetchone()[0] == 1

    retry = Lichess(make_game(id="one"), make_game(id="two"))
    counts = fetch(conn, retry)

    assert retry.since == ms(2026, 6, 26, 12)
    assert counts["new"] == 1


def test_a_longer_window_fetches_the_games_it_adds(conn, make_game):
    fetch(conn, Lichess(make_game()))
    wider = Lichess(make_game())

    fetch(conn, wider, window_months=12)

    assert wider.since == ms(2025, 12, 26, 12)
