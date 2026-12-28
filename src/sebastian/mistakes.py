"""Decides whether a move was a mistake, and which kind. Every rule is applied here and nowhere else."""

import math
from dataclasses import dataclass

import chess

from sebastian.positions import board_from_key

# Raise this when a rule changes, so stored results are worked out again.
RULES_VERSION = 1

SEVERITIES = ((15, "blunder"), (10, "mistake"), (5, "inaccuracy"))  # drop in winning chances, in points
WON, EVEN = 75, 50  # a win is thrown away when winning chances fall from WON to EVEN
MATERIAL_SWING = 2
PIECE_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


@dataclass(frozen=True)
class Evaluated:
    """A position with its best engine line. A finished game has an outcome and no line."""

    key: str
    cp: int | None
    mate: int | None
    pv: tuple[str, ...]
    outcome: str | None = None


@dataclass(frozen=True)
class MistakeType:
    """One kind of mistake a move made, and the evidence for it.

    `points` is material: negative if the player loses it, positive if they could have won it.
    `piece` and `square` say what was taken, or the pawn that promoted. `moves` is how many
    moves it takes the side that gains, whether that is material or mate.
    """

    type: str
    points: int | None = None
    piece: str | None = None
    square: str | None = None
    moves: int | None = None


@dataclass(frozen=True)
class Mistake:
    severity: str
    win_before: float
    win_after: float
    types: tuple[MistakeType, ...]


def winning_chance(cp: int | None, mate: int | None, color: chess.Color) -> float:
    """Winning chances in percent for one side, by the Lichess formula. Scores are from White's side."""
    if mate is not None:
        white = 100.0 if mate > 0 else 0.0
    else:
        capped = max(-1000, min(1000, cp))
        white = 50 + 50 * (2 / (1 + math.exp(-0.00368208 * capped)) - 1)
    return white if color == chess.WHITE else 100 - white


def find_mistake(before: Evaluated, played: str, after: Evaluated, material_moves: int) -> Mistake | None:
    """Judge a move from the evaluations on either side of it. Returns None if it was not a mistake."""
    # A deeper look after the engine's own choice can lower the score, but nothing better was available.
    if after.outcome == "checkmate" or played == before.pv[0]:
        return None
    color = board_from_key(before.key).turn
    win_before = winning_chance(before.cp, before.mate, color)
    win_after = EVEN if after.outcome == "stalemate" else winning_chance(after.cp, after.mate, color)
    drop = win_before - win_after
    severity = next((name for least, name in SEVERITIES if drop >= least), None)
    if severity is None:
        return None

    types = []
    if _is_mated(after, color) and not _is_mated(before, color):
        types.append(MistakeType("allowed_mate", moves=abs(after.mate)))
    if win_before >= WON and win_after <= EVEN:
        types.append(MistakeType("thrown_win"))
    # Pieces given up to force or delay mate say nothing about material.
    if before.mate is None and after.mate is None:
        types += _material_types(before, played, after, material_moves)
    return Mistake(severity, win_before, win_after, tuple(types))


def _is_mated(position: Evaluated, color: chess.Color) -> bool:
    return position.mate is not None and (position.mate < 0) == (color == chess.WHITE)


def _material_types(before: Evaluated, played: str, after: Evaluated, material_moves: int) -> list[MistakeType]:
    # Both lines start from the position before the move, so a capture made by the move itself counts.
    best = _Line(before.key, before.pv)
    actual = _Line(before.key, (played, *after.pv))
    if best.change - actual.change < MATERIAL_SWING:
        return []

    lost = actual.swing("hung_piece", -1)
    missed = best.swing("missed_material", 1)
    swings = [swing for swing in (lost, missed) if swing]
    in_time = [swing for swing in swings if swing.moves <= material_moves]
    if swings and not in_time:
        slow = swings[0]
        return [MistakeType("material_later", slow.points, slow.piece, slow.square, slow.moves)]
    return in_time


class _Line:
    """Follows the material, from the side of the player to move, along a line of moves."""

    def __init__(self, key: str, moves: tuple[str, ...]) -> None:
        board = board_from_key(key)
        color = board.turn
        self.changes = [0]  # material won or lost after each half-move
        self.taken: list[tuple[str, str] | None] = [None]  # the piece and square of each capture or promotion
        for uci in moves:
            move = board.parse_uci(uci)
            captured = _captured(board, move)
            gain = PIECE_VALUES[captured] if captured else 0
            if move.promotion:
                gain += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
            self.changes.append(self.changes[-1] + (gain if board.turn == color else -gain))
            piece = captured or (chess.PAWN if move.promotion else None)
            self.taken.append((chess.piece_name(piece), chess.square_name(move.to_square)) if piece else None)
            board.push(move)
        # A line that stops during a series of captures leaves the last ones unanswered,
        # so go back to where the series began.
        while self.taken[-1]:
            self.taken.pop()
            self.changes.pop()

    @property
    def change(self) -> int:
        return self.changes[-1]

    def swing(self, name: str, sign: int) -> MistakeType | None:
        """Describe the capture after which the material stays won (sign 1) or lost (sign -1)."""
        if self.change * sign < MATERIAL_SWING:
            return None
        start = len(self.changes) - 1
        while self.changes[start - 1] * sign >= MATERIAL_SWING:
            start -= 1
        # The player makes half-moves 1, 3, 5 and the opponent 2, 4, 6.
        moves = (start + 1) // 2
        piece, square = self.taken[start]
        return MistakeType(name, self.change, piece, square, moves)


def _captured(board: chess.Board, move: chess.Move) -> chess.PieceType | None:
    if board.is_en_passant(move):
        return chess.PAWN
    return board.piece_type_at(move.to_square) if board.is_capture(move) else None
