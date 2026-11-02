"""Server-side proxy for the optional, loopback-only demo gateway."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
from pydantic import ValidationError

from atos.config import Settings
from atos.services.mt5_demo_models import DemoSnapshot, Reason

_MAX_RESPONSE_BYTES = 256 * 1024
_TOKEN = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)


def _failure(reason: Reason, *, configured: bool = True) -> DemoSnapshot:
    return DemoSnapshot(status="unavailable" if configured else "not_configured", reason=reason)


def _read_token(path: Path) -> str:
    if not path.is_file():
        raise ValueError("Gateway token unavailable")
    with path.open("rb") as file:
        raw = file.read(129)
    if len(raw) > 128:
        raise ValueError("Gateway token unavailable")
    try:
        token = raw.decode("ascii").rstrip("\r\n")
    except UnicodeDecodeError as exc:
        raise ValueError("Gateway token unavailable") from exc
    if not _TOKEN.fullmatch(token):
        raise ValueError("Gateway token unavailable")
    return token


def demo_snapshot(
    settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> DemoSnapshot:
    """Return safe failure states rather than leaking gateway errors or input.

    Network access is constrained by Settings to a literal IPv4 loopback
    origin. No browser receives the token, and environment HTTP proxies and
    redirects are deliberately disabled.
    """
    if settings.mt5_demo_gateway_url is None or settings.mt5_demo_gateway_token_file is None:
        return _failure("not_configured", configured=False)
    try:
        token = _read_token(settings.mt5_demo_gateway_token_file)
    except (OSError, ValueError):
        return _failure("gateway_credentials_unavailable")

    url = f"{str(settings.mt5_demo_gateway_url).rstrip('/')}/v1/snapshot"
    try:
        with (
            httpx.Client(
                transport=transport,
                timeout=httpx.Timeout(8.0, connect=1.0),
                follow_redirects=False,
                trust_env=False,
            ) as client,
            client.stream(
                "GET",
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                },
            ) as response,
        ):
            if response.status_code in (401, 403):
                return _failure("gateway_auth_failed")
            if response.status_code != 200:
                return _failure("gateway_invalid_response")
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            encoding = response.headers.get("content-encoding", "identity").strip().lower()
            if content_type != "application/json" or encoding not in ("", "identity"):
                return _failure("gateway_invalid_response")
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=8192):
                body.extend(chunk)
                if len(body) > _MAX_RESPONSE_BYTES:
                    return _failure("gateway_invalid_response")
            snapshot = DemoSnapshot.model_validate_json(body)
            if snapshot.status == "not_configured":
                return _failure("gateway_invalid_response")
            return snapshot
    except httpx.HTTPError:
        return _failure("gateway_unreachable")
    except (ValidationError, ValueError):
        return _failure("gateway_invalid_response")
