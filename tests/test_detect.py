from dataclasses import replace

import pytest

from sebastian.config import EngineConfig
from sebastian.detect import detect_mistakes
from sebastian.evaluate import evaluate_games
from sebastian.ingest import store_game


@pytest.fixture
def settings(stockfish):
    return EngineConfig(path=stockfish, nodes=2_000, lines=3, workers=2)


@pytest.fixture
def player(conn, make_game):
    conn.execute("INSERT INTO players (id, name) VALUES ('sebastian', 'Sebastian')")
    store_game(conn, "sebastian", make_game())  # 1. f3 e5 2. g4 Qh4#, and the player is Black
    return conn


def evaluate(conn, settings, **options):
    return evaluate_games(conn, "sebastian", settings, **options)["engine"]


def test_mistakes_by_both_players_are_stored_with_who_made_them(player, settings):
    engine = evaluate(player, settings)

    assert detect_mistakes(player, "sebastian", engine, settings, material_moves=3) == 1

    [row] = player.execute("SELECT * FROM mistakes JOIN mistake_types USING (player_id, game_id, ply)").fetchall()
    assert (row["ply"], row["by_player"], row["severity"]) == (2, 0, "blunder")
    assert (row["type"], row["moves"], row["win_after"]) == ("allowed_mate", 1, 0)


def test_a_finished_game_is_not_judged_again(player, settings):
    engine = evaluate(player, settings)
    detect_mistakes(player, "sebastian", engine, settings, material_moves=3)

    assert detect_mistakes(player, "sebastian", engine, settings, material_moves=3) == 0


def test_a_partly_evaluated_game_waits(player, settings, make_game):
    def stop(positions_done, **_):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        evaluate(player, settings, progress=stop)
    engine = player.execute("SELECT engine FROM evaluations").fetchone()[0]

    assert detect_mistakes(player, "sebastian", engine, settings, material_moves=3) == 0


def test_changing_the_rules_or_the_engine_settings_replaces_the_old_results(player, settings):
    engine = evaluate(player, settings)
    detect_mistakes(player, "sebastian", engine, settings, material_moves=3)
    deeper = replace(settings, nodes=3_000)
    evaluate(player, deeper)

    for changed, limit in ((settings, 5), (deeper, 5)):
        player.execute("UPDATE mistakes SET severity = 'old'")
        assert detect_mistakes(player, "sebastian", engine, changed, material_moves=limit) == 1
        assert player.execute("SELECT count(*) FROM mistakes WHERE severity = 'old'").fetchone()[0] == 0
    [analysis] = player.execute("SELECT nodes, rules FROM analyses").fetchall()
    assert (analysis["nodes"], "within 5 moves" in analysis["rules"]) == (3_000, True)


def test_variants_that_are_not_analyzed_are_skipped(player, settings, make_game):
    store_game(player, "sebastian", make_game(id="atomic01", variant="atomic"))
    engine = evaluate(player, settings)

    assert detect_mistakes(player, "sebastian", engine, settings, material_moves=3) == 1


@pytest.mark.parametrize(
    ("fen", "moves", "expected"),
    [
        # A knight steps onto a square the rook attacks.
        ("3r2k1/pp3pp1/7p/8/8/P1N5/1P3PPP/4R1K1 w - - 0 1", "Nd5 Rxd5", {(0, "hung_piece", "knight", "d5")}),
        # A free rook is left on the board.
        ("6k1/5ppp/8/3r4/8/2N5/PP3PPP/6K1 w - - 0 1", "Kf1 Kf8", {(0, "missed_material", "rook", "d5")}),
        # Queen sacrifice on the back rank that forces mate.
        ("2r3k1/5ppp/8/8/8/8/3Q1PPP/3R2K1 w - - 0 1", "Qd8+ Rxd8 Rxd8#", set()),
    ],
)
def test_real_engine_lines_give_the_known_answer(conn, settings, make_game, fen, moves, expected):
    conn.execute("INSERT INTO players (id, name) VALUES ('sebastian', 'Sebastian')")
    # The exact position only matters to the rules, so any analyzed variant can carry it.
    store_game(conn, "sebastian", make_game(variant="chess960", initialFen=fen, moves=moves, clocks=[]))
    strong = replace(settings, nodes=200_000)
    engine = evaluate(conn, strong)
    detect_mistakes(conn, "sebastian", engine, strong, material_moves=3)

    material = conn.execute(
        "SELECT ply, type, piece, square FROM mistake_types WHERE ply = 0 AND type IN ('hung_piece', 'missed_material')"
    )
    assert {tuple(row) for row in material} == expected
