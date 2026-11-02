"""Shared pytest fixtures.

Tests must never touch the developer's real database or the source tree.
Every fixture here points ATOS at ``tmp_path``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from atos.api.deps import get_settings
from atos.config import LoggingSettings, Settings
from atos.db.migrate import migrate
from atos.main import app
from atos.services.health import LMStudioHealth
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not load a developer's .env or inherit live ATOS settings."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setitem(LoggingSettings.model_config, "env_file", None)
    for name in list(os.environ):
        if name.upper().startswith("ATOS_"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """An isolated, migrated SQLite database."""
    path = tmp_path / "atos.db"
    migrate(path)
    return path


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, db_file=tmp_path / "atos.db")


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch):
    """API client bound to an isolated database (no repo pollution)."""
    monkeypatch.setenv("ATOS_DB_PATH", str(settings.db_path))
    # The standard test client never probes a developer's running LM Studio.
    monkeypatch.setattr(
        "atos.services.health.check_lm_studio",
        lambda current: LMStudioHealth("unavailable", current.lm_model),
    )
    get_settings.cache_clear()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_settings.cache_clear()
