import json

import pytest

from sebastian import cli
from sebastian.db import connect
from sebastian.lichess import LichessError


@pytest.fixture
def config(tmp_path, monkeypatch, stockfish):
    path = tmp_path / "sebastian.toml"
    path.write_text(f'player = "Sebastian"\n[engine]\npath = "{stockfish}"\nnodes = 2000\nworkers = 2\n')
    monkeypatch.setenv("SEBASTIAN_CONFIG", str(path))
    monkeypatch.setenv("LICHESS_TOKEN", "lip_x")
    return path


@pytest.fixture
def lichess(monkeypatch, make_game):
    requests = []

    def export(username, token, since):
        requests.append((username, token))
        yield make_game()
        yield make_game(id="variant1", variant="atomic")

    monkeypatch.setattr(cli, "export_games", export)
    return requests


def run(capsys, *args):
    code = cli.main(list(args))
    out, err = capsys.readouterr()
    return code, json.loads(out), err


def test_sync_fetches_and_evaluates_then_prints_only_json(config, lichess, capsys):
    code, result, _ = run(capsys, "sync")

    assert code == 0
    assert lichess == [("Sebastian", "lip_x")]
    assert result["player"] == "Sebastian"
    assert result["games"] == {"fetched": 2, "new": 2, "ongoing": 0, "analyzed": 1, "waiting": 0}
    assert result["positions_evaluated"] == 4
    assert result["engine"]["name"].startswith("Stockfish")
    assert result["engine"]["nodes"] == 2000
    assert (config.parent / "data" / "sebastian.db").exists()


def test_analyze_limits_how_many_games_are_evaluated(config, lichess, capsys):
    _, result, _ = run(capsys, "sync", "--analyze", "0")

    assert result["games"]["new"] == 2
    assert result["games"]["waiting"] == 1


def test_a_negative_limit_is_refused(config, lichess, capsys):
    with pytest.raises(SystemExit):
        cli.main(["sync", "--analyze", "-1"])


def test_a_missing_config_file_is_a_json_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SEBASTIAN_CONFIG", str(tmp_path / "none.toml"))

    code, result, _ = run(capsys, "sync")

    assert code == 1
    assert "none.toml" in result["error"]


def test_a_lichess_failure_is_a_json_error(config, monkeypatch, capsys):
    def export(*_, **__):
        raise LichessError("no luck")
        yield

    monkeypatch.setattr(cli, "export_games", export)

    code, result, _ = run(capsys, "sync")

    assert (code, result) == (1, {"error": "no luck"})


def test_an_interrupted_sync_says_the_work_is_saved(config, monkeypatch, capsys):
    def export(*_, **__):
        raise KeyboardInterrupt
        yield

    monkeypatch.setattr(cli, "export_games", export)

    code, result, _ = run(capsys, "sync")

    assert code == 130
    assert "sync again" in result["error"]


def test_sync_detects_mistakes_in_the_games_it_evaluated(config, lichess, capsys):
    run(capsys, "sync")

    conn = connect(config.parent / "data" / "sebastian.db", window_months=6)
    assert [row["type"] for row in conn.execute("SELECT type FROM mistake_types")] == ["allowed_mate"]
    conn.close()
