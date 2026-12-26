"""Runs Stockfish as a separate process."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Self

import chess
import chess.engine


class EngineError(Exception):
    pass


@dataclass(frozen=True)
class Line:
    """One engine line. Scores are from White's side; `mate` is negative when Black mates."""

    depth: int
    cp: int | None
    mate: int | None
    pv: tuple[str, ...]


class Engine:
    def __init__(self, path: str) -> None:
        try:
            # Its own process group, so Ctrl-C reaches Python and not the engine mid-search.
            self._process = chess.engine.SimpleEngine.popen_uci(path, setpgrp=True)
            self._process.configure({"Threads": 1})
        except (OSError, chess.engine.EngineError) as error:
            raise EngineError(
                f"Could not start Stockfish at {path!r}: {error}. Install it, or set path under [engine]."
            ) from error
        self.name = self._process.id.get("name", "unknown")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._process.close()

    def evaluate(self, board: chess.Board, nodes: int, lines: int) -> list[Line]:
        expected = min(lines, board.legal_moves.count())
        if expected == 0:
            raise ValueError(f"No legal move to evaluate in {board.fen()}")
        # A new game each time clears the hash table; otherwise the result would
        # depend on which positions this process searched earlier.
        limit = chess.engine.Limit(nodes=nodes)
        try:
            with self._process.analysis(board, limit, multipv=lines, game=object()) as search:
                infos = last_exact_lines(search, expected)
        except chess.engine.EngineError as error:
            raise EngineError(f"Stockfish failed on {board.fen()}: {error}") from error
        return [_line(info) for info in infos]


def last_exact_lines(infos: Iterable[chess.engine.InfoDict], expected: int) -> list[chess.engine.InfoDict]:
    """Return the lines from the last depth the search finished.

    A search that hits its node limit partway through a depth still prints a full
    set. Some of those lines are only bounds that stop after a move or two, and
    the rest are left over from the depth before, so their scores do not compare.
    """
    best, current = None, []
    for info in infos:
        if "score" not in info or "pv" not in info:
            continue
        if info.get("multipv", 1) == 1:
            current = []
        current.append(info)
        if len(current) == expected and _is_finished_depth(current):
            best = current
    if best is None:
        raise EngineError(f"The search ended before it finished {expected} lines. Raise the node count.")
    return best


def _is_finished_depth(infos: list[chess.engine.InfoDict]) -> bool:
    exact = not any(info.get("lowerbound") or info.get("upperbound") for info in infos)
    return exact and len({info["depth"] for info in infos}) == 1


def _line(info: chess.engine.InfoDict) -> Line:
    score = info["score"].white()
    return Line(info["depth"], score.score(), score.mate(), tuple(move.uci() for move in info["pv"]))
