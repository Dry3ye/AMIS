"""Configuration precedence and validation without touching a real .env file."""

from __future__ import annotations

from pathlib import Path

import pytest
from atos.api.deps import get_settings
from atos.config import Settings
from pydantic import ValidationError


def test_defaults_and_database_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATOS_DATA_DIR", str(tmp_path / "data"))
    settings = Settings(_env_file=None)
    assert settings.db_path == tmp_path / "data" / "atos.db"

    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "env.db"))
    settings = Settings(_env_file=None)
    assert settings.db_path == tmp_path / "env.db"
    assert Settings(_env_file=None, db_file=tmp_path / "explicit.db").db_path == (
        tmp_path / "explicit.db"
    )


def test_dotenv_environment_and_constructor_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ATOS_DATA_DIR=/from/dotenv\n"
        "ATOS_DB_PATH=/from/dotenv.db\n"
        "ATOS_LM_BASE_URL=http://localhost:5555/v1\n"
        "ATOS_LM_MODEL=dotenv-model\n"
        "AN_UNRELATED_VARIABLE=ignored\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "from-env.db"))
    monkeypatch.setenv("ATOS_LM_MODEL", "  from-env  ")
    settings = Settings(_env_file=env_file)
    assert settings.data_dir == Path("/from/dotenv")
    assert settings.db_path == tmp_path / "from-env.db"
    assert str(settings.lm_base_url) == "http://localhost:5555/v1"
    assert settings.lm_model == "from-env"
    assert Settings(_env_file=env_file, db_file=tmp_path / "from-argument.db").db_path == (
        tmp_path / "from-argument.db"
    )


def test_configured_dotenv_is_read_regardless_of_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / "project" / ".env"
    env_file.parent.mkdir()
    env_file.write_text("ATOS_LM_MODEL=from-file\n", encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    monkeypatch.chdir(elsewhere)
    assert Settings().lm_model == "from-file"


def test_empty_env_values_are_unset_and_paths_expand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("ATOS_DATA_DIR", "~/atos data")
    monkeypatch.setenv("ATOS_DB_PATH", "")
    settings = Settings(_env_file=None)
    assert settings.data_dir == tmp_path / "atos data"
    assert settings.db_path == tmp_path / "atos data" / "atos.db"


def test_settings_snapshot_does_not_change_with_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "first.db"))
    settings = Settings(_env_file=None)
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "second.db"))
    assert settings.db_path == tmp_path / "first.db"
    assert Settings(_env_file=None).db_path == tmp_path / "second.db"
    with pytest.raises(ValidationError):
        settings.data_dir = tmp_path  # type: ignore[misc]


def test_legacy_default_settings_import_is_lazy_and_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atos import config

    config._legacy_default_settings.cache_clear()
    try:
        monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "first.db"))
        from atos.config import DEFAULT_SETTINGS

        monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "second.db"))
        assert DEFAULT_SETTINGS.db_path == tmp_path / "first.db"
        assert config.DEFAULT_SETTINGS is DEFAULT_SETTINGS
    finally:
        config._legacy_default_settings.cache_clear()


def test_get_settings_is_cached_until_cleared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "first.db"))
    get_settings.cache_clear()
    try:
        first = get_settings()
        monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "second.db"))
        assert get_settings() is first
        assert get_settings().db_path == tmp_path / "first.db"
        get_settings.cache_clear()
        assert get_settings().db_path == tmp_path / "second.db"
    finally:
        get_settings.cache_clear()


def test_wheel_default_data_directory_is_outside_site_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atos.config._IN_SOURCE_TREE", False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert Settings(_env_file=None).data_dir == tmp_path / ".atos" / "data"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://localhost:1234/v1",
        "http://user:password@localhost:1234/v1",
        "http://localhost:1234/v1?token=secret",
        "http://localhost:1234/v1#fragment",
        "not-a-url",
    ],
)
def test_invalid_lm_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, lm_base_url=url)  # type: ignore[arg-type]


def test_invalid_lm_url_does_not_print_credentials_in_validation_error() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, lm_base_url="http://user:secret@localhost:1234/v1")  # type: ignore[arg-type]
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("invalid", [42, [], {}, "", "   ", "~this-user-should-not-exist/atos"])
def test_invalid_path_types_use_validation_error(invalid: object) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_dir=invalid)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lm_model": "   "},
        {"lm_timeout": 0},
        {"lm_timeout": float("inf")},
        {"lm_health_timeout": -1},
        {"lm_health_timeout": 10},
    ],
)
def test_invalid_lm_settings_are_rejected(kwargs: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **kwargs)
