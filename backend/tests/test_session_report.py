"""Report aggregation tests: drawdown, ratios, coverage and undefined values.

The brief requires zero denominators to stay undefined rather than becoming a
fake zero, closed-equity and intrabar drawdown to be distinguishable, and
coverage to count distinct session dates with fills over *eligible* dates.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.research.session_report import compute_report, max_closed_drawdown
from atos.research.session_sim import Trade

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def _trade(
    index: int,
    net: float,
    *,
    model="opening_break",
    side="long",
    session="London",
    day="2026-01-05",
):
    """Build a trade whose realised net P&L is exactly ``net``.

    ``Trade.net_pnl`` is (exit_price - entry_price) * sign * quantity *
    multiplier - fees, so the exit price is solved from the requested net with a
    fixed $1 fee per trade. ``exit_reference`` mirrors ``exit_price`` so the
    pre-cost reference gross is ``net + fees``.
    """
    quantity = 1.0
    multiplier = 10.0
    fees = 1.0
    entry_price = 100.0
    per_unit = (net + fees) / (quantity * multiplier)
    exit_price = round(entry_price + per_unit, 10)
    gross = (exit_price - entry_price) * (1.0 if side == "long" else -1.0) * quantity * multiplier
    return Trade(
        trade_index=index,
        instrument_id="XAUUSD",
        model=model,
        side=side,
        session_name=session,
        session_date=day,
        signal_time=START + timedelta(minutes=5 * index),
        entry_time=START + timedelta(minutes=5 * index + 5),
        exit_time=START + timedelta(minutes=5 * index + 10),
        entry_reference=entry_price,
        exit_reference=entry_price
        + gross / (quantity * multiplier) * (1.0 if side == "long" else -1.0),
        entry_price=entry_price,
        exit_price=exit_price,
        stop_price=99.0,
        target_price=101.0,
        quantity=quantity,
        multiplier=multiplier,
        entry_spread=0.0,
        entry_slippage=0.0,
        exit_spread=0.0,
        exit_slippage=0.0,
        fees=fees,
        planned_risk=10.0,
        planned_risk_with_costs=10.0,
        realised_risk=10.0,
        exit_reason="target" if net >= 0 else "stop",
    )


def _report(trades, *, sessions=None, expiries=None, rejections=None, ambiguous=0, suppressed=None):
    return compute_report(
        trades=trades,
        expiries=expiries or [],
        rejections=rejections or [],
        ambiguous_bars=ambiguous,
        max_intrabar_drawdown=None,
        sessions=sessions or [],
        suppressed=suppressed or [],
        instrument_id="XAUUSD",
        model="auto",
        execution_mode="next_open",
        run_id="run.test",
    )


# ---------------------------------------------------------------------------
# Drawdown
# ---------------------------------------------------------------------------


def test_closed_drawdown_is_peak_relative_and_chronological() -> None:
    # Equity path: 0 -> +10 -> +5 -> +15 -> +2. Peak-relative drawdowns are
    # 0, 0, 5, 0, 13.
    trades = [_trade(1, 10.0), _trade(2, -5.0), _trade(3, 10.0), _trade(4, -13.0)]
    worst, curve = max_closed_drawdown(trades)
    assert worst == pytest.approx(13.0)
    assert [point["equity"] for point in curve] == pytest.approx([0.0, 10.0, 5.0, 15.0, 2.0])
    assert [point["drawdown"] for point in curve] == pytest.approx([0.0, 0.0, 5.0, 0.0, 13.0])


def test_closed_drawdown_is_undefined_without_trades() -> None:
    worst, curve = max_closed_drawdown([])
    assert worst is None
    assert curve == [{"trade": 0, "equity": 0.0, "drawdown": 0.0}]


# ---------------------------------------------------------------------------
# Undefined values for zero denominators
# ---------------------------------------------------------------------------


def test_report_leaves_zero_denominators_undefined() -> None:
    report = _report([])
    assert report["trade_count"] == 0
    assert report["profit_factor"] is None
    assert report["win_rate"] is None
    assert report["expectancy_usd"] is None
    assert report["expectancy_r"] is None
    assert report["avg_win"] is None
    assert report["avg_loss"] is None
    assert report["max_closed_drawdown"] is None
    assert report["coverage"] is None


def test_profit_factor_is_undefined_without_losses() -> None:
    report = _report([_trade(1, 10.0), _trade(2, 5.0)])
    assert report["profit_factor"] is None
    assert report["win_rate"] == pytest.approx(1.0)
    assert report["longest_losing_streak"] == 0


def test_profit_factor_and_streak_are_computed() -> None:
    trades = [
        _trade(1, 10.0),
        _trade(2, -5.0),
        _trade(3, -5.0),
        _trade(4, -5.0),
        _trade(5, 20.0),
    ]
    report = _report(trades)
    assert report["gross_profit"] == pytest.approx(30.0)
    assert report["gross_loss"] == pytest.approx(15.0)
    assert report["profit_factor"] == pytest.approx(2.0)
    assert report["longest_losing_streak"] == 3
    assert report["win_rate"] == pytest.approx(0.4)


# ---------------------------------------------------------------------------
# Breakdowns
# ---------------------------------------------------------------------------


def test_breakdowns_group_by_model_side_and_session() -> None:
    trades = [
        _trade(1, 10.0, model="opening_break", side="long", session="London"),
        _trade(2, -4.0, model="sweep_reclaim", side="short", session="NewYork"),
        _trade(3, 6.0, model="opening_break", side="long", session="London"),
    ]
    report = _report(trades)
    assert set(report["by_model"]) == {"opening_break", "sweep_reclaim"}
    assert report["by_model"]["opening_break"]["trades"] == 2
    assert report["by_model"]["opening_break"]["net_pnl"] == pytest.approx(16.0)
    assert set(report["by_side"]) == {"long", "short"}
    assert report["by_session"]["London"]["trades"] == 2
    assert report["by_session"]["NewYork"]["trades"] == 1


# ---------------------------------------------------------------------------
# Session ledger and coverage
# ---------------------------------------------------------------------------

LONDON = "London"
NEWYORK = "NewYork"


def _session(name, day, status, *, bars=78, expected=78):
    return {
        "session_name": name,
        "session_date": day,
        "open_utc": f"{day}T08:00:00+00:00",
        "close_utc": f"{day}T16:30:00+00:00",
        "bars": bars,
        "expected_bars": expected,
        "coverage": round(bars / expected, 4) if expected else 0.0,
        "status": status,
        "reason": None,
    }


def test_unobserved_sessions_are_excluded_from_the_eligible_denominator() -> None:
    sessions = [
        _session(LONDON, "2026-01-05", "traded"),
        _session(NEWYORK, "2026-01-05", "unobserved"),
        _session(LONDON, "2026-01-06", "skipped"),
        _session(LONDON, "2026-01-07", "invalid_window"),
    ]
    report = _report([_trade(1, 10.0, day="2026-01-05")], sessions=sessions)
    assert report["sessions"]["eligible"] == 2  # traded + skipped
    assert report["sessions"]["traded"] == 1
    assert report["sessions"]["skipped"] == 1
    assert report["sessions"]["invalid"] == 1
    assert report["sessions"]["unobserved"] == 1
    # Coverage is traded session-slots / eligible session-slots = 1/2.
    assert report["coverage"] == pytest.approx(0.5)


def test_coverage_per_session_counts_distinct_dates() -> None:
    sessions = [
        _session(LONDON, "2026-01-05", "traded"),
        _session(LONDON, "2026-01-06", "traded"),
        _session(LONDON, "2026-01-07", "skipped"),
        _session(NEWYORK, "2026-01-05", "unobserved"),
    ]
    trades = [_trade(1, 1.0, day="2026-01-05"), _trade(2, 1.0, day="2026-01-06")]
    report = _report(trades, sessions=sessions)
    london = report["sessions"]["by_name"]["London"]
    assert london["eligible"] == 3
    assert london["traded"] == 2
    assert london["coverage"] == pytest.approx(2 / 3)
    assert report["sessions"]["by_name"]["NewYork"]["eligible"] == 0
    assert report["sessions"]["by_name"]["NewYork"]["coverage"] is None


def test_both_session_days_are_reported_separately() -> None:
    sessions = [
        _session(LONDON, "2026-01-05", "traded"),
        _session(NEWYORK, "2026-01-05", "traded"),
        _session(LONDON, "2026-01-06", "traded"),
    ]
    trades = [
        _trade(1, 1.0, day="2026-01-05"),
        _trade(2, 1.0, session=NEWYORK, day="2026-01-05"),
        _trade(3, 1.0, day="2026-01-06"),
    ]
    report = _report(trades, sessions=sessions)
    assert report["sessions"]["both_session_days"] == 1


# ---------------------------------------------------------------------------
# Counters and status surface
# ---------------------------------------------------------------------------


def test_signals_count_entries_expiries_and_rejections() -> None:
    expiries = [{"reason": "gap_expired"}, {"reason": "already_in_position"}]
    rejections = [{"reason": "below_minimum_quantity"}]
    report = _report([_trade(1, 1.0)], expiries=expiries, rejections=rejections)
    assert report["entries"] == 1
    assert report["timeouts"] == 1  # only gap_expired
    assert report["rejects"] == 1
    assert report["signals"] == 4


def test_cost_breakdown_sums_each_cost_type() -> None:
    trade = _trade(1, 10.0)
    trade.entry_spread, trade.exit_spread = 1.5, 1.5
    trade.entry_slippage, trade.exit_slippage = 0.25, 0.25
    report = _report([trade])
    assert report["cost_breakdown"]["spread"] == pytest.approx(3.0)
    assert report["cost_breakdown"]["slippage"] == pytest.approx(0.5)
    assert report["cost_breakdown"]["fees"] == pytest.approx(trade.fees)
    assert report["total_costs"] == pytest.approx(sum(report["cost_breakdown"].values()))


def test_equity_curve_is_monotonic_in_trade_index() -> None:
    trades = [_trade(index, 1.0 * (-1) ** index) for index in range(1, 6)]
    report = _report(trades)
    indexes = [point["trade"] for point in report["equity_curve"]]
    assert indexes == sorted(indexes)
    assert report["equity_curve"][0]["trade"] == 0


def test_intrabar_drawdown_is_reported_separately_from_closed() -> None:
    report = compute_report(
        trades=[_trade(1, -5.0)],
        expiries=[],
        rejections=[],
        ambiguous_bars=2,
        max_intrabar_drawdown=12.5,
        sessions=[],
        suppressed=[],
        instrument_id="XAUUSD",
        model="auto",
        execution_mode="next_open",
        run_id="run.test",
    )
    assert report["max_closed_drawdown"] == pytest.approx(5.0)
    assert report["max_intrabar_drawdown"] == pytest.approx(12.5)
    assert report["ambiguous_bars"] == 2
