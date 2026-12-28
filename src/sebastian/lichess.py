"""Downloads a player's games from Lichess."""

from collections.abc import Iterator
from datetime import datetime

import berserk
from requests import RequestException

LICHESS_URL = "https://lichess.org"


class LichessError(Exception):
    pass


def export_games(username: str, token: str | None, since: int, base_url: str = LICHESS_URL) -> Iterator[dict]:
    """Yield games created since a time in milliseconds, oldest first.

    Unfinished games are included so the caller can come back for them.
    """
    session = berserk.TokenSession(token) if token else None
    client = berserk.Client(session, base_url=base_url)
    try:
        for game in client.games.export_by_player(
            username, since=since, sort="dateAsc", clocks=True, opening=True, ongoing=True, evals=False
        ):
            yield {name: _to_ms(value) if isinstance(value, datetime) else value for name, value in game.items()}
    except berserk.exceptions.ResponseError as error:
        raise LichessError(_explain(error, username, token)) from error
    except (berserk.exceptions.ApiError, RequestException) as error:
        raise LichessError(f"The connection to Lichess failed: {error}. Run sync again to continue.") from error


def _to_ms(time: datetime) -> int:
    return round(time.timestamp() * 1000)


def _explain(error: berserk.exceptions.ResponseError, username: str, token: str | None) -> str:
    match error.status_code:
        case 401:
            return "Lichess rejected the token in LICHESS_TOKEN. Check that it is complete and has not been revoked."
        case 404 if token is None:
            return (
                f"Lichess would not export games for {username!r} without a token. "
                "Set LICHESS_TOKEN in .env, next to sebastian.toml, to a personal token with no scopes."
            )
        case 404:
            return f"Lichess has no games to export for {username!r}. Check the player setting."
        case 429:
            return "Lichess is limiting requests. Wait a minute, then run sync again."
    return f"Lichess returned an error: {error}"
