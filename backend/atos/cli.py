"""ATOS command-line interface."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import cast

from atos.config import LoggingSettings, current_settings
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.observability import configure_logging
from atos.services.backtest import BacktestService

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


def run_backtest(args: argparse.Namespace) -> int:
    """Run a deterministic synthetic-pairs backtest and print the metric stack.

    The run is persisted and journalled exactly like an API-triggered backtest,
    so `atos run list` shows it afterwards.
    """
    result = BacktestService(current_settings()).run(seed=args.seed, n_flat=args.n_flat)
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

    bt = sub.add_parser("backtest", help="Run a deterministic synthetic-pairs backtest")
    bt.add_argument("--seed", type=int, default=42)
    bt.add_argument("--n-flat", type=int, default=180)
    bt.set_defaults(func=run_backtest)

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
