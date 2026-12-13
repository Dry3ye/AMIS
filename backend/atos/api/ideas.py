"""User-controlled media intake. No database writes or strategy execution."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from atos.api.intelligence import require_client
from atos.errors import ValidationError
from atos.services import ideas
from atos.services.intelligence import providers

router = APIRouter(prefix="/api/v1/ideas", dependencies=[Depends(require_client)])


class Source(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@router.get("/options")
def options() -> dict[str, object]:
    import os
    from importlib.util import find_spec

    return {
        "providers": [s for s in providers() if s != "offline"],
        "links": find_spec("yt_dlp") is not None,
        "audio": bool(os.getenv("OPENAI_API_KEY")),
    }


@router.post("/source")
def source(body: Source) -> Response:
    mime, content = ideas.source(body.url)
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/transcribe")
async def audio(
    request: Request,
    ext: Literal["mp4", "mp3", "webm", "wav", "m4a"],
    x_cloud_consent: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    if x_cloud_consent != "1":
        raise ValidationError("Consent required")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > ideas.LIMIT:
            raise ValidationError("Clip exceeds 24 MB")
        data.extend(chunk)
    if not data:
        raise ValidationError("Select a clip with sound")
    text = await run_in_threadpool(ideas.transcribe, bytes(data), ext, True)
    return {"text": text}


@router.post("/draft")
def draft(body: ideas.Idea) -> ideas.Draft:
    return ideas.draft(body)
