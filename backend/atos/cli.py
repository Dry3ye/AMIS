"""ATOS command-line interface."""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC
from pathlib import Path
from typing import Any, cast

from atos.config import LoggingSettings, current_settings
from atos.connectivity.csv import CsvHistoricalDataProvider
from atos.connectivity.models import InstrumentMapping, InstrumentSpec
from atos.connectivity.repository import MarketDataRepository, checksum_file
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.errors import NotFoundError
from atos.observability import configure_logging
from atos.services.backtest import BacktestService
from atos.strat.statarb.pairs import PairsConfig

# ``python -m atos.cli`` executes this module as ``__main__``; keep the logger
# under the configured package namespace for both entrypoint styles.
logger = logging.getLogger("atos.cli")


def _db_path(args: argparse.Namespace) -> Path:
    return Path(args.db_path) if args.db_path else current_settings().db_path


def run_db_init(args: argparse.Namespace) -> int:
    """Run schema migrations against the local SQLite database."""
    db_path = _db_path(args)
    version = migrate(db_path)
    print(f"Schema migrated -> {db_path} (version {version})")
    return 0


def run_dataset_import_csv(args: argparse.Namespace) -> int:
    """Import a provider-exported historical OHLCV CSV with provenance."""
    db_path = _db_path(args)
    migrate(db_path)
    instrument = InstrumentSpec(
        canonical_id=args.instrument_id,
        product_type=args.product_type,
        venue=args.venue,
        base_currency=args.base_currency,
        quote_currency=args.quote_currency,
        tick_size=args.tick_size,
        quantity_step=args.quantity_step,
        multiplier=args.multiplier,
    )
    mapping = InstrumentMapping(
        instrument=instrument,
        provider=args.provider,
        provider_symbol=args.provider_symbol,
    )
    path = Path(args.csv)
    provider = CsvHistoricalDataProvider(path, source_name=path.name)
    bars = list(provider.fetch_bars(mapping))
    row = MarketDataRepository(db_path).import_bars(
        dataset_id=args.dataset_id,
        timeframe=args.timeframe,
        mapping=mapping,
        source="csv",
        bars=bars,
        checksum=checksum_file(path),
        provenance={"import_format": "csv", "source_name": path.name},
    )
    print(
        f"Imported dataset={row['dataset_id']} instrument={row['canonical_instrument_id']} "
        f"provider_symbol={row['provider_symbol']} rows={row['rows']} sha256={row['checksum']}"
    )
    return 0


def run_backtest(args: argparse.Namespace) -> int:
    """Run a deterministic synthetic-pairs backtest and print the metric stack.

    The run is persisted and journalled exactly like an API-triggered backtest,
    so `atos run list` shows it afterwards.
    """
    config = PairsConfig(pairs=[tuple(args.pair)]) if args.pair else None
    result = BacktestService(current_settings().model_copy(update={"db_file": _db_path(args)})).run(
        seed=args.seed,
        n_flat=args.n_flat,
        dataset_ids=args.dataset_id,
        config=config,
        strategy=args.strategy,
    )
    print(f"run_id={result.run_id}")
    print(f"bars={result.bars}  fills={result.fills}")
    for key, value in result.metrics.items():
        print(f"{key}={value}")
    return 0


def run_dataset_register(args: argparse.Namespace) -> int:
    db_path = _db_path(args)
    migrate(db_path)
    row = DatasetRepository(db_path).register(
        args.dataset_id, args.symbol, args.timeframe, args.source, rows=args.rows
    )
    print(f"Registered dataset: {row}")
    return 0


def run_dataset_list(args: argparse.Namespace) -> int:
    db_path = _db_path(args)
    migrate(db_path)
    for row in DatasetRepository(db_path).list():
        print(f"{row['dataset_id']}  {row['symbol']}  {row['timeframe']}  {row['rows']}")
    return 0


def run_run_list(args: argparse.Namespace) -> int:
    db_path = _db_path(args)
    migrate(db_path)
    rows = RunRepository(db_path).list(run_type=args.run_type)
    for row in rows:
        print(f"{row['run_id']}  {row['run_type']}  {row['strategy']}  {row['status']}")
    return 0


def run_run_show(args: argparse.Namespace) -> int:
    db_path = _db_path(args)
    migrate(db_path)
    row = RunRepository(db_path).get(args.run_id)
    if row is None:
        print(f"Run not found: {args.run_id}")
        return 1
    print(row)
    return 0


def run_data_import(args: argparse.Namespace) -> int:
    """Import and validate a 5-minute CSV through the shared research service."""
    from atos.services.imports import ImportService

    db_path = _db_path(args)
    data = Path(args.csv).read_bytes()
    service = ImportService(db_path)
    if args.preview:
        preview = service.preview(
            data,
            filename=Path(args.csv).name,
            instrument_id=args.instrument_id,
            timeframe=args.timeframe,
            acknowledge_naive_utc=args.acknowledge_naive_utc,
        )
        print(json.dumps(preview.to_dict(), indent=2, sort_keys=True))
        return 0
    result = service.import_csv(
        data,
        dataset_id=args.dataset_id,
        filename=Path(args.csv).name,
        instrument_id=args.instrument_id,
        timeframe=args.timeframe,
        acknowledge_naive_utc=args.acknowledge_naive_utc,
    )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    return 0


def run_session_backtest(args: argparse.Namespace) -> int:
    """Run the five-minute session experiment and print the persisted report."""
    from atos.research.execution_costs import ResearchCosts
    from atos.research.session_sim import ExecutionPolicy, SizingPolicy
    from atos.services.session_backtest import SessionRunRequest, SessionRunService
    from atos.strat.session import SessionConfig

    config = SessionConfig(
        instrument_id=args.instrument_id,
        models=tuple(args.model)
        if args.model
        else ("opening_break", "trend_pullback", "sweep_reclaim"),
        auto=not args.single_model,
        target_r=args.target_r,
    )
    request = SessionRunRequest(
        instrument_id=args.instrument_id,
        dataset_id=None if args.use_fixture else args.dataset_id,
        config=config,
        costs=ResearchCosts(
            spread_price=args.spread,
            slippage_price=args.slippage,
            fee_per_fill_usd=args.fee,
        ),
        sizing=SizingPolicy(
            mode="fixed_risk" if args.risk_usd else "fixed_units",
            units=args.units,
            risk_usd=args.risk_usd or 100.0,
        ),
        execution=ExecutionPolicy(mode=args.fill_mode),
        model=args.model[0] if args.single_model and args.model else "auto",
        use_fixture=args.use_fixture,
    )
    result = SessionRunService(_db_path(args)).run(request)
    if args.json:
        print(
            json.dumps(
                {
                    "run_id": result.run_id,
                    "status": result.status,
                    "bars": result.bars,
                    "trades": result.trades,
                    "manifest": result.manifest,
                    "report": result.report,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if result.status == "completed" else 2
    report = result.report
    print(f"run_id={result.run_id}")
    print(f"status={result.status}  bars={result.bars}  trades={result.trades}")
    print(
        f"instrument={report['instrument_id']}  model={report['model']}  "
        f"fill={report['execution_mode']}"
    )
    print(
        f"gross={report['gross_pnl']}  costs={report['total_costs']}  net={report['net_pnl']}  "
        f"win_rate={report['win_rate']}  expectancy_r={report['expectancy_r']}"
    )
    print(
        f"sessions eligible={report['sessions']['eligible']} traded={report['sessions']['traded']} "
        f"skipped={report['sessions']['skipped']} invalid={report['sessions']['invalid']} "
        f"coverage={report['coverage']}"
    )
    for trade in result.report.get("by_model", {}).items():
        print(f"  model {trade[0]}: trades={trade[1]['trades']} net={trade[1]['net_pnl']}")
    for name, stats in report["sessions"]["by_name"].items():
        print(
            f"  session {name}: eligible={stats['eligible']} "
            f"traded={stats['traded']} coverage={stats['coverage']}"
        )
    return 0 if result.status == "completed" else 2


def run_target_selection(args: argparse.Namespace) -> int:
    """Compare 1R/1.5R/2R/2.5R per model on the training window only."""
    from datetime import datetime

    from atos.research.execution_costs import ResearchCosts
    from atos.research.session_sim import ExecutionPolicy, SizingPolicy
    from atos.services.session_backtest import SessionRunRequest, SessionRunService
    from atos.strat.session import SessionConfig

    training_end = None
    if args.training_end:
        training_end = datetime.fromisoformat(args.training_end)
        if training_end.tzinfo is None:
            raise SystemExit(
                "--training-end must include an offset, e.g. 2026-02-01T00:00:00+00:00"
            )
    config = SessionConfig(
        instrument_id=args.instrument_id,
        auto=not args.single_model,
        models=tuple(args.model) if args.model else SessionConfig().models,
    )
    request = SessionRunRequest(
        instrument_id=args.instrument_id,
        dataset_id=None if args.use_fixture else args.dataset_id,
        config=config,
        costs=ResearchCosts(
            spread_price=args.spread,
            slippage_price=args.slippage,
            fee_per_fill_usd=args.fee,
        ),
        sizing=SizingPolicy(mode="fixed_units", units=args.units),
        execution=ExecutionPolicy(mode=args.fill_mode),
        model=args.model[0] if args.single_model and args.model else "auto",
        use_fixture=args.use_fixture,
        training_end=training_end,
    )
    rows = SessionRunService(_db_path(args)).select_targets(request)
    if args.json:
        print(json.dumps(rows, indent=2, sort_keys=True))
        return 0
    for row in rows:
        flag = "selected" if row["selected"] else f"fallback ({row['reason']})"
        print(
            f"{row['model']}: target={row['target_r']}R {flag}  "
            f"training_trades={row['training_trades']} discarded={row['discarded_boundary']}"
        )
        for candidate in row["candidates"]:
            marker = " <-" if candidate["target_r"] == row["target_r"] and row["selected"] else ""
            print(
                f"    {candidate['target_r']}R  trades={candidate['trades']:3d}  "
                f"net={candidate['net_pnl']:>10.5f}  win_rate={candidate['win_rate']:.3f}{marker}"
            )
    print()
    print(
        f"minimum training trades for a selection: {rows[0]['min_training_trades'] if rows else 30}"
    )
    print("Selection is in-sample on training bars only. Never re-pick on the holdout.")
    return 0


def run_research_evaluate(args: argparse.Namespace) -> int:
    """Score a persisted run's trades independently, with a bootstrap interval."""
    from atos.db.spec_repository import ResearchRunRepository
    from atos.research.evaluate import bootstrap, evaluate, outcomes_from_dicts

    repository = ResearchRunRepository(_db_path(args))
    # list_trades returns [] for an unknown run, which is indistinguishable from
    # a run with no trades; require_run is what makes "not found" explicit.
    try:
        repository.require_run(args.run_id)
    except NotFoundError as exc:
        raise SystemExit(f"run not found: {args.run_id}") from exc
    rows = repository.list_trades(args.run_id)
    outcomes = outcomes_from_dicts(rows)
    evaluation = evaluate(outcomes)
    payload: dict[str, Any] = {
        "run_id": args.run_id,
        "evaluation": evaluation.to_dict(),
    }
    if args.bootstrap:
        result = bootstrap(
            outcomes,
            resamples=args.resamples,
            seed=args.seed,
            scheme=args.scheme,
            metrics=("expectancy_cash", "profit_factor"),
        )
        payload["bootstrap"] = result.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0
    report = evaluation
    print(f"run {args.run_id}: {report.trades} closed trades")
    profit_factor = "undefined" if report.profit_factor is None else f"{report.profit_factor:.4f}"
    expectancy = "undefined" if report.expectancy_cash is None else f"{report.expectancy_cash:.5f}"
    win_rate = "undefined" if report.win_rate is None else f"{report.win_rate:.3f}"
    print(f"  net P&L            {report.net_pnl:>12.5f}")
    print(f"  profit factor      {profit_factor}")
    print(f"  expectancy         {expectancy} cash")
    print(f"  win rate           {win_rate}")
    print(f"  max closed DD      {report.max_closed_drawdown:>12.5f}")
    print(f"  longest loss run   {report.longest_losing_streak}")
    if "bootstrap" in payload:
        for interval in payload["bootstrap"]["intervals"]:
            print(
                f"  {interval['metric']:<16} {interval['point']} "
                f"[{interval['low']}, {interval['high']}] ({interval['confidence']:.0%}, "
                f"{interval['scheme']} resampling, seed {payload['bootstrap']['seed']})"
            )
    print()
    print("A confidence interval that straddles zero means the sample does not")
    print("establish an edge, whatever the point estimate says.")
    return 0


def run_research_montecarlo(args: argparse.Namespace) -> int:
    """Resample a run's trades to expose path risk and drawdown dispersion."""
    from atos.db.spec_repository import ResearchRunRepository
    from atos.research.evaluate import outcomes_from_dicts
    from atos.research.montecarlo import compare_schemes

    repository = ResearchRunRepository(_db_path(args))
    try:
        repository.require_run(args.run_id)
    except NotFoundError as exc:
        raise SystemExit(f"run not found: {args.run_id}") from exc
    rows = repository.list_trades(args.run_id)
    payload = {
        "run_id": args.run_id,
        "schemes": compare_schemes(outcomes_from_dicts(rows), runs=args.runs, seed=args.seed),
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0
    for scheme, result in payload["schemes"].items():
        print(f"{scheme}:")
        print(
            f"  final equity   p05={result['p05_final']}  "
            f"median={result['median_final']}  p95={result['p95_final']}"
        )
        print(
            f"  max drawdown   mean={result['mean_max_drawdown']}  p95={result['p95_max_drawdown']}"
        )
        print(f"  P(loss)        {result['probability_of_loss']}")
    print()
    print("'shuffle' reorders the realised trades; 'bootstrap' also resamples their mix.")
    print("A wide gap between them means a few trades carry the result.")
    return 0


def run_research_sensitivity(args: argparse.Namespace) -> int:
    """1x/1.5x/2x cost sensitivity from the recorded per-trade costs."""
    from atos.db.spec_repository import ResearchRunRepository
    from atos.research.sensitivity import rescore

    repository = ResearchRunRepository(_db_path(args))
    try:
        repository.require_run(args.run_id)
    except NotFoundError as exc:
        raise SystemExit(f"run not found: {args.run_id}") from exc
    rows = repository.list_trades(args.run_id)
    result = rescore(rows, multipliers=tuple(args.multipliers))
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
        return 0
    print(f"run {args.run_id}: {result.method} cost sensitivity")
    for scenario in result.scenarios:
        ev = scenario.evaluation
        pf = "undefined" if ev.profit_factor is None else f"{ev.profit_factor:.4f}"
        print(
            f"  x{scenario.multiplier:<4} net={ev.net_pnl:>10.5f} "
            f"PF={pf:>9} wins={scenario.surviving_trades:3d} flipped={scenario.flipped_trades:3d}"
        )
    if result.breakeven_multiplier is not None:
        print(f"  edge reaches zero at x{result.breakeven_multiplier:.3f} costs")
    print()
    print("Rescored, not re-simulated: fees and slippage scale, trade selection does not.")
    return 0


def run_research_verify(args: argparse.Namespace) -> int:
    """Compare a dataset against an independent reference and record evidence."""
    from datetime import datetime

    from atos.data.providers import CsvFileAdapter, DownloadRequest
    from atos.services.verification import VerificationService

    def load(path: str) -> list[tuple[datetime, float]]:
        adapter = CsvFileAdapter(path, instrument_id=args.instrument_id, timeframe=args.timeframe)
        start = datetime(1970, 1, 1, tzinfo=UTC)
        end = datetime(2100, 1, 1, tzinfo=UTC)
        bars = adapter.fetch(DownloadRequest("csv", args.instrument_id, args.timeframe, start, end))
        return [(bar.timestamp, bar.close) for bar in bars]

    service = VerificationService(_db_path(args))
    result = service.verify_dataset(
        args.dataset_id,
        candidate=service.bars(args.dataset_id),
        reference=load(args.reference),
        reference_source=args.reference_source,
        reference_url=args.reference_url,
        tolerance=args.tolerance,
        checked_by=args.checked_by,
    )
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"dataset {args.dataset_id}")
        comparison = result["comparison"]
        if comparison is None:
            # The dataset was refused before any comparison ran (synthetic).
            print(f"  comparison         not attempted ({result['reason']})")
            print(f"  promoted           {result['promoted']} ({result['reason']})")
            print(f"  {result['detail']}")
            return 2
        print(f"  overlaps           {comparison['overlaps']}")
        print(f"  worst difference   {comparison['worst_difference']}")
        print(
            f"  outside tolerance  {comparison['bars_outside_tolerance']} "
            f"of {comparison['overlaps']}"
        )
        print(f"  verdict            {comparison['verdict']}")
        print(f"  promoted           {result['promoted']} ({result['reason']})")
        if not result["promoted"]:
            print(f"  {result['detail']}")
            print()
            print("LEFT AS 'imported'. A dataset becomes 'verified' only on a passing,")
            print("sufficiently overlapped comparison against an independent source.")
    return 0 if result["promoted"] else 2


def run_session_export(args: argparse.Namespace) -> int:
    """Export a persisted run to trades.csv / report.json / manifest.json."""
    from atos.research.export import export_run

    summary = export_run(_db_path(args), args.run_id, Path(args.output_dir))
    print(f"run_id={summary['run_id']}  trades={summary['trade_count']}")
    print(f"output_dir={summary['output_dir']}")
    for key in ("trades_path", "report_path", "manifest_path"):
        print(f"  {key}={summary[key]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="atos", description="ATOS trading platform CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    db = sub.add_parser("db", help="Database commands")
    db_sub = db.add_subparsers(dest="db_command", required=True)
    db_init = db_sub.add_parser("init", help="Initialize / migrate the database schema")
    db_init.add_argument("--db-path", help="Override path to the SQLite database file")
    db_init.set_defaults(func=run_db_init)

    ds = sub.add_parser("dataset", help="Dataset registry commands")
    ds_sub = ds.add_subparsers(dest="ds_command", required=True)
    ds_reg = ds_sub.add_parser("register")
    ds_reg.add_argument("--dataset-id", required=True)
    ds_reg.add_argument("--symbol", required=True)
    ds_reg.add_argument("--timeframe", required=True)
    ds_reg.add_argument("--source", required=True)
    ds_reg.add_argument("--rows", type=int, default=0)
    ds_reg.add_argument("--db-path")
    ds_reg.set_defaults(func=run_dataset_register)
    ds_list = ds_sub.add_parser("list")
    ds_list.add_argument("--db-path")
    ds_list.set_defaults(func=run_dataset_list)

    r = sub.add_parser("run", help="Run tracking commands")
    r_sub = r.add_subparsers(dest="run_command", required=True)
    r_list = r_sub.add_parser("list")
    r_list.add_argument("--run-type")
    r_list.add_argument("--db-path")
    r_list.set_defaults(func=run_run_list)
    r_show = r_sub.add_parser("show")
    r_show.add_argument("--run-id", required=True)
    r_show.add_argument("--db-path")
    r_show.set_defaults(func=run_run_show)

    data = sub.add_parser("data", help="Historical market-data commands")
    data_sub = data.add_subparsers(dest="data_command", required=True)
    csv_import = data_sub.add_parser("import-csv", help="Import timestamped OHLCV bars from CSV")
    csv_import.add_argument("--dataset-id", required=True)
    csv_import.add_argument("--instrument-id", required=True, help="Canonical instrument identity")
    csv_import.add_argument("--provider-symbol", required=True)
    csv_import.add_argument("--provider", default="csv-export")
    csv_import.add_argument("--timeframe", required=True)
    csv_import.add_argument("--csv", required=True, help="CSV file path")
    csv_import.add_argument("--product-type", default="fx_spot")
    csv_import.add_argument("--venue", default="OTC")
    csv_import.add_argument("--base-currency", default="")
    csv_import.add_argument("--quote-currency", default="")
    csv_import.add_argument("--tick-size", type=float, default=0.00001)
    csv_import.add_argument("--quantity-step", type=float, default=0.01)
    csv_import.add_argument("--multiplier", type=float, default=1.0)
    csv_import.add_argument("--db-path")
    csv_import.set_defaults(func=run_dataset_import_csv)

    data_import = data_sub.add_parser(
        "import", help="Validate and import a 5-minute CSV through the research service"
    )
    data_import.add_argument("--dataset-id", required=True)
    data_import.add_argument(
        "--instrument-id", required=True, choices=("XAUUSD", "US30", "US100", "GBPUSD", "EURUSD")
    )
    data_import.add_argument("--timeframe", default="5m")
    data_import.add_argument("--csv", required=True)
    data_import.add_argument(
        "--acknowledge-naive-utc",
        action="store_true",
        help="Accept timestamps without an offset, treating them as UTC",
    )
    data_import.add_argument("--preview", action="store_true", help="Validate only; write nothing")
    data_import.add_argument("--db-path")
    data_import.set_defaults(func=run_data_import)

    session = sub.add_parser("session", help="Five-minute session research commands")
    session_sub = session.add_subparsers(dest="session_command", required=True)
    session_bt = session_sub.add_parser(
        "backtest", help="Run the session experiment and persist it"
    )
    session_bt.add_argument(
        "--instrument-id", default="XAUUSD", choices=("XAUUSD", "US30", "US100", "GBPUSD", "EURUSD")
    )
    session_bt.add_argument("--dataset-id", help="Imported dataset id (omit with --use-fixture)")
    session_bt.add_argument(
        "--use-fixture",
        action="store_true",
        help="Run the labelled deterministic fixture (offline demo)",
    )
    session_bt.add_argument(
        "--model",
        action="append",
        choices=("opening_break", "trend_pullback", "sweep_reclaim"),
        help="Restrict to one or more models (repeatable); defaults to all three",
    )
    session_bt.add_argument(
        "--single-model",
        action="store_true",
        help="Disable auto priority and run only the first --model given",
    )
    session_bt.add_argument(
        "--fill-mode", default="next_open", choices=("next_open", "signal_close")
    )
    session_bt.add_argument("--spread", type=float, default=0.0, help="Quoted spread, price units")
    session_bt.add_argument(
        "--slippage", type=float, default=0.0, help="Slippage per side, price units"
    )
    session_bt.add_argument("--fee", type=float, default=0.0, help="Fee per fill, USD")
    session_bt.add_argument("--units", type=float, default=1.0, help="Fixed units per trade")
    session_bt.add_argument(
        "--risk-usd", type=float, default=0.0, help="Fixed cash risk (enables risk sizing)"
    )
    session_bt.add_argument("--target-r", type=float, default=1.5)
    session_bt.add_argument("--json", action="store_true", help="Print the full report as JSON")
    session_bt.add_argument("--db-path")
    session_bt.set_defaults(func=run_session_backtest)

    bt = sub.add_parser("backtest", help="Run a deterministic synthetic or imported-data backtest")
    bt.add_argument("--seed", type=int, default=42)
    bt.add_argument("--n-flat", type=int, default=180)
    bt.add_argument(
        "--strategy",
        choices=("strat.statarb.pairs", "research.data_validation"),
        default="strat.statarb.pairs",
    )
    bt.add_argument("--dataset-id", action="append", help="Imported dataset id (repeat to combine)")
    bt.add_argument(
        "--pair", nargs=2, metavar=("LEG_A", "LEG_B"), help="Configured pairs strategy symbols"
    )
    bt.add_argument("--db-path", help="Override path to the SQLite database file")
    bt.set_defaults(func=run_backtest)

    session_targets = session_sub.add_parser(
        "select-targets", help="Compare 1R/1.5R/2R/2.5R per model on training bars only"
    )
    session_targets.add_argument(
        "--instrument-id", default="XAUUSD", choices=("XAUUSD", "US30", "US100", "GBPUSD", "EURUSD")
    )
    session_targets.add_argument("--dataset-id")
    session_targets.add_argument("--use-fixture", action="store_true")
    session_targets.add_argument(
        "--model",
        action="append",
        choices=("opening_break", "trend_pullback", "sweep_reclaim"),
    )
    session_targets.add_argument("--single-model", action="store_true")
    session_targets.add_argument(
        "--training-end",
        help="ISO-8601 instant ending the training window (holdout begins here)",
    )
    session_targets.add_argument(
        "--fill-mode", default="next_open", choices=("next_open", "signal_close")
    )
    session_targets.add_argument("--spread", type=float, default=0.0)
    session_targets.add_argument("--slippage", type=float, default=0.0)
    session_targets.add_argument("--fee", type=float, default=0.0)
    session_targets.add_argument("--units", type=float, default=1.0)
    session_targets.add_argument("--json", action="store_true")
    session_targets.add_argument("--db-path")
    session_targets.set_defaults(func=run_target_selection)

    session_export = session_sub.add_parser(
        "export", help="Write a persisted run to trades.csv, report.json and manifest.json"
    )
    session_export.add_argument("run_id", help="Run id printed by 'session backtest'")
    session_export.add_argument(
        "--output-dir", default="exports", help="Directory to write the artefacts into"
    )
    session_export.add_argument("--db-path")
    session_export.set_defaults(func=run_session_export)

    research = sub.add_parser("research", help="Quantitative research commands")
    research_sub = research.add_subparsers(dest="research_command", required=True)

    evaluate_cmd = research_sub.add_parser(
        "evaluate", help="Score a run's trades with a bootstrap interval"
    )
    evaluate_cmd.add_argument("run_id")
    evaluate_cmd.add_argument("--bootstrap", action="store_true", help="Add confidence intervals")
    evaluate_cmd.add_argument("--resamples", type=int, default=1000)
    evaluate_cmd.add_argument("--scheme", choices=("trade", "day"), default="trade")
    evaluate_cmd.add_argument("--seed", type=int, default=7)
    evaluate_cmd.add_argument("--db-path")
    evaluate_cmd.add_argument("--json", action="store_true")
    evaluate_cmd.set_defaults(func=run_research_evaluate)

    mc_cmd = research_sub.add_parser(
        "monte-carlo", help="Resample trades to expose path risk and drawdown dispersion"
    )
    mc_cmd.add_argument("run_id")
    mc_cmd.add_argument("--runs", type=int, default=1000)
    mc_cmd.add_argument("--seed", type=int, default=7)
    mc_cmd.add_argument("--db-path")
    mc_cmd.add_argument("--json", action="store_true")
    mc_cmd.set_defaults(func=run_research_montecarlo)

    sens_cmd = research_sub.add_parser(
        "sensitivity", help="1x/1.5x/2x transaction-cost sensitivity"
    )
    sens_cmd.add_argument("run_id")
    sens_cmd.add_argument("--multipliers", type=float, nargs="+", default=[1.0, 1.5, 2.0])
    sens_cmd.add_argument("--db-path")
    sens_cmd.add_argument("--json", action="store_true")
    sens_cmd.set_defaults(func=run_research_sensitivity)

    verify_cmd = research_sub.add_parser(
        "verify", help="Verify a dataset against an independent reference CSV"
    )
    verify_cmd.add_argument("dataset_id")
    verify_cmd.add_argument("--reference", required=True, help="Independent OHLCV CSV")
    verify_cmd.add_argument("--reference-source", required=True, help="Name of the reference")
    verify_cmd.add_argument("--reference-url")
    verify_cmd.add_argument("--instrument-id", default="XAUUSD")
    verify_cmd.add_argument("--timeframe", default="5m")
    verify_cmd.add_argument("--tolerance", type=float, default=0.05)
    verify_cmd.add_argument("--checked-by", default="")
    verify_cmd.add_argument("--db-path")
    verify_cmd.add_argument("--json", action="store_true")
    verify_cmd.set_defaults(func=run_research_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(LoggingSettings().log_level)
    try:
        code = cast(int, args.func(args))
    except Exception as exc:
        logger.error(
            "cli.command_failed", extra={"command": args.command, "error_type": type(exc).__name__}
        )
        raise
    logger.log(
        logging.INFO if code == 0 else logging.WARNING,
        "cli.command_completed",
        extra={"command": args.command, "exit_code": code},
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
