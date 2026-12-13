"""Operator-only, local research assistant."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Path

from atos.api.deps import DbPathDep
from atos.services import intelligence as service


def require_client(x_amis_research: Annotated[str | None, Header()] = None) -> None:
    if x_amis_research != "1":
        raise HTTPException(403, "Local research client required")


router = APIRouter(
    prefix="/api/v1/intelligence", tags=["intelligence"], dependencies=[Depends(require_client)]
)
Thread = Annotated[str, Path(pattern="^[a-zA-Z0-9_-]{1,64}$")]


@router.get("/providers")
def providers() -> list[str]:
    return service.providers()


@router.get("/threads/{thread}")
def history(thread: Thread, db_path: DbPathDep) -> list[dict[str, Any]]:
    return service.turns(db_path, thread)


@router.post("/threads/{thread}", status_code=202)
def enqueue(
    thread: Thread, question: service.Question, db_path: DbPathDep, background: BackgroundTasks
) -> dict[str, int]:
    turn = service.submit(db_path, thread, question)
    background.add_task(service.work, db_path, thread, turn, question)
    return {"id": turn}


@router.post("/threads/{thread}/{turn}/cancel")
def cancel(thread: Thread, turn: int, db_path: DbPathDep) -> dict[str, int]:
    service.cancel(db_path, thread, turn)
    return {"id": turn}
