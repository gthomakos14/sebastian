"""Settings from sebastian.toml, and the Lichess token."""

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_CONFIG = Path("sebastian.toml")


class ConfigError(Exception):
    pass


def _default_workers() -> int:
    # Hyperthreads add little to a search, so leave them for everything else.
    return max(1, (os.cpu_count() or 2) // 2)


@dataclass(frozen=True)
class EngineConfig:
    path: str = "stockfish"
    nodes: int = 1_000_000
    lines: int = 3
    workers: int = 0  # 0 picks half the logical CPUs


@dataclass(frozen=True)
class Config:
    player: str
    database: Path = Path("data/sebastian.db")
    window_months: int = 6
    material_moves: int = 3
    engine: EngineConfig = EngineConfig()


def _config_path() -> Path:
    return Path(os.environ.get("SEBASTIAN_CONFIG") or DEFAULT_CONFIG).absolute()


def load_config(path: Path | None = None) -> Config:
    path = path or _config_path()
    try:
        data = tomllib.loads(path.read_text())
    except FileNotFoundError:
        raise ConfigError(
            f"No config file at {path}. Copy sebastian.example.toml there and set your Lichess username, "
            "or set SEBASTIAN_CONFIG to the file's full path."
        ) from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None

    engine = data.pop("engine", {})
    if not isinstance(engine, dict):
        raise ConfigError("engine must be a [engine] section")
    _check(data, Config, {"player": str, "database": str, "window_months": int, "material_moves": int})
    _check(engine, EngineConfig, {"path": str, "nodes": int, "lines": int, "workers": int})
    if not data.get("player"):
        raise ConfigError(f"player is not set in {path}: it is your Lichess username")

    if "/" in engine.get("path", ""):
        engine["path"] = str(path.parent / Path(engine["path"]).expanduser())
    engine["workers"] = engine.get("workers") or _default_workers()
    data["database"] = path.parent / Path(data.get("database", Config.database)).expanduser()
    return Config(**data, engine=EngineConfig(**engine))


def _check(values: dict, cls: type, types: dict[str, type]) -> None:
    for name, value in values.items():
        if name not in types:
            known = ", ".join(f.name for f in fields(cls))
            raise ConfigError(f"Unknown setting {name!r}. Known settings: {known}")
        if type(value) is not types[name]:
            raise ConfigError(f"{name} must be {'text' if types[name] is str else 'a whole number'}")
        if types[name] is int and value < (0 if name == "workers" else 1):
            raise ConfigError(f"{name} must be at least 1")


def get_token() -> str | None:
    """The only place the token is read, so its source can change later.

    An environment variable wins over the .env file next to sebastian.toml.
    """
    token = os.environ.get("LICHESS_TOKEN") or dotenv_values(_config_path().parent / ".env").get("LICHESS_TOKEN")
    return (token or "").strip() or None
