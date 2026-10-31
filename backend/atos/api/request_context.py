"""Request IDs and privacy-conscious HTTP completion events."""

from __future__ import annotations

import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from atos.observability import request_id_context

logger = logging.getLogger(__name__)
_METHODS = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"}
)


class RequestContextMiddleware:
    """Set a fresh request ID outside the entire FastAPI error stack.

    Client-provided IDs are deliberately ignored: these IDs identify requests
    on this server, not authenticated users or externally trusted traces.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        token = request_id_context.set(request_id)
        scope.setdefault("state", {})["request_id"] = request_id
        started = perf_counter()
        status_code: int | None = None
        error_type: str | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except BaseException as exc:
            error_type = type(exc).__name__
            raise
        finally:
            # Use only a router-defined template; never log a raw URL, query,
            # request body, client address, or arbitrary request headers.
            route = getattr(scope.get("route"), "path", None)
            method = scope.get("method")
            fields = {
                "method": method if isinstance(method, str) and method in _METHODS else "OTHER",
                "route": route if isinstance(route, str) else "<unmatched>",
                "status_code": status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 3),
                "error_type": error_type,
            }
            try:
                logger.info("http.request", extra=fields)
            finally:
                request_id_context.reset(token)


class AtosApplication(FastAPI):
    """FastAPI app with correlation outside Starlette's server-error handler."""

    def build_middleware_stack(self) -> ASGIApp:
        return RequestContextMiddleware(super().build_middleware_stack())
