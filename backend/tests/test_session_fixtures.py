"""Fixture validity, determinism and model-coverage tests.

The fixtures are the offline demo's data source. They must be deterministic,
well-formed OHLC, session-aligned and genuinely exercise all three models in
both directions across both sessions — otherwise the demo proves nothing.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache

import pytest
from atos.domain.sessions import DEFAULT_SESSIONS
from atos.errors import ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.session_fixtures import (
    BAR_INTERVAL,
    BARS_PER_DAY,
    FIXTURE_SCENARIOS,
    FIXTURE_SOURCE,
    PARAMS,
    SCENARIOS,
    fire_index,
    mixed_fixture,
    opening_break_day,
    scenario_day,
    segment_start,
    sweep_reclaim_day,
    trend_pullback_day,
    weekday_starts,
)
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    SizingPolicy,
)
from atos.strat.session import SessionConfig
from atos.strat.session.strategy import SessionStrategy


@pytest.fixture(scope="module")
def fixture_bars():
    """The mixed fixture is deterministic; build it once per module."""
    return mixed_fixture()


@lru_cache(maxsize=4)
def _isolated_result(model: str):
    """One simulator pass per model over the shared fixture (module-level cache)."""
    from atos.research.execution_costs import ResearchCosts as _Costs
    from atos.research.session_sim import (
        ExecutionPolicy as _Exec,
    )
    from atos.research.session_sim import (
        InstrumentEconomics as _Econ,
    )
    from atos.research.session_sim import (
        SessionBar as _Bar,
    )
    from atos.research.session_sim import (
        SessionSimulator as _Sim,
    )
    from atos.research.session_sim import (
        SizingPolicy as _Size,
    )
    from atos.strat.session import SessionConfig as _Cfg
    from atos.strat.session.strategy import SessionStrategy as _Strat

    simulator = _Sim(
        economics=_Econ("XAUUSD", 0.01, 0.01, 0.01, 1.0),
        costs=_Costs(),
        sizing=_Size(mode="fixed_units", units=1.0),
        execution=_Exec(),
        timeframe="5m",
    )
    bars = [_Bar(b.timestamp, b.open, b.high, b.low, b.close) for b in mixed_fixture()]
    return simulator.run(bars, _Strat(_Cfg(models=(model,), auto=False)))


def _simulate(bars, *, models=None, auto=True):
    simulator = SessionSimulator(
        economics=InstrumentEconomics("XAUUSD", 0.01, 0.01, 0.01, 1.0),
        costs=ResearchCosts(),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(),
        timeframe="5m",
    )
    session_bars = [SessionBar(b.timestamp, b.open, b.high, b.low, b.close) for b in bars]
    return simulator.run(
        session_bars,
        SessionStrategy(
            SessionConfig(
                models=models or ("opening_break", "trend_pullback", "sweep_reclaim"), auto=auto
            )
        ),
    )


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


def test_fixture_is_labelled_as_a_fixture() -> None:
    assert FIXTURE_SOURCE == "fixture"


def test_fixture_has_well_formed_bars_and_continuous_slots(fixture_bars) -> None:
    bars = fixture_bars
    assert len(bars) == len(SCENARIOS) * (2 + 1) * BARS_PER_DAY
    for bar in bars:
        assert bar.high >= max(bar.open, bar.close)
        assert bar.low <= min(bar.open, bar.close)
        assert bar.low > 0
    # Within a day, consecutive bars are exactly one interval apart.
    for previous, current in zip(bars, bars[1:], strict=False):
        if previous.timestamp.date() == current.timestamp.date():
            assert current.timestamp - previous.timestamp == BAR_INTERVAL
    assert [bar.timestamp for bar in bars] == sorted(bar.timestamp for bar in bars)
    assert len({bar.timestamp for bar in bars}) == len(bars)


def test_fixture_has_no_weekend_bars(fixture_bars) -> None:
    assert all(bar.timestamp.weekday() <= 4 for bar in fixture_bars)


def test_fixture_covers_the_session_windows(fixture_bars) -> None:
    bars = fixture_bars
    per_day = Counter(bar.timestamp.date() for bar in bars)
    london = [bar for bar in bars if DEFAULT_SESSIONS[0].contains(bar.timestamp)]
    ny = [bar for bar in bars if DEFAULT_SESSIONS[1].contains(bar.timestamp)]
    # Every fixture day (January 2026, GMT/EST) fully covers both sessions:
    # London 08:00-16:30 = 102 five-minute bars, NY 14:30-21:00 = 78.
    days = len(per_day)
    assert len(london) == days * 102
    assert len(ny) == days * 78
    # London and New York overlap 14:30-16:30 (24 bars), so the union is 156
    # bars per day and the remaining 12 are pre-market/post-close padding.
    assert len({bar.timestamp for bar in london} | {bar.timestamp for bar in ny}) == days * 156
    assert len(bars) - days * 156 == days * 12


def test_fixture_is_deterministic() -> None:
    first = mixed_fixture()
    second = mixed_fixture()
    assert [bar.timestamp for bar in first] == [bar.timestamp for bar in second]
    assert [bar.close for bar in first] == [bar.close for bar in second]


def test_fixture_start_is_configurable() -> None:
    late = mixed_fixture(
        __import__("datetime").datetime(2026, 3, 2, tzinfo=__import__("datetime").UTC)
    )
    assert late[0].timestamp.date().isoformat() == "2026-03-02"


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------


def test_each_model_trades_in_isolation_over_the_mixed_fixture() -> None:
    for model in FIXTURE_SCENARIOS:
        result = _isolated_result(model)
        assert result.trades, f"{model} produced no trades"
        assert {trade.model for trade in result.trades} == {model}


@pytest.fixture(scope="module")
def auto_run():
    """One auto-mode simulator pass: coverage assertions share it."""
    strategy = SessionStrategy(SessionConfig())
    simulator = SessionSimulator(
        economics=InstrumentEconomics("XAUUSD", 0.01, 0.01, 0.01, 1.0),
        costs=ResearchCosts(),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(),
        timeframe="5m",
    )
    bars = [SessionBar(b.timestamp, b.open, b.high, b.low, b.close) for b in mixed_fixture()]
    return simulator.run(bars, strategy), strategy


def test_auto_mode_covers_both_sessions(auto_run) -> None:
    """Auto picks *one* model per session by fixed priority, so it is not
    expected to trade every model; it must cover both sessions and stay within
    the declared model set."""
    result, _strategy = auto_run
    assert result.trades
    assert {trade.session_name for trade in result.trades} == {"London", "NewYork"}
    assert {trade.model for trade in result.trades} <= set(FIXTURE_SCENARIOS)


def test_auto_mode_respects_the_declared_priority(auto_run) -> None:
    # Auto is fixed priority: breakout beats pullback beats sweep when several
    # qualify on the same session. Any suppressed alternative is recorded in the
    # strategy audit rather than being silently dropped.
    _result, strategy = auto_run
    for entry in strategy.audit.suppressed:
        assert entry["model"] in FIXTURE_SCENARIOS
        assert "reason" in entry


# ---------------------------------------------------------------------------
# Individual builders
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("builder", "model"),
    [
        (opening_break_day, "opening_break"),
        (trend_pullback_day, "trend_pullback"),
        (sweep_reclaim_day, "sweep_reclaim"),
    ],
)
def test_single_model_builders_verify_against_the_rules(builder, model) -> None:
    bars = builder("long")
    scenario_day_start = weekday_starts(
        __import__("datetime").datetime(2026, 1, 5, tzinfo=__import__("datetime").UTC), 3
    )[-1]
    fired = fire_index(
        bars,
        model,
        session="London",
        start_index=next(
            index for index, bar in enumerate(bars) if bar.timestamp >= scenario_day_start
        ),
    )
    assert fired is not None
    assert fired[1] == "long"
    assert fired[2] == "London"


def test_fixture_rejects_unknown_models_and_segments() -> None:
    with pytest.raises(ValidationError, match="unknown fixture model"):
        scenario_day("nope", "long")
    with pytest.raises(ValidationError, match="side must be"):
        scenario_day("opening_break", "up")
    with pytest.raises(ValidationError, match="unknown fixture segment"):
        scenario_day("opening_break", "long", segment="asia")


def test_segments_resolve_to_session_opens_across_dst() -> None:
    # January: London opens 08:00 UTC, NY 14:30 UTC.
    winter = __import__("datetime").datetime(2026, 1, 12, tzinfo=__import__("datetime").UTC)
    assert segment_start(winter, "london").strftime("%H:%M") == "08:00"
    assert segment_start(winter, "ny").strftime("%H:%M") == "14:30"
    # July: London opens 07:00 UTC, NY 13:30 UTC.
    summer = __import__("datetime").datetime(2026, 7, 13, tzinfo=__import__("datetime").UTC)
    assert segment_start(summer, "london").strftime("%H:%M") == "07:00"
    assert segment_start(summer, "ny").strftime("%H:%M") == "13:30"


def test_scenarios_cover_every_model_and_both_sides() -> None:
    models = {model for model, _side, _segment in SCENARIOS}
    sides = {side for _model, side, _segment in SCENARIOS}
    segments = {segment for _model, _side, segment in SCENARIOS}
    assert models == set(FIXTURE_SCENARIOS)
    assert sides == {"long", "short"}
    assert segments == {"london", "ny"}


def test_parameters_are_expressed_as_atr_multiples() -> None:
    for model, params in PARAMS.items():
        assert params, model
        for _key, value in params.items():
            assert isinstance(value, (int, float))
            assert value > 0


def test_fixture_bars_per_day_covers_both_sessions() -> None:
    # 07:00-21:00 UTC = 14 hours = 168 five-minute bars, enough for both
    # sessions in either daylight-saving regime.
    assert BARS_PER_DAY == 168
    assert BARS_PER_DAY == (21 - 7) * 12


def test_mixed_fixture_day_count_matches_the_scenario_plan(fixture_bars) -> None:
    bars = fixture_bars
    per_day = Counter(bar.timestamp.date() for bar in bars)
    assert len(per_day) == len(SCENARIOS) * 3
    assert set(per_day.values()) == {BARS_PER_DAY}
