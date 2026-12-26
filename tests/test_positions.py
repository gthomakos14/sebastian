import chess

from sebastian.positions import board_from_key, position_key


def test_key_ignores_the_move_number():
    early = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 7 10")
    late = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 7 60")

    assert position_key(early) == position_key(late)


def test_key_keeps_the_halfmove_clock_because_the_fifty_move_rule_changes_evaluations():
    fresh = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 0 60")
    stale = chess.Board("4k3/8/8/8/8/8/8/4K2R w K - 98 60")

    assert position_key(fresh) != position_key(stale)


def test_en_passant_square_counts_only_when_the_capture_is_legal():
    board = chess.Board()
    board.push_san("e4")

    assert position_key(board).split()[3] == "-"


def test_key_round_trips_a_standard_board():
    board = chess.Board()
    board.push_san("e4")

    restored = board_from_key(position_key(board))

    assert restored.chess960 is False
    assert position_key(restored) == position_key(board)


def test_key_round_trips_a_chess960_board_with_castling_rights():
    board = chess.Board.from_chess960_pos(100)

    restored = board_from_key(position_key(board))

    assert restored.chess960 is True
    assert position_key(restored) == position_key(board)
    assert restored.castling_rights == board.castling_rights


def test_standard_start_and_chess960_position_518_do_not_share_a_key():
    # The engine writes castling differently in Chess960 mode.
    assert position_key(chess.Board()) != position_key(chess.Board.from_chess960_pos(518))
