"""Session-research orchestration: import → spec → strategy → fills → report.

One entry point (`SessionRunService.run`) is shared by the CLI and the API so a
run means exactly one thing. It persists, in one database:

- the run row (status, strategy, dataset id),
- the versioned manifest (config hash, dataset checksums/specs, cost model,
  fill policy, calendar, evaluation bounds),
- the timestamped trade ledger and the per-session ledger,
- the report (status ``completed`` or ``incomplete`` with a reason).

A failure after the run row exists is recorded as ``failed`` with the reason,
never left dangling.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from atos.connectivity.repository import MarketDataRepository
from atos.db.connection import managed_connection
from atos.db.migrate import migrate
from atos.db.repository import RunRepository
from atos.db.spec_repository import ResearchRunRepository, SpecRepository
from atos.domain.bar_validation import is_m5, parse_timeframe
from atos.domain.research_instruments import research_instrument
from atos.domain.sessions import SessionWindow, sessions_by_date
from atos.errors import NotFoundError, RunStateError, ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.session_fixtures import FIXTURE_SOURCE, FixtureBar, mixed_fixture
from atos.research.session_report import compute_report
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    SizingPolicy,
    Trade,
)
from atos.strat.session import STRATEGY_ID, SessionConfig, SessionStrategy
from atos.strat.session.rules import SESSION_MODELS
from atos.strat.session.strategy import validate_session_bar_spacing
from atos.strat.session.studio import Rule, StudioStrategy

logger = logging.getLogger(__name__)

REPORT_STATUSES = ("completed", "incomplete", "failed")


# Sentinel: the run row already exists, so the request is a replay.
_EXISTING = object()


@dataclass(frozen=True)
class SessionRunRequest:
    """Typed input for one session research run."""

    instrument_id: str = "XAUUSD"
    dataset_id: str | None = None
    config: SessionConfig | None = None
    costs: ResearchCosts | None = None
    sizing: SizingPolicy | None = None
    execution: ExecutionPolicy | None = None
    model: str = "auto"
    start: datetime | None = None
    end: datetime | None = None
    use_fixture: bool = False
    # Cut between training and holdout. When set, target selection may only look
    # at trades that both enter and exit before it.
    training_end: datetime | None = None
    rule: Rule | None = None

    def __post_init__(self) -> None:
        if self.rule is not None:
            if self.model != self.rule.key or self.config != SessionConfig(
                instrument_id=self.instrument_id, target_r=self.rule.target_r, stop_max_atr=2.51
            ):
                raise ValidationError("Inconsistent Studio specification")
        elif self.model not in (*SESSION_MODELS, "auto"):
            raise ValidationError(f"model must be one of {(*SESSION_MODELS, 'auto')}")
        if not self.use_fixture and not self.dataset_id:
            raise ValidationError("an imported dataset_id is required (or use_fixture=True)")
        if self.start and self.end and self.start >= self.end:
            raise ValidationError("start must be before end (half-open range)")
        for value in (self.start, self.end, self.training_end):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValidationError("run bounds must be timezone-aware UTC instants")
        if self.training_end is not None:
            if self.start is not None and self.training_end <= self.start:
                raise ValidationError("training_end must fall after the evaluation start")
            if self.end is not None and self.training_end >= self.end:
                raise ValidationError("training_end must fall before the evaluation end")


@dataclass(frozen=True)
class SessionRunResult:
    run_id: str
    status: str
    bars: int
    trades: int
    report: dict[str, Any]
    manifest: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "status": self.status,
            "bars": self.bars,
            "trades": self.trades,
            "report": self.report,
            "manifest": self.manifest,
        }


class SessionRunService:
    """Persisted, deterministic five-minute session research runs."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    # ---- public ----------------------------------------------------------
    def run(self, request: SessionRunRequest) -> SessionRunResult:
        config = request.config or SessionConfig(instrument_id=request.instrument_id)
        if config.instrument_id != request.instrument_id:
            raise ValidationError("config.instrument_id must match the run instrument")
        if not request.rule and request.model != "auto" and request.model not in config.models:
            raise ValidationError(
                f"model '{request.model}' is not enabled by the run configuration"
            )
        migrate(self.db_path)
        bars, spec_info, source_label = self._load_bars(request, config)
        economics = _economics(spec_info, config.timeframe)
        costs = request.costs or ResearchCosts()
        sizing = request.sizing or SizingPolicy()
        execution = request.execution or ExecutionPolicy()
        sessions = self._session_windows(request, bars)
        manifest = self._manifest(
            request=request,
            config=config,
            economics=economics,
            costs=costs,
            sizing=sizing,
            execution=execution,
            sessions=sessions,
            spec=spec_info,
            source_label=source_label,
            bars=bars,
        )
        runs = RunRepository(self.db_path)
        run_id = f"run.{_hash(manifest)[:12]}"
        if self._start_run(run_id, request, config, manifest, spec_info) is _EXISTING:
            # Same inputs, same content hash: this is a replay of a stored result,
            # not a new experiment. Re-running would either duplicate data or
            # silently overwrite history, so return the persisted run instead.
            logger.info("session_run.replayed", extra={"run_id": run_id})
            return self._replay(run_id)
        try:
            result = self._execute(
                run_id=run_id,
                request=request,
                config=config,
                bars=bars,
                economics=economics,
                costs=costs,
                sizing=sizing,
                execution=execution,
                sessions=sessions,
                spec=spec_info,
            )
        except Exception as exc:
            runs.fail(run_id, f"{type(exc).__name__}: {exc}")
            logger.error(
                "session_run.failed", extra={"run_id": run_id, "error_type": type(exc).__name__}
            )
            raise
        runs.finish(
            run_id,
            metadata={
                "trades": result.trades,
                # Persist the bar count: it is the denominator for coverage and
                # the only way a replay can report bars without re-reading data.
                "bars": result.bars,
            },
        )
        return result

    def select_targets(self, request: SessionRunRequest) -> list[dict[str, Any]]:
        """Compare 1R/1.5R/2R/2.5R per model on the training window only.

        Each candidate is a full re-simulation of the training bars, because a
        wider target changes which exit happens; re-pricing the stored trades
        would have to guess the untraded path. Nothing is persisted and the
        holdout is never simulated here.
        """
        from atos.research.target_selection import select_targets

        config = request.config or SessionConfig(instrument_id=request.instrument_id)
        migrate(self.db_path)
        bars, spec_info, _source = self._load_bars(request, config)
        economics = _economics(spec_info, config.timeframe)
        costs = request.costs or ResearchCosts()
        sizing = request.sizing or SizingPolicy()
        execution = request.execution or ExecutionPolicy()
        sessions = self._session_windows(request, bars)

        start = request.start or bars[0].timestamp
        end = (
            request.training_end
            or request.end
            or (bars[-1].timestamp + timedelta(seconds=parse_timeframe(config.timeframe)))
        )
        if request.training_end is not None:
            end = request.training_end
        selected = [bar for bar in bars if start <= bar.timestamp < end]
        if not selected:
            window = f"{start.isoformat()} → {end.isoformat()}"
            raise ValidationError(
                f"training window contains no bars ({window}); data spans "
                f"{bars[0].timestamp.isoformat()} → {bars[-1].timestamp.isoformat()}"
            )
        session_bars = [
            SessionBar(bar.timestamp, bar.open, bar.high, bar.low, bar.close) for bar in selected
        ]
        validate_session_bar_spacing(session_bars, config.timeframe)

        models = (request.model,) if request.model != "auto" else tuple(config.models)

        def simulate_for(target_r: float, model: str) -> list[Trade]:
            cfg = SessionConfig(
                **{**config.to_dict(), "models": (model,), "auto": False, "target_r": target_r}
            )
            simulator = SessionSimulator(
                economics=economics,
                costs=costs,
                sizing=sizing,
                execution=execution,
                timeframe=config.timeframe,
                sessions=sessions,
            )
            return list(simulator.run(session_bars, SessionStrategy(cfg, sessions)).trades)

        results = []
        for model in models:
            # Bind the model explicitly: a late-bound closure would re-select
            # whichever model the loop finished on.
            def simulate(target: float, _model: str = model) -> list[Trade]:
                return simulate_for(target, _model)

            results.append(
                select_targets(
                    model,
                    simulate=simulate,
                    training_end=request.training_end,
                    min_training_trades=config.min_training_trades,
                ).to_dict()
            )
        return results

    def _replay(self, run_id: str) -> SessionRunResult:
        """Rebuild a result object from the persisted run, without re-executing."""
        repository = ResearchRunRepository(self.db_path)
        stored = repository.get_report(run_id)
        if stored is None:
            raise RunStateError(f"run '{run_id}' has no persisted report")
        report = stored["report"]
        manifest_row = repository.get_manifest(run_id) or {}
        run_row = RunRepository(self.db_path).get(run_id) or {}
        metadata = run_row.get("metadata") or {}
        return SessionRunResult(
            run_id=run_id,
            status=str(stored["status"]),
            bars=int(report.get("bars", metadata.get("bars", 0))),
            trades=int(report.get("trade_count", 0)),
            manifest=manifest_row.get("manifest", {}),
            report=report,
        )

    # ---- data ------------------------------------------------------------
    def _load_bars(
        self, request: SessionRunRequest, config: SessionConfig
    ) -> tuple[list[FixtureBar], dict[str, Any], str]:
        if request.use_fixture and request.dataset_id:
            raise ValidationError("a run uses either an imported dataset or a fixture, not both")
        if request.use_fixture:
            bars = mixed_fixture()
            spec = {
                "dataset_id": None,
                "instrument_id": config.instrument_id,
                "source": FIXTURE_SOURCE,
                "source_checksum": _fixture_checksum(bars),
                "timeframe": config.timeframe,
                "first_ts": bars[0].timestamp.isoformat(),
                "last_ts": bars[-1].timestamp.isoformat(),
                "rows": len(bars),
                "quote_currency": "USD",
                "multiplier": research_instrument(config.instrument_id).multiplier,
                "tick_size": research_instrument(config.instrument_id).tick_size,
                "quantity_step": research_instrument(config.instrument_id).quantity_step,
                "minimum_quantity": research_instrument(config.instrument_id).quantity_step,
                "price_basis": "mid",
            }
            return bars, spec, FIXTURE_SOURCE

        assert request.dataset_id is not None
        store = SpecRepository(self.db_path)
        spec_row = store.get_spec(request.dataset_id)
        if spec_row is None:
            # The dataset does not exist (or predates the spec table). Either way
            # the caller must import it: that is "not found", not "bad request".
            raise NotFoundError(f"Dataset not found: {request.dataset_id}")
        spec = spec_row["spec"]
        if spec.get("instrument_id") != config.instrument_id:
            raise ValidationError(
                f"dataset '{request.dataset_id}' is {spec.get('instrument_id')}, not "
                f"{config.instrument_id}; one instrument per run"
            )
        if not is_m5(str(spec.get("timeframe"))):
            raise ValidationError("strat.session.m5 requires a 5m dataset")
        rows = MarketDataRepository(self.db_path).load_bars([request.dataset_id])
        if {row.instrument_id for row in rows} != {config.instrument_id}:
            raise ValidationError("dataset contains mixed instruments; one instrument per run")
        bars = [
            FixtureBar(row.timestamp, row.open, row.high, row.low, row.close, row.volume)
            for row in rows
        ]
        spec = dict(spec)
        spec["rows"] = len(bars)
        spec["first_ts"] = bars[0].timestamp.isoformat()
        spec["last_ts"] = bars[-1].timestamp.isoformat()
        return bars, spec, str(spec.get("source", "csv"))

    def _session_windows(
        self, request: SessionRunRequest, bars: list[FixtureBar]
    ) -> tuple[SessionWindow, ...]:
        from atos.strat.session.strategy import SessionStrategy  # local import for clarity

        return SessionStrategy(SessionConfig(instrument_id=request.instrument_id)).sessions

    # ---- run bookkeeping -------------------------------------------------
    def _manifest(
        self,
        *,
        request: SessionRunRequest,
        config: SessionConfig,
        economics: InstrumentEconomics,
        costs: ResearchCosts,
        sizing: SizingPolicy,
        execution: ExecutionPolicy,
        sessions: tuple[SessionWindow, ...],
        spec: dict[str, Any],
        source_label: str,
        bars: list[FixtureBar],
    ) -> dict[str, Any]:
        first, last = bars[0].timestamp, bars[-1].timestamp
        start = request.start or first
        end = request.end or last + timedelta(seconds=parse_timeframe(config.timeframe))
        return {
            "strategy": "strat.studio.m5" if request.rule else STRATEGY_ID,
            **(
                {
                    "rule": request.rule.model_dump(),
                    "hypothesis": request.rule.hypothesis(),
                    "kill": "Reject nonpositive net expectancy. Below 30 trades is inconclusive.",
                }
                if request.rule
                else {}
            ),
            "strategy_version": "1.0.0",
            "instrument_id": request.instrument_id,
            "model": request.model,
            "timeframe": config.timeframe,
            "config": config.to_dict(),
            "execution": {
                "mode": execution.mode,
                "ambiguous_exit": execution.ambiguous_exit,
                "time_exit_bars": execution.time_exit_bars,
                "max_signal_hold_bars": execution.max_signal_hold_bars,
                "end_of_data": execution.end_of_data,
            },
            "costs": costs.as_dict(),
            "sizing": {
                "mode": sizing.mode,
                **({"fee_policy": "fixed_per_fill_v2"} if sizing.mode == "fixed_risk" else {}),
                "units": sizing.units,
                "risk_usd": sizing.risk_usd,
                "max_exposure_units": sizing.max_exposure_units,
            },
            "economics": {
                "instrument_id": economics.instrument_id,
                "tick_size": economics.tick_size,
                "quantity_step": economics.quantity_step,
                "minimum_quantity": economics.minimum_quantity,
                "multiplier": economics.multiplier,
                "price_basis": economics.price_basis,
            },
            "sessions": [
                {
                    "name": window.name,
                    "timezone": window.timezone,
                    "start": window.start.strftime("%H:%M"),
                    "end": window.end.strftime("%H:%M"),
                }
                for window in sessions
            ],
            "dataset": {
                "dataset_id": spec.get("dataset_id"),
                "source": source_label,
                "source_checksum": spec.get("source_checksum"),
                "rows": spec.get("rows"),
                "spec": spec,
                "is_fixture": source_label == FIXTURE_SOURCE or spec.get("origin") == "synthetic",
            },
            "evaluation": {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "half_open": True,
                "warmup_bars": config.warmup_bars,
            },
        }

    def _start_run(
        self,
        run_id: str,
        request: SessionRunRequest,
        config: SessionConfig,
        manifest: dict[str, Any],
        spec: dict[str, Any],
    ) -> object:
        """Persist the run row, or return ``_EXISTING`` when it is already stored."""
        with managed_connection(self.db_path) as conn:
            existing = conn.execute(
                "SELECT status FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if existing is not None:
            return _EXISTING
        dataset_id = request.dataset_id
        if dataset_id is not None:
            with managed_connection(self.db_path) as conn:
                row = conn.execute(
                    "SELECT dataset_id FROM datasets WHERE dataset_id = ?", (dataset_id,)
                ).fetchone()
            if row is None:
                raise NotFoundError(f"Dataset not found: {dataset_id}")
        RunRepository(self.db_path).start(
            "backtest",
            manifest["strategy"],
            dataset_id=dataset_id,
            run_id=run_id,
            metadata={"model": request.model, "instrument_id": config.instrument_id},
        )
        ResearchRunRepository(self.db_path).save_manifest(run_id, _hash(manifest), manifest)
        return None

    # ---- execution -------------------------------------------------------
    def _execute(
        self,
        *,
        run_id: str,
        request: SessionRunRequest,
        config: SessionConfig,
        bars: list[FixtureBar],
        economics: InstrumentEconomics,
        costs: ResearchCosts,
        sizing: SizingPolicy,
        execution: ExecutionPolicy,
        sessions: tuple[SessionWindow, ...],
        spec: dict[str, Any],
    ) -> SessionRunResult:
        start = request.start or bars[0].timestamp
        end = request.end or (
            bars[-1].timestamp + timedelta(seconds=parse_timeframe(config.timeframe))
        )
        selected = [bar for bar in bars if start <= bar.timestamp < end]
        if not selected:
            raise ValidationError("evaluation window contains no bars")
        if selected[0].timestamp != start and request.start is not None:
            raise ValidationError("evaluation start does not coincide with a bar open")
        session_bars = [
            SessionBar(bar.timestamp, bar.open, bar.high, bar.low, bar.close) for bar in selected
        ]
        validate_session_bar_spacing(session_bars, config.timeframe)

        cfg = config
        if not request.rule and request.model != "auto":
            cfg = SessionConfig(**{**config.to_dict(), "models": (request.model,), "auto": False})
        strategy = (
            StudioStrategy(cfg, sessions, request.rule)
            if request.rule
            else SessionStrategy(cfg, sessions)
        )
        simulator = SessionSimulator(
            economics=economics,
            costs=costs,
            sizing=sizing,
            execution=execution,
            timeframe=config.timeframe,
            sessions=sessions,
        )
        simulation = simulator.run(session_bars, strategy)

        session_ledger = _session_ledger(
            sessions=sessions,
            bars=session_bars,
            trades=simulation.trades,
            expiries=simulation.expiries,
            start=start,
            end=end,
            interval_seconds=parse_timeframe(config.timeframe),
        )
        status = "completed"
        reason: str | None = None
        if simulation.open_position is not None:
            status = "incomplete"
            reason = "position_open_at_end_of_data"
        report = compute_report(
            trades=simulation.trades,
            expiries=simulation.expiries,
            rejections=simulation.rejections,
            ambiguous_bars=simulation.ambiguous_bars,
            max_intrabar_drawdown=simulation.max_intrabar_drawdown,
            sessions=session_ledger,
            suppressed=strategy.audit.suppressed,
            instrument_id=request.instrument_id,
            model=request.model,
            execution_mode=execution.mode,
            run_id=run_id,
        )
        report["status"] = status
        report["status_reason"] = reason
        report["is_fixture"] = (
            spec.get("source") == FIXTURE_SOURCE or spec.get("origin") == "synthetic"
        )
        report["dataset_id"] = spec.get("dataset_id")
        report["dataset_checksum"] = spec.get("source_checksum")
        report["quote_currency"] = spec.get("quote_currency", "USD")
        report["open_position"] = simulation.open_position
        # One transaction for the whole result. Writing the ledger first and the
        # report last left orphaned trades (and sessions) behind if the report
        # write failed, so a "failed" run could still be exported.
        store = ResearchRunRepository(self.db_path)
        with managed_connection(self.db_path) as conn:
            store.save_trades(
                run_id, [trade.to_dict() for trade in simulation.trades], connection=conn
            )
            store.save_sessions(run_id, session_ledger, connection=conn)
            store.save_report(run_id, status, report, connection=conn)
        return SessionRunResult(
            run_id=run_id,
            status=status,
            bars=len(selected),
            trades=len(simulation.trades),
            report=report,
            manifest=_manifest_or_empty(self.db_path, run_id),
        )


def _manifest_or_empty(db_path: Path, run_id: str) -> dict[str, Any]:
    stored = ResearchRunRepository(db_path).get_manifest(run_id)
    return dict(stored["manifest"]) if stored else {}


def _economics(spec: dict[str, Any], timeframe: str) -> InstrumentEconomics:
    tick = spec.get("tick_size")
    step = spec.get("quantity_step")
    minimum = spec.get("minimum_quantity")
    multiplier = spec.get("multiplier")
    if not all(isinstance(value, (int, float)) for value in (tick, step, minimum, multiplier)):
        raise ValidationError("dataset spec is missing instrument economics")
    if not is_m5(timeframe):
        raise ValidationError("strat.session.m5 requires a 5m dataset")
    return InstrumentEconomics(
        instrument_id=str(spec.get("instrument_id")),
        tick_size=float(tick),  # type: ignore[arg-type]
        quantity_step=float(step),  # type: ignore[arg-type]
        minimum_quantity=float(minimum),  # type: ignore[arg-type]
        multiplier=float(multiplier),  # type: ignore[arg-type]
        price_basis=str(spec.get("price_basis", "mid")),
    )


def _session_ledger(
    *,
    sessions: tuple[SessionWindow, ...],
    bars: list[SessionBar],
    trades: list[Trade],
    expiries: list[dict[str, Any]],
    start: datetime,
    end: datetime,
    interval_seconds: int,
) -> list[dict[str, Any]]:
    start_day = start.astimezone(UTC).date()
    end_day = (end - timedelta(seconds=1)).astimezone(UTC).date()
    covered = {bar.timestamp for bar in bars}
    trade_by_session: dict[tuple[str, str], int] = {}
    for trade in trades:
        trade_by_session.setdefault((trade.session_name, trade.session_date), trade.trade_index)
    expiry_by_session: dict[tuple[str, str], list[str]] = {}
    for expiry in expiries:
        expiry_by_session.setdefault((expiry["session_name"], expiry["session_date"]), []).append(
            expiry["reason"]
        )
    ledger: list[dict[str, Any]] = []
    for window, day, open_utc, close_utc in sessions_by_date(sessions, (start_day, end_day)):
        if close_utc <= start or open_utc >= end:
            continue
        day_iso = day.isoformat()
        expected = max(
            0, int((min(close_utc, end) - max(open_utc, start)).total_seconds()) // interval_seconds
        )
        present = sum(
            1
            for slot in range(expected)
            if max(open_utc, start) + timedelta(seconds=slot * interval_seconds) in covered
        )
        coverage = present / expected if expected else 0.0
        key = (window.name, day_iso)
        entry: dict[str, Any] = {
            "session_name": window.name,
            "session_date": day_iso,
            "open_utc": open_utc.isoformat(),
            "close_utc": close_utc.isoformat(),
            "bars": present,
            "expected_bars": expected,
            "coverage": round(coverage, 4),
        }
        if coverage < 0.9:
            entry.update(status="invalid_window", reason="insufficient_bars")
        elif key in trade_by_session:
            entry.update(status="traded", trade_index=trade_by_session[key], reason=None)
        elif key in expiry_by_session:
            entry.update(status="signalled", reason=",".join(expiry_by_session[key]))
        elif _session_was_observed(bars, window, open_utc, close_utc, start, end, interval_seconds):
            entry.update(status="skipped", reason="no_qualifying_setup")
        else:
            entry.update(status="unobserved", reason="no_bars_in_window")
        ledger.append(entry)
    return ledger


def _session_was_observed(
    bars: list[SessionBar],
    window: SessionWindow,
    open_utc: datetime,
    close_utc: datetime,
    start: datetime,
    end: datetime,
    interval_seconds: int,
) -> bool:
    """True when the evaluation window covered this session for at least half its bars.

    Session bars are shared between overlapping windows, so presence of bars is
    not by itself evidence that *this* run evaluated the session; the evaluation
    window has to extend past the session open by enough bars to observe a setup.
    """
    observed_start = max(open_utc, start)
    observed_end = min(close_utc, end)
    if observed_end <= observed_start:
        return False
    covered = int((observed_end - observed_start).total_seconds()) // interval_seconds
    return covered * interval_seconds >= (close_utc - open_utc).total_seconds() / 2


def _fixture_checksum(bars: list[FixtureBar]) -> str:
    digest = hashlib.sha256()
    for bar in bars:
        digest.update(
            f"{bar.timestamp.isoformat()},{bar.open:.10f},{bar.high:.10f},"
            f"{bar.low:.10f},{bar.close:.10f}\n".encode()
        )
    return digest.hexdigest()


def _hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _date_span(bars: list[FixtureBar]) -> tuple[date, date]:
    return bars[0].timestamp.date(), bars[-1].timestamp.date()


__all__ = [
    "REPORT_STATUSES",
    "SessionRunRequest",
    "SessionRunResult",
    "SessionRunService",
]
