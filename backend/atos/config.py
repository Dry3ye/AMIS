"""ATOS local-first configuration.

Settings are snapshots: constructor arguments take precedence over environment
variables, which take precedence over the repository's optional ``.env`` file.
The API caches one snapshot per process; CLI commands resolve their own.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import AnyHttpUrl, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PACKAGE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PACKAGE_DIR.parents[1]
_IN_SOURCE_TREE = (
    _REPO_ROOT / "backend" / "atos" == _PACKAGE_DIR
    and (_REPO_ROOT / "backend" / "pyproject.toml").is_file()
)
_ENV_FILE = _REPO_ROOT / ".env" if _IN_SOURCE_TREE else None


def _default_data_dir() -> Path:
    # An installed wheel has no repository data directory. Never default to
    # writing inside site-packages or a system Python installation.
    return _REPO_ROOT / "data" if _IN_SOURCE_TREE else Path.home() / ".atos" / "data"


class LoggingSettings(BaseSettings):
    """Logging-only settings, so CLI diagnostics don't require unrelated config."""

    model_config = SettingsConfigDict(
        env_prefix="ATOS_",
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class Settings(LoggingSettings):
    """Validated configuration for the API, CLI, and local AI services.

    Database precedence is explicit ``db_file`` > ``ATOS_DB_PATH`` >
    ``data_dir / atos.db``. Empty environment values are treated as unset.
    Paths beginning with ``~`` are expanded; relative paths use the process
    working directory.
    """

    repo_root: Path = _REPO_ROOT
    data_dir: Path = Field(default_factory=_default_data_dir)
    db_file: Path | None = None
    db_path_override: Path | None = Field(default=None, validation_alias="ATOS_DB_PATH")
    lm_base_url: AnyHttpUrl = AnyHttpUrl("http://localhost:1234/v1")
    lm_model: str = Field(default="local-model", min_length=1, max_length=256)
    lm_timeout: float = Field(default=60.0, ge=0.1, le=600.0, allow_inf_nan=False)
    lm_health_timeout: float = Field(default=0.5, ge=0.1, le=5.0, allow_inf_nan=False)
    mt5_demo_gateway_url: AnyHttpUrl | None = None
    mt5_demo_gateway_token_file: Path | None = None

    @field_validator(
        "repo_root",
        "data_dir",
        "db_file",
        "db_path_override",
        "mt5_demo_gateway_token_file",
        mode="before",
    )
    @classmethod
    def expand_path(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("Path must not be blank")
        if isinstance(value, (str, Path)):
            try:
                return Path(value).expanduser()
            except RuntimeError as exc:
                raise ValueError("Could not expand path home directory") from exc
        return value

    @field_validator("lm_base_url")
    @classmethod
    def validate_lm_base_url(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.username is not None or value.password is not None:
            raise ValueError("LM Studio URL must not contain credentials")
        if value.query is not None or value.fragment is not None:
            raise ValueError("LM Studio URL must not contain a query or fragment")
        return value

    @field_validator("mt5_demo_gateway_url")
    @classmethod
    def validate_mt5_demo_gateway_url(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        # The unauthenticated ATOS API may proxy only to its private local
        # bridge, never to an arbitrary URL supplied in configuration.
        if value is not None and (
            value.scheme != "http"
            or value.host != "127.0.0.1"
            or value.username is not None
            or value.password is not None
            or value.path not in (None, "", "/")
            or value.query is not None
            or value.fragment is not None
        ):
            raise ValueError("MT5 demo gateway URL must be an HTTP 127.0.0.1 origin")
        return value

    @field_validator("lm_model")
    @classmethod
    def validate_lm_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("LM Studio model must not be empty")
        return value

    @property
    def db_path(self) -> Path:
        """Resolved SQLite database path, using the captured settings snapshot."""
        return self.db_file or self.db_path_override or self.data_dir / "atos.db"


def current_settings() -> Settings:
    """Resolve a fresh snapshot from the current environment."""
    return Settings()


@lru_cache(maxsize=1)
def _legacy_default_settings() -> Settings:
    return current_settings()


if TYPE_CHECKING:
    DEFAULT_SETTINGS: Settings


def __getattr__(name: str) -> Settings:
    # Preserve the old import without reading a developer's .env as a side
    # effect of merely importing this module.
    if name == "DEFAULT_SETTINGS":
        return _legacy_default_settings()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["LoggingSettings", "Settings", "current_settings", "DEFAULT_SETTINGS"]
