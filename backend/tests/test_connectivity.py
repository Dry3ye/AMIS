"""Provider-independent connectivity contracts and CSV-to-backtest integration."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from atos.config import Settings
from atos.connectivity import (
    BrokerConnector,
    CsvDataError,
    CsvHistoricalDataProvider,
    HistoricalMarketDataProvider,
    InstrumentMapping,
    InstrumentRegistry,
    InstrumentSpec,
    RouteResolver,
    RouteUnavailableError,
)
from atos.connectivity.repository import MarketDataRepository, checksum_file
from atos.db.migrate import migrate
from atos.db.repository import RunRepository
from atos.errors import ConflictError
from atos.services.backtest import BacktestService
from atos.strat.statarb.pairs import PairsConfig


def mapping(canonical_id: str, provider_symbol: str) -> InstrumentMapping:
    return InstrumentMapping(
        instrument=InstrumentSpec(
            canonical_id=canonical_id,
            product_type="fx_spot",
            venue="OTC",
            base_currency=canonical_id[:3],
            quote_currency=canonical_id[3:6],
            tick_size=0.00001,
            quantity_step=0.01,
        ),
        provider="test-csv",
        provider_symbol=provider_symbol,
    )


def write_csv(path: Path, symbol: str, closes: list[float]) -> None:
    lines = ["timestamp,symbol,open,high,low,close,volume"]
    for index, close in enumerate(closes):
        lines.append(f"2024-01-02T{index:02}:00:00Z,{symbol},{close},{close},{close},{close},10")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_provider_and_broker_ports_have_structural_contracts(tmp_path: Path) -> None:
    provider = CsvHistoricalDataProvider(tmp_path / "bars.csv")
    assert isinstance(provider, HistoricalMarketDataProvider)

    class ContractBroker:
        connector_name = "contract-broker"

        def discover_instruments(self):
            return ()

        def capabilities(self, mapping):
            return None

        def account_snapshot(self, account_id):
            return None

        def positions(self, account_id):
            return ()

        def working_orders(self, account_id):
            return ()

        def submit(self, account_id, plan, client_order_id):
            return None

        def cancel(self, account_id, client_order_id):
            return False

        def executions_since(self, account_id, cursor):
            return ()

        def reconcile(self, account_id, client_order_id):
            return None

    assert isinstance(ContractBroker(), BrokerConnector)


def test_csv_provider_parses_and_filters_completed_bars(tmp_path: Path) -> None:
    source = tmp_path / "EURUSD.csv"
    write_csv(source, "EUR/USD", [1.1, 1.2, 1.3])
    provider = CsvHistoricalDataProvider(source, source_name="provider-export-42.csv")
    bars = list(
        provider.fetch_bars(
            mapping("EURUSD", "EUR/USD"),
            start=datetime(2024, 1, 2, 1, tzinfo=UTC),
            end=datetime(2024, 1, 2, 1, tzinfo=UTC),
        )
    )
    assert len(bars) == 1
    assert bars[0].timestamp == datetime(2024, 1, 2, 1, tzinfo=UTC)
    assert bars[0].instrument_id == "EURUSD"
    assert bars[0].provider_symbol == "EUR/USD"
    assert bars[0].close == 1.2
    assert bars[0].provenance == {
        "ingestion_connector": "csv",
        "source_name": "provider-export-42.csv",
    }


def test_csv_provider_rejects_bad_ohlc_duplicate_times_and_symbol_mismatch(tmp_path: Path) -> None:
    source = tmp_path / "bad.csv"
    source.write_text(
        "timestamp,symbol,open,high,low,close\n2024-01-02T00:00:00Z,EUR/USD,1.2,1.1,1.0,1.15\n",
        encoding="utf-8",
    )
    with pytest.raises(CsvDataError, match="invalid OHLCV"):
        list(CsvHistoricalDataProvider(source).fetch_bars(mapping("EURUSD", "EUR/USD")))

    source.write_text(
        "timestamp,symbol,open,high,low,close\n"
        "2024-01-02T00:00:00Z,EUR/USD,1.1,1.2,1.0,1.1\n"
        "2024-01-02T00:00:00Z,EUR/USD,1.1,1.2,1.0,1.1\n",
        encoding="utf-8",
    )
    with pytest.raises(CsvDataError, match="strictly increasing"):
        list(CsvHistoricalDataProvider(source).fetch_bars(mapping("EURUSD", "EUR/USD")))

    source.write_text(
        "timestamp,symbol,open,high,low,close\n2024-01-02T00:00:00Z,GBP/USD,1.1,1.2,1.0,1.1\n",
        encoding="utf-8",
    )
    with pytest.raises(CsvDataError, match="does not match"):
        list(CsvHistoricalDataProvider(source).fetch_bars(mapping("EURUSD", "EUR/USD")))


def test_csv_import_retains_checksum_instrument_and_provider_provenance(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    migrate(db)
    source = tmp_path / "eurusd.csv"
    write_csv(source, "EUR/USD", [1.1, 1.2])
    instrument = mapping("EURUSD", "EUR/USD")
    bars = list(CsvHistoricalDataProvider(source).fetch_bars(instrument))
    repository = MarketDataRepository(db)

    row = repository.import_bars(
        dataset_id="ds.eurusd.15m",
        timeframe="15m",
        mapping=instrument,
        source="csv",
        bars=bars,
        checksum=checksum_file(source),
        provenance={"provider_account": "public-test-feed"},
    )
    assert row["rows"] == 2
    assert row["checksum"] == checksum_file(source)
    assert row["canonical_instrument_id"] == "EURUSD"
    assert row["provider_symbol"] == "EUR/USD"
    saved = repository.get_dataset("ds.eurusd.15m")
    assert saved["provenance"] == {
        "provider": "test-csv",
        "provider_symbol": "EUR/USD",
        "broker": None,
        "broker_symbol": None,
        "provider_account": "public-test-feed",
    }
    loaded = repository.load_bars(["ds.eurusd.15m"])
    assert [bar.close for bar in loaded] == [1.1, 1.2]
    assert loaded[0].provenance["dataset_id"] == "ds.eurusd.15m"
    with pytest.raises(ConflictError):
        repository.import_bars(
            dataset_id="ds.eurusd.15m",
            timeframe="15m",
            mapping=instrument,
            source="csv",
            bars=bars,
            checksum=checksum_file(source),
        )


def test_imported_bars_flow_through_backtest_and_preserve_time_and_run_link(tmp_path: Path) -> None:
    db = tmp_path / "market.db"
    migrate(db)
    repository = MarketDataRepository(db)
    datasets = [
        ("ds.eurusd", "EUR/USD", [1.1, 1.11, 1.12]),
        ("ds.gbpusd", "GBP/USD", [1.2, 1.21, 1.22]),
    ]
    for dataset_id, provider_symbol, closes in datasets:
        source = tmp_path / f"{dataset_id}.csv"
        write_csv(source, provider_symbol, closes)
        inst = mapping(dataset_id.removeprefix("ds.").upper(), provider_symbol)
        bars = list(CsvHistoricalDataProvider(source).fetch_bars(inst))
        repository.import_bars(
            dataset_id=dataset_id,
            timeframe="15m",
            mapping=inst,
            source="csv",
            bars=bars,
            checksum=checksum_file(source),
        )

    result = BacktestService(Settings(_env_file=None, db_file=db)).run(
        config=PairsConfig(pairs=[("EURUSD", "GBPUSD")], lookback=2),
        dataset_ids=["ds.eurusd", "ds.gbpusd"],
    )
    assert result.bars == 6
    row = RunRepository(db).get(result.run_id)
    assert row["dataset_id"] == "ds.eurusd"
    assert row["metadata"]["dataset_ids"] == ["ds.eurusd", "ds.gbpusd"]
    assert row["metadata"]["fills"] == result.fills


def test_route_resolver_requires_explicit_exact_mapping_and_eligibility() -> None:
    configured = InstrumentMapping(
        instrument=InstrumentSpec(
            canonical_id="FX.EURUSD.SPOT",
            product_type="fx_spot",
            venue="OTC",
            base_currency="EUR",
            quote_currency="USD",
            tick_size=0.00001,
            quantity_step=0.01,
        ),
        provider="feed-a",
        provider_symbol="EUR/USD",
        broker="broker-a",
        broker_symbol="EURUSD.a",
    )
    resolver = RouteResolver(InstrumentRegistry((configured,)))
    route = resolver.resolve(
        "FX.EURUSD.SPOT",
        account_id="paper-1",
        connector_name="broker-a",
        required_order_types=frozenset({"market"}),
        supported_order_types=frozenset({"market", "limit"}),
        session_open=True,
        feed_fresh=True,
    )
    assert route.broker_symbol == "EURUSD.a"
    for conditions in (
        {"feed_fresh": False},
        {"session_open": False},
        {"supported_order_types": frozenset({"limit"})},
    ):
        kwargs = {
            "session_open": True,
            "feed_fresh": True,
            "supported_order_types": frozenset({"market"}),
            **conditions,
        }
        with pytest.raises(RouteUnavailableError):
            resolver.resolve(
                "FX.EURUSD.SPOT",
                account_id="paper-1",
                connector_name="broker-a",
                required_order_types=frozenset({"market"}),
                **kwargs,
            )


def test_backtest_api_consumes_imported_dataset_ids(client, settings, tmp_path: Path) -> None:
    """The existing HTTP backtest endpoint can run over persisted imported bars."""
    repository = MarketDataRepository(settings.db_path)
    for dataset_id, instrument_id, provider_symbol, closes in (
        ("ds.api.eurusd", "EURUSD", "EUR/USD", [1.1, 1.11, 1.12]),
        ("ds.api.gbpusd", "GBPUSD", "GBP/USD", [1.2, 1.21, 1.22]),
    ):
        source = tmp_path / f"{instrument_id}.csv"
        write_csv(source, provider_symbol, closes)
        instrument = mapping(instrument_id, provider_symbol)
        imported = list(CsvHistoricalDataProvider(source).fetch_bars(instrument))
        repository.import_bars(
            dataset_id=dataset_id,
            timeframe="15m",
            mapping=instrument,
            source="csv",
            bars=imported,
            checksum=checksum_file(source),
        )

    response = client.post(
        "/api/v1/backtest",
        json={
            "dataset_ids": ["ds.api.eurusd", "ds.api.gbpusd"],
            "config": {"pairs": [["EURUSD", "GBPUSD"]], "lookback": 2},
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["bars"] == 6
    detail = client.get(f"/api/v1/runs/{response.json()['run_id']}")
    assert detail.status_code == 200
    assert detail.json()["metadata"]["dataset_ids"] == ["ds.api.eurusd", "ds.api.gbpusd"]
    market_events = [
        event for event in detail.json()["events"] if event["event_type"] == "market.bar"
    ]
    assert len(market_events) == 6
    assert market_events[0]["payload"]["provider_symbol"] == "EUR/USD"
    assert market_events[0]["occurred_at"].startswith("2024-01-02T00:00:00")


def test_single_instrument_can_be_replayed_for_data_validation_without_orders(
    client, settings, tmp_path: Path
) -> None:
    source = tmp_path / "eurusd.csv"
    write_csv(source, "EUR/USD", [1.08, 1.081, 1.082])
    instrument = mapping("EURUSD", "EUR/USD")
    bars = list(CsvHistoricalDataProvider(source).fetch_bars(instrument))
    MarketDataRepository(settings.db_path).import_bars(
        dataset_id="ds.eurusd.validation",
        timeframe="15m",
        mapping=instrument,
        source="csv",
        bars=bars,
        checksum=checksum_file(source),
    )

    response = client.post(
        "/api/v1/backtest",
        json={
            "strategy": "research.data_validation",
            "dataset_ids": ["ds.eurusd.validation"],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["strategy"] == "research.data_validation"
    assert response.json()["bars"] == 3
    assert response.json()["fills"] == 0
    run = client.get(f"/api/v1/runs/{response.json()['run_id']}").json()
    assert run["dataset_id"] == "ds.eurusd.validation"
    assert run["metadata"]["dataset_ids"] == ["ds.eurusd.validation"]
