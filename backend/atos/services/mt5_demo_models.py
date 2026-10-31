"""Strict public projection of the private demo gateway protocol."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

Finite = Annotated[float, Field(allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Symbol = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._#-]{0,31}$")]

Reason = Literal[
    "not_configured",
    "gateway_unreachable",
    "gateway_credentials_unavailable",
    "gateway_auth_failed",
    "gateway_invalid_response",
    "terminal_unavailable",
    "terminal_disconnected",
    "account_unavailable",
    "account_mismatch",
    "account_not_demo",
    "account_trading_enabled",
    "terminal_trading_enabled",
    "external_api_trading_enabled",
    "dll_import_enabled",
    "positions_unavailable",
    "position_limit_exceeded",
    "invalid_terminal_data",
    "terminal_error",
    "ready",
]


class GatewayModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DemoAccount(GatewayModel):
    mode: Literal["demo"]
    login_suffix: Annotated[str, Field(pattern=r"^[0-9]{3}$")] | None
    currency: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,11}$")]
    balance: Finite
    equity: Finite
    profit: Finite
    account_trading_allowed: Literal[False]
    terminal_trading_allowed: Literal[False]
    external_api_trading_disabled: Literal[True]
    dll_import_allowed: Literal[False]

    @field_validator(
        "account_trading_allowed", "terminal_trading_allowed", "dll_import_allowed", mode="before"
    )
    @classmethod
    def disabled_flags_are_boolean_false(cls, value: object) -> object:
        # Pydantic Literals otherwise coerce JSON 0 to False, even in strict mode.
        if value is not False:
            raise ValueError("Trading and DLL flags must be false")
        return value

    @field_validator("external_api_trading_disabled", mode="before")
    @classmethod
    def external_api_flag_is_boolean_true(cls, value: object) -> object:
        if value is not True:
            raise ValueError("External Python trading must be disabled")
        return value


class DemoQuote(GatewayModel):
    symbol: Symbol
    bid: NonNegative | None
    ask: NonNegative | None
    digits: Annotated[int, Field(ge=0, le=8)] | None
    time: AwareDatetime | None

    @model_validator(mode="after")
    def validate_prices(self) -> DemoQuote:
        if (self.bid is None) != (self.ask is None):
            raise ValueError("A quote must have both prices or neither")
        return self


class DemoPosition(GatewayModel):
    ticket: Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]
    symbol: Symbol
    side: Literal["buy", "sell"]
    volume: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    open_price: NonNegative
    current_price: NonNegative
    profit: Finite
    digits: Annotated[int, Field(ge=0, le=8)] | None
    opened_at: AwareDatetime | None


class DemoSnapshot(GatewayModel):
    status: Literal["not_configured", "unavailable", "blocked", "connected"]
    reason: Reason
    captured_at: AwareDatetime | None = None
    account: DemoAccount | None = None
    quotes: Annotated[list[DemoQuote], Field(max_length=12)] = Field(default_factory=list)
    positions: Annotated[list[DemoPosition], Field(max_length=100)] = Field(default_factory=list)

    @model_validator(mode="after")
    def only_release_verified_data(self) -> DemoSnapshot:
        blocked_reasons = {
            "account_mismatch",
            "account_not_demo",
            "account_trading_enabled",
            "terminal_trading_enabled",
            "external_api_trading_enabled",
            "dll_import_enabled",
        }
        if self.status == "connected":
            if self.reason != "ready" or self.account is None or self.captured_at is None:
                raise ValueError("Connected snapshots require verified demo account data")
        else:
            if (
                self.account is not None
                or self.captured_at is not None
                or self.quotes
                or self.positions
            ):
                raise ValueError("Unverified snapshots cannot contain account data")
            if self.status == "not_configured" and self.reason != "not_configured":
                raise ValueError("Invalid configuration status")
            if self.status == "blocked" and self.reason not in blocked_reasons:
                raise ValueError("Invalid blocked status")
            if self.status == "unavailable" and self.reason in blocked_reasons | {
                "ready",
                "not_configured",
            }:
                raise ValueError("Invalid unavailable status")
        return self
