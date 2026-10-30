"""Domain entity tests."""

import pytest
from atos.domain.hypothesis import Hypothesis, HypothesisStatus
from atos.domain.instrument import Instrument, InstrumentStatus
from atos.domain.intent import Intent, IntentSide, IntentStatus


class TestInstrument:
    def test_default_status_active(self) -> None:
        instr = Instrument(
            symbol="BTCUSDT",
            asset_class="crypto",
            quote_ccy="USDT",
            base_ccy="BTC",
            venue="binance",
        )
        assert instr.status == InstrumentStatus.ACTIVE
        assert instr.version == 1
        assert instr.instrument_id

    def test_transition_bumps_version(self) -> None:
        instr = Instrument(
            symbol="BTCUSDT",
            asset_class="crypto",
            quote_ccy="USDT",
            base_ccy="BTC",
            venue="binance",
        )
        delisted = instr.transition(InstrumentStatus.DELISTED)
        assert delisted.version == 2
        assert delisted.status == InstrumentStatus.DELISTED
        assert delisted.instrument_id == instr.instrument_id
        assert delisted.metadata["previous_status"] == "active"

    def test_requires_symbol_and_venue(self) -> None:
        with pytest.raises(ValueError):
            Instrument(
                symbol="", asset_class="crypto", quote_ccy="USDT", base_ccy="BTC", venue="binance"
            )


class TestHypothesis:
    def test_default_status_draft(self) -> None:
        hyp = Hypothesis(title="FVG continuation")
        assert hyp.status == HypothesisStatus.DRAFT
        assert hyp.hypothesis_id.startswith("hyp.")

    def test_advance_bumps_version(self) -> None:
        hyp = Hypothesis(title="FVG continuation")
        accepted = hyp.advance(HypothesisStatus.ACCEPTED)
        assert accepted.version == 2
        assert accepted.status == HypothesisStatus.ACCEPTED
        assert accepted.hypothesis_id == hyp.hypothesis_id

    def test_requires_title(self) -> None:
        with pytest.raises(ValueError):
            Hypothesis(title="")


class TestIntent:
    def test_defaults(self) -> None:
        intent = Intent(
            side=IntentSide.BUY,
            instrument_symbol="BTCUSDT",
            hypothesis_id="hyp.abc",
            strategy="strat.statarb.pairs",
        )
        assert intent.status == IntentStatus.CREATED
        assert intent.qty_rule == "risk_1pct"
        assert intent.intent_id.startswith("int.")
