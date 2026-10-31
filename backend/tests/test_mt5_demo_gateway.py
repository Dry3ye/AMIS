"""Simulation-only tests: no real MT5 terminal or broker is contacted."""

from __future__ import annotations

import copy
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from atos.mt5_demo_gateway import (
    DemoGateway,
    GatewayServer,
    empty_snapshot,
    main,
    parse_symbols,
    write_terminal_config,
)

TOKEN = "a" * 64
LOGIN = 12345678
SERVER = "XMGlobal-MT5 10"


def account(**changes: Any) -> SimpleNamespace:
    values = {
        "login": LOGIN,
        "server": SERVER,
        "trade_mode": 0,
        "trade_allowed": False,
        "currency": "USD",
        "balance": 10000.0,
        "equity": 10012.5,
        "profit": 12.5,
        # Deliberately private fields should never be returned.
        "name": "Private Account Name",
        "email": "private@example.test",
    }
    values.update(changes)
    return SimpleNamespace(**values)


def terminal(**changes: Any) -> SimpleNamespace:
    values = {
        "connected": True,
        "trade_allowed": False,
        "tradeapi_disabled": True,
        "dlls_allowed": False,
    }
    values.update(changes)
    return SimpleNamespace(**values)


def position(**changes: Any) -> SimpleNamespace:
    values = {
        "ticket": 9876543210987654321,
        "symbol": "EURUSD",
        "type": 0,
        "volume": 0.1,
        "price_open": 1.08421,
        "price_current": 1.08435,
        "profit": 12.5,
        "time": 1_700_000_000,
        "comment": "private comment",
    }
    values.update(changes)
    return SimpleNamespace(**values)


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO = 0

    def __init__(self) -> None:
        self.accounts = [account(), account()]
        self.terminals = [terminal(), terminal()]
        self.positions: Any = (position(),)
        self.initialized = True
        self.selected = True
        self.tick: Any = SimpleNamespace(bid=1.0843, ask=1.0844, time=1_700_000_000)
        self.info: Any = SimpleNamespace(digits=5)
        self.calls: list[Any] = []

    def initialize(self, path: str, **kwargs: Any) -> bool:
        self.calls.append(("initialize", path, kwargs))
        return self.initialized

    def shutdown(self) -> None:
        self.calls.append("shutdown")

    def account_info(self) -> Any:
        self.calls.append("account_info")
        return self.accounts.pop(0)

    def terminal_info(self) -> Any:
        self.calls.append("terminal_info")
        return self.terminals.pop(0)

    def symbol_select(self, symbol: str, selected: bool) -> bool:
        self.calls.append(("symbol_select", symbol, selected))
        return self.selected

    def symbol_info(self, symbol: str) -> Any:
        self.calls.append(("symbol_info", symbol))
        return self.info

    def symbol_info_tick(self, symbol: str) -> Any:
        self.calls.append(("symbol_info_tick", symbol))
        return self.tick

    def positions_total(self) -> int | None:
        self.calls.append("positions_total")
        return None if self.positions is None else len(self.positions)

    def positions_get(self) -> Any:
        self.calls.append("positions_get")
        return self.positions


def gateway(fake: FakeMT5) -> DemoGateway:
    return DemoGateway(fake, r"C:\isolated\terminal64.exe", LOGIN, SERVER, ("EURUSD",))


def secrets(directory: Path) -> None:
    directory.mkdir(exist_ok=True)
    for name, value in {
        "demo_login": str(LOGIN),
        "demo_server": SERVER,
        "investor_password": "not_a_real_password!",
        "gateway_token": TOKEN,
    }.items():
        (directory / name).write_text(f"{value}\n", encoding="ascii")


def test_verified_snapshot_is_bounded_sanitized_and_read_only() -> None:
    fake = FakeMT5()
    snapshot = gateway(fake).snapshot()
    assert snapshot["status"] == "connected"
    assert snapshot["account"] == {
        "mode": "demo",
        "login_suffix": "678",
        "currency": "USD",
        "balance": 10000.0,
        "equity": 10012.5,
        "profit": 12.5,
        "account_trading_allowed": False,
        "terminal_trading_allowed": False,
        "external_api_trading_disabled": True,
        "dll_import_allowed": False,
    }
    assert snapshot["quotes"] == [
        {
            "symbol": "EURUSD",
            "bid": 1.0843,
            "ask": 1.0844,
            "digits": 5,
            "time": "2023-11-14T22:13:20Z",
        }
    ]
    assert snapshot["positions"][0]["ticket"] == "9876543210987654321"
    assert snapshot["positions"][0]["side"] == "buy"
    assert "private" not in str(snapshot).lower()
    assert str(LOGIN) not in str(snapshot)
    assert fake.calls[0] == (
        "initialize",
        r"C:\isolated\terminal64.exe",
        {"timeout": 5000, "portable": True},
    )
    assert fake.calls.count("account_info") == 2
    assert fake.calls.count("terminal_info") == 2
    assert fake.calls[-1] == "shutdown"
    assert all("order" not in str(call).lower() for call in fake.calls)


@pytest.mark.parametrize(
    ("first_account", "first_terminal", "reason", "status"),
    [
        (account(trade_mode=1), terminal(), "account_not_demo", "blocked"),
        (account(trade_mode=2), terminal(), "account_not_demo", "blocked"),
        (account(trade_mode=99), terminal(), "account_not_demo", "blocked"),
        (account(trade_mode=None), terminal(), "account_not_demo", "blocked"),
        (account(trade_mode=False), terminal(), "account_not_demo", "blocked"),
        (account(login=1), terminal(), "account_mismatch", "blocked"),
        (account(server="different"), terminal(), "account_mismatch", "blocked"),
        (account(trade_allowed=True), terminal(), "account_trading_enabled", "blocked"),
        (account(trade_allowed=None), terminal(), "account_trading_enabled", "blocked"),
        (account(), terminal(trade_allowed=True), "terminal_trading_enabled", "blocked"),
        (account(), terminal(tradeapi_disabled=False), "external_api_trading_enabled", "blocked"),
        (account(), terminal(dlls_allowed=True), "dll_import_enabled", "blocked"),
        (account(), terminal(connected=False), "terminal_disconnected", "unavailable"),
        (None, terminal(), "account_unavailable", "unavailable"),
        (account(), None, "terminal_unavailable", "unavailable"),
    ],
)
def test_first_check_rejects_every_unverified_account_before_collecting_data(
    first_account: Any, first_terminal: Any, reason: str, status: str
) -> None:
    fake = FakeMT5()
    fake.accounts[0] = first_account
    fake.terminals[0] = first_terminal
    assert gateway(fake).snapshot() == empty_snapshot(status, reason)
    assert "positions_get" not in fake.calls
    assert not any("symbol_select" in str(call) for call in fake.calls)
    assert fake.calls[-1] == "shutdown"


@pytest.mark.parametrize(
    ("last_account", "last_terminal", "reason", "status"),
    [
        (account(trade_mode=2), terminal(), "account_not_demo", "blocked"),
        (account(login=7), terminal(), "account_mismatch", "blocked"),
        (account(trade_allowed=True), terminal(), "account_trading_enabled", "blocked"),
        (account(), terminal(trade_allowed=True), "terminal_trading_enabled", "blocked"),
        (account(), terminal(tradeapi_disabled=False), "external_api_trading_enabled", "blocked"),
        (account(), terminal(dlls_allowed=True), "dll_import_enabled", "blocked"),
        (account(), terminal(connected=False), "terminal_disconnected", "unavailable"),
        (None, terminal(), "account_unavailable", "unavailable"),
    ],
)
def test_second_check_discards_data_if_state_changes(
    last_account: Any, last_terminal: Any, reason: str, status: str
) -> None:
    fake = FakeMT5()
    fake.accounts[1] = last_account
    fake.terminals[1] = last_terminal
    assert gateway(fake).snapshot() == empty_snapshot(status, reason)
    assert "positions_get" in fake.calls


def test_missing_demo_constant_cannot_be_interpreted_as_demo() -> None:
    fake = FakeMT5()
    fake.ACCOUNT_TRADE_MODE_DEMO = None  # type: ignore[assignment]
    assert gateway(fake).snapshot() == empty_snapshot("blocked", "account_not_demo")


def test_unavailable_and_invalid_terminal_data_never_returns_partial_snapshot() -> None:
    fake = FakeMT5()
    fake.initialized = False
    assert gateway(fake).snapshot() == empty_snapshot("unavailable", "terminal_unavailable")
    assert "shutdown" not in fake.calls

    fake = FakeMT5()
    fake.positions = None
    assert gateway(fake).snapshot() == empty_snapshot("unavailable", "positions_unavailable")

    fake = FakeMT5()
    fake.positions = tuple(position() for _ in range(101))
    assert gateway(fake).snapshot() == empty_snapshot("unavailable", "position_limit_exceeded")
    assert "positions_get" not in fake.calls

    fake = FakeMT5()
    fake.positions = tuple(position() for _ in range(101))
    fake.positions_total = lambda: 1  # type: ignore[method-assign]
    assert gateway(fake).snapshot() == empty_snapshot("unavailable", "position_limit_exceeded")

    for bad_position in (
        position(profit=float("nan")),
        position(type=5),
        position(symbol="bad\nname"),
    ):
        fake = FakeMT5()
        fake.positions = (bad_position,)
        assert gateway(fake).snapshot() == empty_snapshot("unavailable", "invalid_terminal_data")

    for bad_balance in (float("inf"), 10**400):
        fake = FakeMT5()
        fake.accounts[1] = account(balance=bad_balance)
        assert gateway(fake).snapshot() == empty_snapshot("unavailable", "invalid_terminal_data")


def test_quotes_with_no_tick_or_unselected_symbol_are_explicitly_missing() -> None:
    for selected in (True, False):
        fake = FakeMT5()
        fake.selected = selected
        fake.tick = None
        quote = gateway(fake).snapshot()["quotes"][0]
        assert quote["bid"] is None and quote["ask"] is None and quote["time"] is None


def test_exception_messages_are_not_exposed() -> None:
    fake = FakeMT5()

    def crash() -> None:
        raise RuntimeError("password=private")

    fake.positions_get = crash  # type: ignore[method-assign]
    assert gateway(fake).snapshot() == empty_snapshot("unavailable", "terminal_error")


@pytest.mark.parametrize(
    "value", ["", "EURUSD,EURUSD", "EURUSD\n[Experts]", "EURUSD,", ",".join(["A"] * 13)]
)
def test_symbol_configuration_is_strict(value: str) -> None:
    with pytest.raises(ValueError):
        parse_symbols(value)


def test_terminal_config_is_private_exclusive_and_rejects_injection(tmp_path: Path) -> None:
    secret_dir = tmp_path / "secret"
    secrets(secret_dir)
    destination = tmp_path / "terminal.ini"
    write_terminal_config(secret_dir, destination)
    content = destination.read_text(encoding="ascii")
    assert "[Experts]\nEnabled=0\nAllowLiveTrading=0\nAllowDllImport=0\n" in content
    assert "KeepPrivate=0" in content
    if os.name != "nt":
        assert destination.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        write_terminal_config(secret_dir, destination)

    (secret_dir / "demo_server").write_text("server\n[Experts]\nEnabled=1", encoding="ascii")
    with pytest.raises(ValueError):
        write_terminal_config(secret_dir, tmp_path / "unsafe.ini")
    assert not (tmp_path / "unsafe.ini").exists()


def test_cli_rejects_invalid_configuration_without_printing_secrets(
    tmp_path: Path, capsys: Any
) -> None:
    secret_dir = tmp_path / "secret"
    secrets(secret_dir)
    (secret_dir / "investor_password").write_text("private\ninvalid", encoding="ascii")
    assert (
        main(
            [
                "write-config",
                "--secret-dir",
                str(secret_dir),
                "--destination",
                str(tmp_path / "out"),
            ]
        )
        == 1
    )
    assert "private" not in capsys.readouterr().err


@pytest.fixture
def http_gateway():
    fake = FakeMT5()
    server = GatewayServer(("127.0.0.1", 0), gateway(fake), TOKEN)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", fake
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_http_gateway_requires_auth_no_stores_and_has_no_order_route(
    http_gateway: Any, capsys: Any
) -> None:
    url, fake = http_gateway
    with httpx.Client(trust_env=False, timeout=3) as client:
        for token in (None, "Bearer wrong", f"Bearer {TOKEN.upper()}"):
            headers = {"Authorization": token} if token else {}
            response = client.get(f"{url}/v1/snapshot", headers=headers)
            assert response.status_code == 401
            assert response.headers["cache-control"] == "no-store"
        assert fake.calls == []
        headers = {"Authorization": f"Bearer {TOKEN}"}
        assert client.get(f"{url}/v1/snapshot?ignored=1", headers=headers).status_code == 404
        assert client.get(f"{url}/v1/order", headers=headers).status_code == 404
        assert client.options(f"{url}/v1/snapshot").headers["cache-control"] == "no-store"
        assert (
            client.post(f"{url}/v1/order", headers=headers, json={"secret": "private"}).status_code
            == 405
        )
        assert fake.calls == []
        response = client.get(f"{url}/v1/snapshot", headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["status"] == "connected"
    output = capsys.readouterr()
    assert TOKEN not in output.out + output.err
    assert "private" not in output.out + output.err


def test_snapshot_instances_do_not_share_mutable_failure_lists() -> None:
    one = empty_snapshot("blocked", "account_not_demo")
    another = copy.deepcopy(one)
    one["quotes"].append("test")
    assert another["quotes"] == []
