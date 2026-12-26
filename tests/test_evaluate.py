from dataclasses import replace

import pytest

from sebastian.config import EngineConfig
from sebastian.db import connect
from sebastian.evaluate import evaluate_games
from sebastian.ingest import store_game


@pytest.fixture
def settings(stockfish):
    return EngineConfig(path=stockfish, nodes=2_000, lines=3, workers=2)


@pytest.fixture
def player(conn, make_game):
    conn.execute("INSERT INTO players (id, name) VALUES ('sebastian', 'Sebastian')")
    store_game(conn, "sebastian", make_game())  # four positions, then checkmate
    return conn


def count(conn, table="evaluations"):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_every_position_with_a_legal_move_is_evaluated(player, settings):
    result = evaluate_games(player, "sebastian", settings)

    assert result["analyzed"] == 1
    assert result["waiting"] == 0
    assert result["positions_evaluated"] == 4
    assert count(player) == 4
    assert count(player, "evaluation_lines") == 12


def test_the_allowed_mate_is_visible_in_the_stored_lines(player, settings):
    evaluate_games(player, "sebastian", settings)

    best = player.execute(
        """SELECT l.mate, l.pv, e.engine, e.nodes FROM positions p
           JOIN evaluations e USING (position_key)
           JOIN evaluation_lines l ON l.evaluation_id = e.id AND l.rank = 1
           WHERE p.ply = 3"""
    ).fetchone()
    assert (best["mate"], best["pv"]) == (-1, "d8h4")
    assert best["engine"].startswith("Stockfish")
    assert best["nodes"] == 2_000


def test_a_second_run_has_nothing_to_do(player, settings):
    evaluate_games(player, "sebastian", settings)

    result = evaluate_games(player, "sebastian", settings)

    assert (result["analyzed"], result["positions_evaluated"]) == (0, 0)


def test_games_that_share_positions_reuse_their_evaluations(player, settings, make_game):
    store_game(player, "sebastian", make_game(id="game0002", moves="f3 e5 g4 a6"))

    result = evaluate_games(player, "sebastian", settings)

    assert result["analyzed"] == 2
    assert result["positions_evaluated"] == 5


def test_another_player_reuses_the_same_evaluations(player, settings, make_game):
    evaluate_games(player, "sebastian", settings)
    player.execute("INSERT INTO players (id, name) VALUES ('opponent', 'Opponent')")
    store_game(player, "opponent", make_game())

    assert evaluate_games(player, "opponent", settings)["positions_evaluated"] == 0


def test_a_limit_takes_the_newest_games_and_reports_the_rest(player, settings, make_game):
    newer = make_game(id="newer", moves="d4 d5", createdAt=1_795_000_000_000)
    store_game(player, "sebastian", newer)

    result = evaluate_games(player, "sebastian", settings, max_games=1)

    assert (result["analyzed"], result["waiting"]) == (1, 1)
    evaluated = "SELECT count(*) FROM positions p JOIN evaluations USING (position_key) WHERE game_id = 'newer'"
    assert player.execute(evaluated).fetchone()[0] == 3


def test_a_limit_of_zero_evaluates_nothing(player, settings):
    result = evaluate_games(player, "sebastian", settings, max_games=0)

    assert (result["positions_evaluated"], result["waiting"]) == (0, 1)


def test_an_interrupted_run_keeps_its_work_and_the_next_run_finishes_it(player, settings, db_path):
    def stop_after_two(positions_done, **_):
        if positions_done == 2:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        evaluate_games(player, "sebastian", settings, progress=stop_after_two)

    other = connect(db_path, window_months=6)
    assert count(other) == 2
    other.close()
    assert evaluate_games(player, "sebastian", settings)["positions_evaluated"] == 2


def test_new_engine_settings_evaluate_again_and_keep_the_old_results(player, settings):
    evaluate_games(player, "sebastian", settings)

    result = evaluate_games(player, "sebastian", replace(settings, nodes=3_000))

    assert result["positions_evaluated"] == 4
    assert count(player) == 8
