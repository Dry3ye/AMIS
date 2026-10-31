"""Private, read-only MT5 demo gateway, also usable as a standalone script.

The Windows MetaTrader5 package is imported only by the container's ``serve``
command. The snapshot logic accepts an injected MT5 object so the safety gates
can be tested without a terminal, credentials, or a broker connection.
"""

from __future__ import annotations

import argparse
import hmac
import json
import math
import os
import re
import socket
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Literal

MAX_SYMBOLS = 12
MAX_POSITIONS = 100
_SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._#-]{0,31}\Z", re.ASCII)
_CURRENCY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,11}\Z", re.ASCII)
_TOKEN = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)

Status = Literal["connected", "blocked", "unavailable"]


def empty_snapshot(status: Status, reason: str) -> dict[str, Any]:
    """A failure never contains account, quote, position, or timestamp data."""
    return {
        "status": status,
        "reason": reason,
        "captured_at": None,
        "account": None,
        "quotes": [],
        "positions": [],
    }


def _secret(directory: Path, name: str, max_bytes: int = 256) -> str:
    # Read a bounded amount. Secret contents are never included in exceptions.
    with (directory / name).open("rb") as file:
        raw = file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("Invalid secret")
    try:
        value = raw.decode("ascii").rstrip("\r\n")
    except UnicodeDecodeError as exc:
        raise ValueError("Invalid secret") from exc
    if not value or any(ord(char) < 32 or ord(char) > 126 for char in value):
        raise ValueError("Invalid secret")
    return value


def _login(value: str) -> int:
    if not re.fullmatch(r"[0-9]{1,19}", value, re.ASCII):
        raise ValueError("Invalid login")
    login = int(value)
    if not 0 < login <= 2**63 - 1:
        raise ValueError("Invalid login")
    return login


def _server(value: str) -> str:
    if not 1 <= len(value) <= 128 or value != value.strip():
        raise ValueError("Invalid server")
    if any(ord(char) < 32 or ord(char) > 126 for char in value):
        raise ValueError("Invalid server")
    return value


def _password(value: str) -> str:
    # Do not allow whitespace, control characters, or INI line injection.
    if not 1 <= len(value) <= 128 or any(ord(char) < 33 or ord(char) > 126 for char in value):
        raise ValueError("Invalid password")
    return value


def _token(value: str) -> str:
    if not _TOKEN.fullmatch(value):
        raise ValueError("Invalid gateway token")
    return value


def parse_symbols(value: str) -> tuple[str, ...]:
    symbols = tuple(part.strip() for part in value.split(","))
    if not 1 <= len(symbols) <= MAX_SYMBOLS or len(set(symbols)) != len(symbols):
        raise ValueError("Invalid symbols")
    if any(not _SYMBOL.fullmatch(symbol) for symbol in symbols):
        raise ValueError("Invalid symbols")
    return symbols


def write_terminal_config(secret_dir: Path, destination: Path) -> None:
    """Write a fresh terminal config, intended for a container tmpfs only."""
    login = _login(_secret(secret_dir, "demo_login"))
    server = _server(_secret(secret_dir, "demo_server"))
    password = _password(_secret(secret_dir, "investor_password"))
    # Validate all inputs before creating the file; exclusive creation prevents
    # following a pre-existing symlink and avoids reusing a stale config.
    content = (
        "[Common]\n"
        f"Login={login}\n"
        f"Server={server}\n"
        f"Password={password}\n"
        "KeepPrivate=0\n"
        "NewsEnable=0\n"
        "[Experts]\n"
        "Enabled=0\n"
        "AllowLiveTrading=0\n"
        "AllowDllImport=0\n"
    )
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as file:
        file.write(content)


def _number(value: Any, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Invalid data")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Invalid data") from exc
    if not math.isfinite(result) or (minimum is not None and result < minimum):
        raise ValueError("Invalid data")
    return result


def _time(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def _digits(info: Any) -> int | None:
    value = getattr(info, "digits", None)
    return value if type(value) is int and 0 <= value <= 8 else None


class DemoGateway:
    """Read a bounded snapshot only between two successful safety checks."""

    def __init__(
        self,
        mt5: Any,
        terminal_path: str,
        expected_login: int,
        expected_server: str,
        symbols: tuple[str, ...],
    ) -> None:
        self._mt5 = mt5
        self._terminal_path = terminal_path
        self._expected_login = expected_login
        self._expected_server = expected_server
        self._symbols = symbols
        # The MT5 Python connection is process-global; serialize snapshots.
        self._lock = threading.Lock()

    def _verify(self, account: Any, terminal: Any) -> tuple[Status, str] | None:
        if terminal is None:
            return "unavailable", "terminal_unavailable"
        if getattr(terminal, "connected", None) is not True:
            return "unavailable", "terminal_disconnected"
        if account is None:
            return "unavailable", "account_unavailable"
        if (
            type(getattr(account, "login", None)) is not int
            or account.login != self._expected_login
            or getattr(account, "server", None) != self._expected_server
        ):
            return "blocked", "account_mismatch"
        demo = getattr(self._mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        mode = getattr(account, "trade_mode", None)
        if type(demo) is not int or demo != 0 or type(mode) is not int or mode != demo:
            return "blocked", "account_not_demo"
        # False can also mean other broker restrictions: it does not prove
        # investor-password authentication. The operator must provide one.
        if getattr(account, "trade_allowed", None) is not False:
            return "blocked", "account_trading_enabled"
        if getattr(terminal, "trade_allowed", None) is not False:
            return "blocked", "terminal_trading_enabled"
        if getattr(terminal, "tradeapi_disabled", None) is not True:
            return "blocked", "external_api_trading_enabled"
        if getattr(terminal, "dlls_allowed", None) is not False:
            return "blocked", "dll_import_enabled"
        return None

    def _quotes(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for symbol in self._symbols:
            quote: dict[str, Any] = {
                "symbol": symbol,
                "bid": None,
                "ask": None,
                "digits": None,
                "time": None,
            }
            # Selecting a Market Watch symbol changes terminal display state;
            # it is not an order. Only configured, validated symbols are used.
            if self._mt5.symbol_select(symbol, True):
                info = self._mt5.symbol_info(symbol)
                quote["digits"] = _digits(info)
                tick = self._mt5.symbol_info_tick(symbol)
                if tick is not None:
                    bid = _number(getattr(tick, "bid", None), minimum=0)
                    ask = _number(getattr(tick, "ask", None), minimum=0)
                    if bid > 0 and ask > 0:
                        quote.update(bid=bid, ask=ask, time=_time(getattr(tick, "time", None)))
            result.append(quote)
        return result

    def _positions(self) -> list[dict[str, Any]] | None:
        # Avoid requesting an already-oversized account. Still check the
        # returned length because positions can change between these calls.
        total = self._mt5.positions_total()
        if type(total) is not int or total < 0:
            return None
        if total > MAX_POSITIONS:
            raise OverflowError("Position limit")
        positions = self._mt5.positions_get()
        if positions is None:
            return None
        if len(positions) > MAX_POSITIONS:
            raise OverflowError("Position limit")
        result = []
        for position in positions:
            symbol = getattr(position, "symbol", None)
            ticket = getattr(position, "ticket", None)
            kind = getattr(position, "type", None)
            if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
                raise ValueError("Invalid data")
            if type(ticket) is not int or not 0 < ticket <= 2**64 - 1:
                raise ValueError("Invalid data")
            if type(kind) is not int or kind not in (0, 1):
                raise ValueError("Invalid data")
            volume = _number(getattr(position, "volume", None), minimum=0)
            if volume == 0:
                raise ValueError("Invalid data")
            result.append(
                {
                    # JavaScript cannot exactly represent all MT5 64-bit tickets.
                    "ticket": str(ticket),
                    "symbol": symbol,
                    "side": "buy" if kind == 0 else "sell",
                    "volume": volume,
                    "open_price": _number(getattr(position, "price_open", None), minimum=0),
                    "current_price": _number(getattr(position, "price_current", None), minimum=0),
                    "profit": _number(getattr(position, "profit", None)),
                    "digits": _digits(self._mt5.symbol_info(symbol)),
                    "opened_at": _time(getattr(position, "time", None)),
                }
            )
        return result

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            initialized = False
            try:
                if not self._mt5.initialize(self._terminal_path, timeout=5000, portable=True):
                    return empty_snapshot("unavailable", "terminal_unavailable")
                initialized = True
                account = self._mt5.account_info()
                terminal = self._mt5.terminal_info()
                failure = self._verify(account, terminal)
                if failure:
                    return empty_snapshot(*failure)

                quotes = self._quotes()
                positions = self._positions()
                if positions is None:
                    return empty_snapshot("unavailable", "positions_unavailable")

                # Do not release any of the collected data if the account,
                # connectivity, or permissions changed while reading it.
                account = self._mt5.account_info()
                terminal = self._mt5.terminal_info()
                failure = self._verify(account, terminal)
                if failure:
                    return empty_snapshot(*failure)
                currency = getattr(account, "currency", None)
                if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
                    raise ValueError("Invalid data")
                login = str(self._expected_login)
                return {
                    "status": "connected",
                    "reason": "ready",
                    "captured_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "account": {
                        "mode": "demo",
                        "login_suffix": login[-3:] if len(login) > 4 else None,
                        "currency": currency,
                        "balance": _number(getattr(account, "balance", None)),
                        "equity": _number(getattr(account, "equity", None)),
                        "profit": _number(getattr(account, "profit", None)),
                        "account_trading_allowed": False,
                        "terminal_trading_allowed": False,
                        "external_api_trading_disabled": True,
                        "dll_import_allowed": False,
                    },
                    "quotes": quotes,
                    "positions": positions,
                }
            except OverflowError:
                return empty_snapshot("unavailable", "position_limit_exceeded")
            except (TypeError, ValueError):
                return empty_snapshot("unavailable", "invalid_terminal_data")
            except Exception:
                # MT5/Wine errors can contain private data. Never expose or log
                # their messages or tracebacks from this boundary.
                return empty_snapshot("unavailable", "terminal_error")
            finally:
                if initialized:
                    try:
                        self._mt5.shutdown()
                    except Exception:
                        pass


class GatewayServer(HTTPServer):
    """Single-request server with no request/exception logging."""

    def __init__(self, address: tuple[str, int], gateway: DemoGateway, token: str) -> None:
        self.gateway = gateway
        self.token = _token(token)
        super().__init__(address, GatewayHandler)

    def get_request(self) -> tuple[socket.socket, Any]:
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address

    def handle_error(self, request: Any, client_address: Any) -> None:
        # HTTPServer's default prints arbitrary request exception tracebacks.
        return


class GatewayHandler(BaseHTTPRequestHandler):
    server: GatewayServer
    server_version = "ATOS-Demo-Gateway"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        return

    def end_headers(self) -> None:
        # Also cover errors generated by the HTTP server itself (e.g. OPTIONS).
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _json(self, status: int, body: dict[str, Any], *, allow: bool = False) -> None:
        payload = json.dumps(body, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        if allow:
            self.send_header("Allow", "GET")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)
        self.close_connection = True

    def do_GET(self) -> None:
        supplied = self.headers.get("Authorization", "")
        try:
            authorized = hmac.compare_digest(supplied, f"Bearer {self.server.token}")
        except TypeError:
            authorized = False
        if not authorized:
            self._json(401, {"detail": "Unauthorized"})
        elif self.path != "/v1/snapshot":
            self._json(404, {"detail": "Not found"})
        else:
            self._json(200, self.server.gateway.snapshot())

    def _method_not_allowed(self) -> None:
        self._json(405, {"detail": "Method not allowed"}, allow=True)

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_HEAD = _method_not_allowed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ATOS private read-only demo gateway")
    subparsers = parser.add_subparsers(dest="command", required=True)
    config = subparsers.add_parser("write-config")
    config.add_argument("--secret-dir", type=Path, required=True)
    config.add_argument("--destination", type=Path, required=True)
    serve = subparsers.add_parser("serve")
    serve.add_argument("--secret-dir", type=Path, required=True)
    serve.add_argument("--terminal", required=True)
    serve.add_argument("--symbols", default="EURUSD,GBPUSD,USDJPY,XAUUSD")
    serve.add_argument("--port", type=int, default=8766)
    args = parser.parse_args(argv)
    try:
        if args.command == "write-config":
            write_terminal_config(args.secret_dir, args.destination)
            return 0
        if not 1 <= args.port <= 65535 or not Path(args.terminal).is_file():
            raise ValueError("Invalid configuration")
        login = _login(_secret(args.secret_dir, "demo_login"))
        server = _server(_secret(args.secret_dir, "demo_server"))
        token = _token(_secret(args.secret_dir, "gateway_token"))
        symbols = parse_symbols(args.symbols)
        # Only the Windows interpreter in the container needs this dependency.
        import MetaTrader5 as mt5

        gateway = DemoGateway(mt5, args.terminal, login, server, symbols)
        with GatewayServer(("0.0.0.0", args.port), gateway, token) as httpd:
            print("Read-only demo gateway started", flush=True)
            httpd.serve_forever()
        return 0
    except (OSError, ValueError, ImportError):
        print("Gateway configuration or startup failed", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
