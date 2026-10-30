"""ATOS local configuration.

Settings are resolved once per process and injected through FastAPI
dependencies (see ``atos.api.deps``). Nothing in the application reads
environment variables directly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_path(name: str) -> Path | None:
    raw = os.environ.get(name)
    return Path(raw).expanduser() if raw else None


def _default_data_dir() -> Path:
    return _env_path("ATOS_DATA_DIR") or _REPO_ROOT / "data"


@dataclass(frozen=True)
class Settings:
    """Local-first application settings (ADR-007).

    Precedence for the database location:
    explicit ``db_file`` > ``ATOS_DB_PATH`` env var > ``data_dir / atos.db``.
    """

    repo_root: Path = _REPO_ROOT
    data_dir: Path = field(default_factory=_default_data_dir)
    db_file: Path | None = None

    @property
    def db_path(self) -> Path:
        """Resolved path of the SQLite database file."""
        return self.db_file or _env_path("ATOS_DB_PATH") or self.data_dir / "atos.db"


def current_settings() -> Settings:
    """Settings resolved from the current environment."""
    return Settings()


DEFAULT_SETTINGS = Settings()
