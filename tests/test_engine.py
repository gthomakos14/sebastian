import chess
import pytest
from chess.engine import Cp, PovScore

from sebastian.engine import Engine, EngineError, last_exact_lines


@pytest.fixture(scope="module")
def engine(stockfish):
    with Engine(stockfish) as engine:
        yield engine


def info(rank, depth, cp, moves, **bound):
    score = PovScore(Cp(cp), chess.WHITE)
    return {"multipv": rank, "depth": depth, "score": score, "pv": [chess.Move.from_uci(m) for m in moves], **bound}


def test_a_search_cut_off_mid_depth_falls_back_to_the_last_exact_lines():
    # Stockfish 19 really ends this way: a bound with a two-move line at the node limit.
    infos = [
        info(1, 18, 10, ["f8c5", "d2d3", "g8f6"]),
        info(2, 18, 14, ["g8f6", "f3g5", "d7d5"]),
        info(1, 19, 13, ["f8c5", "d2d3"], lowerbound=True),
        info(2, 18, 14, ["g8f6", "f3g5", "d7d5"]),
    ]

    lines = last_exact_lines(infos, expected=2)

    assert [(line["depth"], len(line["pv"])) for line in lines] == [(18, 3), (18, 3)]


def test_lines_from_different_depths_are_not_mixed():
    # The node limit hit after depth 19 re-scored only the first line, which now
    # looks worse than the second. Neither score can be compared with the other.
    infos = [
        info(1, 18, 10, ["f8c5", "d2d3", "g8f6"]),
        info(2, 18, 5, ["g8f6", "f3g5", "d7d5"]),
        info(1, 19, -60, ["f8c5", "c2c3", "g8f6"]),
        info(2, 18, 5, ["g8f6", "f3g5", "d7d5"]),
    ]

    lines = last_exact_lines(infos, expected=2)

    assert [(line["depth"], line["score"].white().score()) for line in lines] == [(18, 10), (18, 5)]


def test_an_incomplete_set_of_lines_is_not_used():
    infos = [info(1, 5, 10, ["e2e4"]), info(2, 5, 5, ["d2d4"]), info(1, 6, 90, ["g2g4"])]

    assert [line["pv"][0].uci() for line in last_exact_lines(infos, expected=2)] == ["e2e4", "d2d4"]


def test_status_messages_between_lines_are_ignored():
    infos = [info(1, 5, 10, ["e2e4"]), {"string": "hello"}, {"currmove": None}, info(2, 5, 5, ["d2d4"])]

    assert len(last_exact_lines(infos, expected=2)) == 2


def test_no_complete_set_is_an_error():
    with pytest.raises(EngineError):
        last_exact_lines([info(1, 1, 10, ["e2e4"])], expected=2)


def test_engine_reports_its_version(engine):
    assert engine.name.startswith("Stockfish")


def test_mate_is_counted_from_whites_side(engine):
    white_mates = engine.evaluate(chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"), nodes=20_000, lines=3)
    black_mates = engine.evaluate(chess.Board("3r2k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1"), nodes=20_000, lines=3)

    assert (white_mates[0].mate, white_mates[0].cp, white_mates[0].pv) == (1, None, ("d1d8",))
    assert (black_mates[0].mate, black_mates[0].cp) == (-1, None)


def test_centipawns_are_from_whites_side_even_with_black_to_move(engine):
    white_a_rook_up = chess.Board("r3k3/ppp2ppp/8/8/8/8/PPP2PPP/R3K2R b - - 0 1")

    [best] = engine.evaluate(white_a_rook_up, nodes=20_000, lines=1)

    assert best.cp > 200


def test_fewer_legal_moves_than_lines_gives_one_line_per_move(engine):
    one_legal_move = chess.Board("7k/8/8/8/8/8/6r1/K7 w - - 0 1")
    assert one_legal_move.legal_moves.count() == 1

    assert len(engine.evaluate(one_legal_move, nodes=2_000, lines=3)) == 1


def test_results_do_not_depend_on_what_was_searched_before(engine):
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3")
    first = engine.evaluate(board, nodes=50_000, lines=3)
    after = board.copy()
    after.push_san("Nf6")
    engine.evaluate(after, nodes=50_000, lines=3)

    assert engine.evaluate(board, nodes=50_000, lines=3) == first


def test_chess960_lines_can_be_replayed_on_the_board(engine):
    board = chess.Board("4k3/pppppppp/8/8/8/8/PPPPPPPP/5KR1 w K - 0 1", chess960=True)

    for line in engine.evaluate(board, nodes=20_000, lines=3):
        replay = board.copy()
        for move in line.pv:
            replay.push_uci(move)


def test_a_finished_position_cannot_be_evaluated(engine):
    with pytest.raises(ValueError, match="legal move"):
        engine.evaluate(chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), nodes=1_000, lines=3)


def test_a_missing_engine_says_how_to_fix_it():
    with pytest.raises(EngineError, match="no-such-engine"):
        Engine("no-such-engine")
