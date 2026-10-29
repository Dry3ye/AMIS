"""ATOS Journal API routes.

Journal entries are written by the backtest service when a run completes, so
these endpoints are read-only projections of persisted state.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from atos.api.deps import get_journal_store, get_run_repository
from atos.api.schemas import JournalEntryResponse, JournalSearchResponse
from atos.db.repository import RunRepository
from atos.journal.store import JournalStore

router = APIRouter(prefix="/api/v1/journal", tags=["journal"])

JournalStoreDep = Annotated[JournalStore, Depends(get_journal_store)]
RunRepoDep = Annotated[RunRepository, Depends(get_run_repository)]


@router.get("/run/{run_id}", response_model=list[JournalEntryResponse])
def get_journal_by_run(
    run_id: str, store: JournalStoreDep, repo: RunRepoDep
) -> list[JournalEntryResponse]:
    if repo.get(run_id) is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return [JournalEntryResponse(**e) for e in store.get_by_run(run_id)]


@router.get("/hypothesis/{hypothesis_id}", response_model=list[JournalEntryResponse])
def get_journal_by_hypothesis(
    hypothesis_id: str,
    store: JournalStoreDep,
) -> list[JournalEntryResponse]:
    return [JournalEntryResponse(**e) for e in store.get_by_hypothesis(hypothesis_id)]


@router.get("/search", response_model=JournalSearchResponse)
def search_journal(
    store: JournalStoreDep,
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
) -> JournalSearchResponse:
    results = store.search(q, limit=limit)
    return JournalSearchResponse(
        results=[JournalEntryResponse(**r) for r in results],
        total=len(results),
    )


@router.get("/recent", response_model=list[JournalEntryResponse])
def get_recent_journal(
    store: JournalStoreDep,
    limit: int = Query(50, ge=1, le=200),
) -> list[JournalEntryResponse]:
    return [JournalEntryResponse(**e) for e in store.list_recent(limit=limit)]
