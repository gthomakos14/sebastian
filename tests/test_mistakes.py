"""Positions with known answers. The lines are written by hand, so each rule is tested on its own."""

import chess
import pytest

from sebastian.mistakes import Evaluated, find_mistake, winning_chance
from sebastian.positions import position_key

QUIET = "Kf8 Ke2 Ke8 Ke3"


def judge(fen, played, best, reply, before, after, limit=3, outcome=None):
    """Judge a move. Lines are SAN; scores are centipawns for White, or "#n" for mate in n."""
    board = chess.Board(fen)
    start = Evaluated(position_key(board), *_score(before), _uci(board, best))
    move = board.push_san(played)
    end_score = _score(after) if outcome is None else (None, None)
    end = Evaluated(position_key(board), *end_score, _uci(board, reply), outcome)
    return find_mistake(start, move.uci(), end, material_moves=limit)


def _score(score):
    return (None, int(score[1:])) if isinstance(score, str) else (score, None)


def _uci(board, line):
    board = board.copy()
    return tuple(board.push_san(san).uci() for san in line.split())


def types(mistake):
    return {t.type for t in mistake.types}


KNIGHT_VS_ROOK = "3r2k1/5ppp/8/8/8/2N5/5PPP/6K1 w - - 0 1"


def test_winning_chances_use_the_lichess_formula():
    assert winning_chance(0, None, chess.WHITE) == 50
    assert winning_chance(100, None, chess.WHITE) == pytest.approx(59.1, abs=0.05)
    assert winning_chance(100, None, chess.BLACK) == pytest.approx(40.9, abs=0.05)
    assert winning_chance(5000, None, chess.WHITE) == winning_chance(1000, None, chess.WHITE)
    assert winning_chance(None, 3, chess.WHITE) == 100
    assert winning_chance(None, 3, chess.BLACK) == 0


@pytest.mark.parametrize(
    ("after", "severity"), [(-50, None), (-60, "inaccuracy"), (-111, "mistake"), (-180, "blunder"), ("#-4", "blunder")]
)
def test_severity_follows_the_drop_in_winning_chances(after, severity):
    # From an even position these are drops of 4.6, 5.5, 10.1, 16.0 and 50 points.
    mistake = judge(KNIGHT_VS_ROOK, "Kh1", "Kf1 Kf8", "Kf8 Kg1", before=0, after=after)

    assert (mistake and mistake.severity) == severity


def test_an_undefended_knight_is_hung():
    mistake = judge(KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8 Ke2 Ke7", "Rxd5 Kf1 " + QUIET, before=-200, after=-700)

    [hung] = mistake.types
    assert (hung.type, hung.piece, hung.square, hung.points, hung.moves) == ("hung_piece", "knight", "d5", -3, 1)


def test_the_rules_work_the_same_for_black():
    fen = "6k1/5ppp/2n5/8/8/8/5PPP/3R2K1 b - - 0 1"
    mistake = judge(fen, "Nd4", "Kf8 Kf1 Ke7 Ke2", "Rxd4 Kf8 Kf1 Ke7 Ke2", before=200, after=700)

    [hung] = mistake.types
    assert (hung.type, hung.piece, hung.square, hung.points) == ("hung_piece", "knight", "d4", -3)


def test_an_even_trade_is_not_a_hung_piece():
    fen = "6k1/5ppp/5n2/8/4P3/2N5/5PPP/6K1 w - - 0 1"
    mistake = judge(fen, "Nd5", "f3 Kf8 Kf2 Ke7", "Nxd5 exd5 Kf8 Kf1 Ke7 Ke2", before=100, after=0)

    assert mistake.types == ()


def test_a_line_that_stops_during_a_trade_does_not_count_the_unanswered_capture():
    fen = "6k1/5ppp/5n2/8/4P3/2N5/5PPP/6K1 w - - 0 1"
    mistake = judge(fen, "Nd5", "f3 Kf8 Kf2 Ke7", "Kf8 Kf1 Nxd5", before=100, after=0)

    assert mistake.types == ()


def test_losing_a_rook_for_a_bishop_counts_but_a_pawn_does_not():
    rook = "2b3k1/5ppp/8/8/8/4R3/5PPP/6K1 w - - 0 1"
    exchange = judge(rook, "Rh3", "Kf1 Kf8 Kg1 Kg8", "Bxh3 gxh3 Kf8 Kf1 Ke7 Ke2", before=200, after=0)
    pawn = judge("3r2k1/5ppp/8/8/8/3P4/5PPP/3R2K1 w - - 0 1", "Rb1", "Kf1 Kf8", "Rxd3 Kf1 Kf8 Ke2", before=100, after=0)

    assert [(t.type, t.piece, t.points) for t in exchange.types] == [("hung_piece", "rook", -2)]
    assert pawn.types == ()


def test_a_bad_capture_is_a_net_loss():
    fen = "6k1/5p1p/6p1/5n2/8/3Q4/5PPP/6K1 w - - 0 1"
    mistake = judge(fen, "Qxf5", "Qd8+ Kg7 Kf1 h5", "gxf5 Kf1 " + QUIET, before=700, after=-300)

    hung = next(t for t in mistake.types if t.type == "hung_piece")
    assert (hung.piece, hung.square, hung.points) == ("queen", "f5", -6)


def test_a_piece_that_falls_after_the_move_limit_is_recorded_as_lost_later():
    reply = "Kf8 Kf1 Ke8 Kg1 Kf8 Kf1 Rxd5 Ke2 Ke7 Ke3"
    args = (KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8 Ke2 Ke7", reply, -200, -700)

    [later] = judge(*args, limit=3).types
    [hung] = judge(*args, limit=4).types

    assert (later.type, later.points, later.moves) == ("material_later", -3, 4)
    assert hung.type == "hung_piece"


def test_a_piece_that_is_lost_either_way_is_not_hung():
    best = "Kf1 Rd3 Ke1 Rxc3 Kd2 Rc7 Ke2 Kf8"
    mistake = judge(KNIGHT_VS_ROOK, "Nd5", best, "Rxd5 Kf1 " + QUIET, before=-200, after=-700)

    assert mistake.types == ()


HANGING_KNIGHT = "6k1/5ppp/8/3n4/8/2N5/5PPP/6K1 w - - 0 1"


def test_passing_up_a_free_knight_is_a_missed_win_of_material():
    mistake = judge(HANGING_KNIGHT, "Ne4", "Nxd5 Kf8 Kf1 Ke8", "Kf8 Kf1 Ke8 Ke2", before=500, after=0)

    [missed] = [t for t in mistake.types if t.type != "thrown_win"]
    assert (missed.type, missed.piece, missed.square, missed.points, missed.moves) == (
        "missed_material", "knight", "d5", 3, 1,
    )


def test_a_move_can_miss_material_and_hang_a_piece():
    mistake = judge(HANGING_KNIGHT, "Kf1", "Nxd5 Kf8 Kf1 Ke8", "Nxc3 Ke1 Kf8 Kd2 Ke7", before=250, after=-500)

    assert types(mistake) == {"missed_material", "hung_piece"}


def test_missing_a_promotion_counts_as_material():
    fen = "8/4P1k1/8/8/8/8/6K1/8 w - - 0 1"
    mistake = judge(fen, "Kg3", "e8=Q Kf6 Kf3 Kg5", "Kf7 Kf3 Kxe7 Ke3 Kd6", before=900, after=0)

    missed = next(t for t in mistake.types if t.type == "missed_material")
    assert (missed.piece, missed.square, missed.points) == ("pawn", "e8", 8)


def test_a_sound_sacrifice_is_not_a_mistake():
    assert judge(KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8 Ke2 Ke7", "Rxd5 Kf1 " + QUIET, before=600, after=580) is None


def test_the_engines_own_move_is_never_a_mistake():
    # Deeper search after the move can lower the score, but there was nothing better to play.
    assert judge(KNIGHT_VS_ROOK, "Nd5", "Nd5 Kf8", "Rxd5 Kf1 " + QUIET, before=0, after=-400) is None


def test_allowing_a_forced_mate_gets_the_mate_type_and_no_material_type():
    mistake = judge(KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8 Ke2 Ke7", "Rxd5 Kf1 " + QUIET, before=0, after="#-4")

    [mate] = mistake.types
    assert (mate.type, mate.moves) == ("allowed_mate", 4)


def test_a_player_who_was_already_being_mated_did_not_allow_it():
    assert judge(KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8", "Rxd5 Kf1", before="#-5", after="#-1") is None


def test_giving_up_a_forced_mate_for_an_even_game_is_a_thrown_win():
    mistake = judge(KNIGHT_VS_ROOK, "Nd5", "Kf1 Kf8", "Rxd5 Kf1", before="#5", after=0)

    assert types(mistake) == {"thrown_win"}


@pytest.mark.parametrize(
    ("before", "after", "thrown"), [(299, 0, True), (298, 0, False), (299, 1, False), (299, -400, True)]
)
def test_a_win_is_thrown_away_from_75_percent_down_to_50(before, after, thrown):
    mistake = judge(KNIGHT_VS_ROOK, "Kh1", "Kf1 Kf8", "Kf8 Kg1", before, after)

    assert ("thrown_win" in types(mistake)) is thrown


def test_stalemating_a_lost_opponent_throws_away_the_win():
    mistake = judge("7k/8/6K1/8/8/8/5Q2/8 w - - 0 1", "Qf7", "Qf8#", "", before="#1", after=None, outcome="stalemate")

    assert (types(mistake), mistake.win_after) == ({"thrown_win"}, 50)


def test_checkmate_is_not_a_mistake():
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    assert judge(fen, "Rd8#", "Rd8#", "", before="#1", after=None, outcome="checkmate") is None
