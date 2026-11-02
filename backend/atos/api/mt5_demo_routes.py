"""Read-only projection of an optional private MT5 demo gateway."""

from __future__ import annotations

from fastapi import APIRouter, Response

from atos.api.deps import SettingsDep
from atos.services.mt5_demo import demo_snapshot
from atos.services.mt5_demo_models import DemoSnapshot

router = APIRouter(prefix="/api/v1/mt5-demo", tags=["mt5-demo"])


@router.get("/snapshot", response_model=DemoSnapshot)
def snapshot(response: Response, settings: SettingsDep) -> DemoSnapshot:
    response.headers["Cache-Control"] = "no-store"
    return demo_snapshot(settings)
