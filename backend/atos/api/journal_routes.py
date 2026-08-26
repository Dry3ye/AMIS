"""ATOS Journal API routes (Phase 10)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pathlib import Path

from atos.api.schemas import JournalSearchRequest, JournalSearchResponse, JournalEntryResponse
from atos.config import Settings
from atos.journal.store import JournalStore, build_trade_entries_from_fills, build_run_entry_from_metrics
from atos.db.repository import RunRepository
from atos.db.migrate import migrate
from atos.research.metrics import compute_metrics
from atos.ai import ATOSAI, create_atos_ai

router = APIRouter(prefix="/api/v1/journal", tags=["journal"])

_journal_store: JournalStore | None = None
_atos_ai: ATOSAI | None = None


def get_journal_store(settings: Settings = Depends(lambda: __import__("atos.cli", fromlist=["DEFAULT_SETTINGS"]).DEFAULT_SETTINGS)) -> JournalStore:
    global _journal_store
    if _journal_store is None:
        _journal_store = JournalStore(settings.db_path)
    return _journal_store


def get_atos_ai() -> ATOSAI:
    global _atos_ai
    if _atos_ai is None:
        _atos_ai = create_atos_ai()
    return _atos_ai


@router.get("/run/{run_id}", response_model=list[JournalEntryResponse])
async def get_journal_by_run(
    run_id: str,
    store: JournalStore = Depends(get_journal_store),
    db_path: Path = Depends(lambda: __import__("atos.cli", fromlist=["DEFAULT_SETTINGS"]).DEFAULT_SETTINGS.db_path),
) -> list[JournalEntryResponse]:
    migrate(str(db_path))
    # Check if run exists
    run_repo = RunRepository(str(db_path))
    run = run_repo.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")

    entries = store.get_by_run(run_id)
    # If no journal entries exist yet, build them from fills
    if not entries and run["status"] == "completed":
        # Get fills from run metadata (would need to be stored)
        # For now, return empty - entries are created on run completion
        pass
    return [JournalEntryResponse(**e) for e in entries]


@router.get("/hypothesis/{hypothesis_id}", response_model=list[JournalEntryResponse])
async def get_journal_by_hypothesis(
    hypothesis_id: str,
    store: JournalStore = Depends(get_journal_store),
) -> list[JournalEntryResponse]:
    entries = store.get_by_hypothesis(hypothesis_id)
    return [JournalEntryResponse(**e) for e in entries]


@router.get("/search", response_model=JournalSearchResponse)
async def search_journal(
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    store: JournalStore = Depends(get_journal_store),
) -> JournalSearchResponse:
    results = store.search(q, limit=limit)
    return JournalSearchResponse(results=[JournalEntryResponse(**r) for r in results], total=len(results))


@router.get("/recent", response_model=list[JournalEntryResponse])
async def get_recent_journal(
    limit: int = Query(50, ge=1, le=200),
    store: JournalStore = Depends(get_journal_store),
) -> list[JournalEntryResponse]:
    entries = store.list_recent(limit=limit)
    return [JournalEntryResponse(**e) for e in entries]


@router.post("/run/{run_id}/generate")
async def generate_journal_for_run(
    run_id: str,
    ai: ATOSAI = Depends(get_atos_ai),
    store: JournalStore = Depends(get_journal_store),
    db_path: Path = Depends(lambda: __import__("atos.cli", fromlist=["DEFAULT_SETTINGS"]).DEFAULT_SETTINGS.db_path),
) -> dict[str, Any]:
    """Generate AI-powered journal entries for a completed run."""
    migrate(str(db_path))
    run_repo = RunRepository(str(db_path))
    run = run_repo.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")

    if run["status"] != "completed":
        raise HTTPException(status_code=400, detail=f"Run not completed: {run['status']}")

    # For now, we'd need to re-run to get fills, or store them in run metadata
    # This is a placeholder for the full implementation
    return {
        "run_id": run_id,
        "message": "Journal generation requires fills from backtest replay. Not yet implemented.",
    }


from typing import Any