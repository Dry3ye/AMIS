"""Guard tests ensuring normal tests never mutate repository data."""

from __future__ import annotations

from atos.config import Settings


def test_settings_honour_db_path_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "env.db"))
    assert Settings().db_path == tmp_path / "env.db"


def test_settings_default_to_data_dir(tmp_path):
    settings = Settings(data_dir=tmp_path)
    assert settings.db_path == tmp_path / "atos.db"


def test_client_fixture_is_bound_to_tmp_path(client, tmp_path):
    """The API test client must never resolve to the repository database."""
    database = client.get("/api/v1/health").json()["database"]
    assert database.startswith(str(tmp_path))
