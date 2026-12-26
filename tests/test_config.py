import pytest

from sebastian.config import ConfigError, get_token, load_config


def write(tmp_path, text):
    path = tmp_path / "sebastian.toml"
    path.write_text(text)
    return path


def test_only_the_player_is_required(tmp_path):
    config = load_config(write(tmp_path, 'player = "SomeOne"'))

    assert config.player == "SomeOne"
    assert config.window_months == 6
    assert config.engine.nodes == 1_000_000
    assert config.engine.lines == 3
    assert config.engine.workers >= 1


def test_database_path_is_relative_to_the_config_file(tmp_path):
    config = load_config(write(tmp_path, 'player = "a"\ndatabase = "x/games.db"'))

    assert config.database == tmp_path / "x" / "games.db"


def test_engine_path_with_a_slash_is_relative_to_the_config_file(tmp_path):
    config = load_config(write(tmp_path, 'player = "a"\n[engine]\npath = "engines/sf"'))

    assert config.engine.path == str(tmp_path / "engines" / "sf")


def test_bare_engine_name_is_left_for_path_lookup(tmp_path):
    config = load_config(write(tmp_path, 'player = "a"\n[engine]\npath = "stockfish"'))

    assert config.engine.path == "stockfish"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("window_months = 6", "player"),
        ('player = "a"\nplayr = "b"', "playr"),
        ('player = "a"\n[engine]\nnode = 5', "node"),
        ('player = "a"\n[engine]\nnodes = 0', "nodes"),
        ('player = "a"\nwindow_months = "6"', "window_months"),
        ('player = "a', "sebastian.toml"),
    ],
)
def test_bad_settings_are_named_in_the_error(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


def test_missing_file_says_where_it_looked(tmp_path):
    with pytest.raises(ConfigError, match="nowhere.toml"):
        load_config(tmp_path / "nowhere.toml")


def test_config_location_can_come_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SEBASTIAN_CONFIG", str(write(tmp_path, 'player = "env"')))

    assert load_config().player == "env"


def test_token_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("LICHESS_TOKEN", " lip_abc\n")
    assert get_token() == "lip_abc"


def test_missing_or_blank_token_is_none(monkeypatch):
    monkeypatch.delenv("LICHESS_TOKEN", raising=False)
    assert get_token() is None
    monkeypatch.setenv("LICHESS_TOKEN", "")
    assert get_token() is None


def test_missing_file_mentions_the_variable_that_sets_its_location(tmp_path):
    with pytest.raises(ConfigError, match="SEBASTIAN_CONFIG"):
        load_config(tmp_path / "nowhere.toml")
