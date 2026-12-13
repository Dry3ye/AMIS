"""Resumable local acquisition. Only a reviewed revision can become a dataset."""

from threading import Lock
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import Field

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.data.dukascopy import SYMBOLS, Window, step
from atos.errors import ConflictError
from atos.services.imports import ImportService

router = APIRouter(prefix="/api/v1/history", dependencies=[Depends(require_client)])
_lock = Lock()


class Commit(Window):
    revision: str = Field(pattern="^[0-9a-f]{64}$")


def process(window: Window, db: DbPathDep) -> dict[str, Any]:
    if not _lock.acquire(blocking=False):
        raise ConflictError("Another history operation is active. Retry to resume.")
    try:
        result = step(db, window, allow_fetch=not isinstance(window, Commit))
        if not result["ready"]:
            return result
        content = result.pop("data")
        name = result["dataset_id"]
        service = ImportService(db)
        if isinstance(window, Commit):
            if window.revision != result["revision"]:
                raise ConflictError("Revision changed. Review a fresh preview.")
            return service.import_csv(
                content,
                dataset_id=name,
                filename=name + ".csv",
                instrument_id=window.instrument,
                timeframe="5m",
                acknowledge_naive_utc=False,
                history_symbol=SYMBOLS[window.instrument],
            ).to_dict()
        preview = service.preview(
            content,
            filename=name + ".csv",
            instrument_id=window.instrument,
            timeframe="5m",
            acknowledge_naive_utc=False,
        )
        return {**result, "validation": preview.validation, "checksum": preview.checksum}
    finally:
        _lock.release()


@router.post("/step")
def advance(window: Window, db_path: DbPathDep) -> dict[str, Any]:
    return process(window, db_path)


@router.post("/import", status_code=201)
def commit(window: Commit, db_path: DbPathDep) -> dict[str, Any]:
    return process(window, db_path)


@router.get("/audit")
def audit(dataset_id: str, db_path: DbPathDep) -> dict[str, Any]:
    """Calendar-independent checks. A missing weekday may be a holiday."""
    from datetime import datetime, timedelta

    from atos.db.connection import managed_connection
    from atos.errors import NotFoundError

    with managed_connection(db_path) as conn:
        rows = conn.execute(
            """SELECT occurred_at, open, high, low, close FROM market_bars
        WHERE dataset_id=? ORDER BY occurred_at""",
            (dataset_id,),
        ).fetchall()
    if not rows:
        raise NotFoundError("Dataset has no market bars")
    days = set()
    flats = longest = run = saturday = 0
    previous = None
    for raw, o, h, low, c in rows:
        ts = datetime.fromisoformat(raw)
        days.add(ts.date())
        saturday += int(ts.weekday() == 5)
        if o == h == low == c:
            flats += 1
            run = run + 1 if previous and ts - previous == timedelta(minutes=5) else 1
            longest = max(longest, run)
        else:
            run = 0
        previous = ts
    missing = []
    day = min(days)
    last = max(days)
    while day < last:
        if day.weekday() < 5 and day not in days:
            missing.append(day.isoformat())
        day += timedelta(days=1)
    return {
        "rows": len(rows),
        "flat": flats,
        "longest": longest,
        "saturday": saturday,
        "empty_weekdays": missing,
    }
