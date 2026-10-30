"""FastAPI dependency providers.

One resolution path for settings and for everything derived from them. Tests
override ``get_settings``; nothing else in the API reads globals or imports the
CLI layer.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends

from atos.ai import ATOSAI, LMStudioConfig, create_atos_ai
from atos.config import Settings, current_settings
from atos.db.repository import DatasetRepository, RunRepository
from atos.journal.store import JournalStore
from atos.services.backtest import BacktestService


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings (the dependency-override point for tests)."""
    return current_settings()


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_db_path(settings: SettingsDep) -> Path:
    return settings.db_path


DbPathDep = Annotated[Path, Depends(get_db_path)]


def get_dataset_repository(settings: SettingsDep) -> DatasetRepository:
    return DatasetRepository(settings.db_path)


def get_run_repository(settings: SettingsDep) -> RunRepository:
    return RunRepository(settings.db_path)


def get_journal_store(settings: SettingsDep) -> JournalStore:
    return JournalStore(settings.db_path)


def get_backtest_service(settings: SettingsDep) -> BacktestService:
    return BacktestService(settings)


def get_atos_ai(
    settings: Annotated[Settings | None, Depends(get_settings)] = None,
) -> ATOSAI:
    """Construct a configured assistant; callers must close its LM clients."""
    settings = settings or get_settings()
    return create_atos_ai(
        prompts_root=settings.data_dir / "prompts",
        rag_db=settings.db_path,
        lm_config=LMStudioConfig(
            base_url=str(settings.lm_base_url),
            model=settings.lm_model,
            timeout=settings.lm_timeout,
        ),
    )


__all__ = [
    "get_settings",
    "SettingsDep",
    "get_db_path",
    "DbPathDep",
    "get_dataset_repository",
    "get_run_repository",
    "get_journal_store",
    "get_backtest_service",
    "get_atos_ai",
]
