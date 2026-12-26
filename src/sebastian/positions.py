"""Text keys that identify a position for the evaluation cache."""

import chess


def position_key(board: chess.Board) -> str:
    """The FEN without its move number, which has no effect on the evaluation.

    Chess960 boards use file letters for castling rights. That keeps them apart
    from standard boards, whose engine lines write castling differently.
    """
    return board.fen(shredder=board.chess960).rsplit(" ", 1)[0]


def board_from_key(key: str) -> chess.Board:
    castling = key.split()[2]
    chess960 = castling != "-" and not set(castling) <= set("KQkq")
    return chess.Board(f"{key} 1", chess960=chess960)
