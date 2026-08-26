"""ATOS local configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Local-first application settings (ADR-007)."""

    repo_root: Path = _REPO_ROOT
    data_dir: Path = field(default=None)  # type: ignore[assignment]
    db_path: Path = field(default=None)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.data_dir is None:
            object.__setattr__(self, "data_dir", self.repo_root / "data")
        if self.db_path is None:
            object.__setattr__(self, "db_path", self.data_dir / "atos.db")


DEFAULT_SETTINGS = Settings()