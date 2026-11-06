"""Exact instrument lookup and route eligibility; never substitutes products."""

from __future__ import annotations

from dataclasses import dataclass

from atos.connectivity.models import InstrumentMapping


class UnknownInstrumentError(LookupError):
    pass


class RouteUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class EligibleRoute:
    canonical_instrument_id: str
    account_id: str
    connector_name: str
    broker_symbol: str


class InstrumentRegistry:
    """In-memory registry keyed only by canonical instrument identity."""

    def __init__(self, mappings: tuple[InstrumentMapping, ...] = ()) -> None:
        self._mappings: dict[str, InstrumentMapping] = {}
        for mapping in mappings:
            self.register(mapping)

    def register(self, mapping: InstrumentMapping) -> None:
        key = mapping.instrument.canonical_id
        existing = self._mappings.get(key)
        if existing is not None and existing != mapping:
            raise ValueError(f"conflicting mapping for canonical instrument '{key}'")
        self._mappings[key] = mapping

    def get(self, canonical_instrument_id: str) -> InstrumentMapping:
        try:
            return self._mappings[canonical_instrument_id]
        except KeyError as exc:
            raise UnknownInstrumentError(canonical_instrument_id) from exc


class RouteResolver:
    """Resolve only configured exact broker mappings with required capabilities."""

    def __init__(self, registry: InstrumentRegistry) -> None:
        self.registry = registry

    def resolve(
        self,
        canonical_instrument_id: str,
        *,
        account_id: str,
        connector_name: str,
        required_order_types: frozenset[str] = frozenset({"market"}),
        supported_order_types: frozenset[str] = frozenset(),
        session_open: bool,
        feed_fresh: bool,
    ) -> EligibleRoute:
        mapping = self.registry.get(canonical_instrument_id)
        if not mapping.broker or not mapping.broker_symbol:
            raise RouteUnavailableError("no explicit broker-symbol mapping")
        if mapping.broker != connector_name:
            raise RouteUnavailableError("configured broker does not match connector")
        if not required_order_types.issubset(supported_order_types):
            raise RouteUnavailableError("connector lacks a required order capability")
        if not session_open:
            raise RouteUnavailableError("instrument session is closed")
        if not feed_fresh:
            raise RouteUnavailableError("signal feed is stale")
        return EligibleRoute(
            canonical_instrument_id=canonical_instrument_id,
            account_id=account_id,
            connector_name=connector_name,
            broker_symbol=mapping.broker_symbol,
        )


__all__ = [
    "EligibleRoute",
    "InstrumentRegistry",
    "RouteResolver",
    "RouteUnavailableError",
    "UnknownInstrumentError",
]
