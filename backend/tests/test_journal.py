"""Tests for ATOS Journal (Phase 10)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from atos.journal.store import (
    JournalStore,
    TradeJournalEntry,
    RunJournalEntry,
    build_trade_entries_from_fills,
    build_run_entry_from_metrics,
)
from atos.research.metrics import Metrics


# Shared temp directory for tests that need file persistence
_test_tmp_dir: tempfile.TemporaryDirectory | None = None


def get_test_tmp() -> Path:
    global _test_tmp_dir
    if _test_tmp_dir is None:
        _test_tmp_dir = tempfile.TemporaryDirectory()
    return Path(_test_tmp_dir.name)


def cleanup_test_tmp() -> None:
    global _test_tmp_dir
    if _test_tmp_dir:
        try:
            _test_tmp_dir.cleanup()
        except Exception:
            pass
        _test_tmp_dir = None


def test_trade_journal_entry():
    entry = TradeJournalEntry(
        run_id="run_123",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        symbol="XAUUSD",
        side="buy",
        entry_price=1800.0,
        exit_price=1810.0,
        quantity=1.0,
        pnl=10.0,
        rationale="z-score entry",
    )
    assert entry.run_id == "run_123"
    assert entry.pnl == 10.0
    assert entry.entry_type.value == "trade_review"


def test_run_journal_entry():
    entry = RunJournalEntry(
        run_id="run_123",
        strategy="strat.statarb.pairs",
        run_type="backtest",
        status="completed",
        started_at="2024-01-01T00:00:00",
        finished_at="2024-01-01T01:00:00",
        total_trades=6,
        total_pnl=101.45,
        expectancy=16.91,
        win_rate=0.167,
        profit_factor=2.23,
        sharpe=0.21,
        max_drawdown=82.17,
        turnover=600.0,
    )
    assert entry.run_id == "run_123"
    assert entry.total_trades == 6
    assert entry.entry_type.value == "run_summary"


def test_journal_store_add_and_get_trade():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "journal_trade.db"
    store = JournalStore(db)

    entry = TradeJournalEntry(
        run_id="run_123",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        symbol="XAUUSD",
        side="buy",
        entry_price=1800.0,
        exit_price=1810.0,
        quantity=1.0,
        pnl=10.0,
        rationale="test trade",
    )
    store.add_trade(entry)

    results = store.get_by_run("run_123")
    assert len(results) == 1
    assert results[0]["run_id"] == "run_123"
    assert results[0]["symbol"] == "XAUUSD"
    assert results[0]["pnl"] == 10.0


def test_journal_store_add_and_get_run():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "journal_run.db"
    store = JournalStore(db)

    entry = RunJournalEntry(
        run_id="run_123",
        strategy="strat.statarb.pairs",
        run_type="backtest",
        status="completed",
        started_at="2024-01-01T00:00:00",
        finished_at="2024-01-01T01:00:00",
        total_trades=6,
        total_pnl=101.45,
        expectancy=16.91,
        win_rate=0.167,
        profit_factor=2.23,
        sharpe=0.21,
        max_drawdown=82.17,
        turnover=600.0,
    )
    store.add_run(entry)

    results = store.get_by_run("run_123")
    assert len(results) == 1
    assert results[0]["run_id"] == "run_123"
    assert results[0]["total_trades"] == 6
    assert results[0]["total_pnl"] == 101.45


def test_journal_store_get_by_hypothesis():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "journal_hyp.db"
    store = JournalStore(db)

    entry1 = TradeJournalEntry(
        run_id="run_1",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        symbol="XAUUSD",
        side="buy",
        entry_price=1800.0,
        exit_price=1810.0,
        quantity=1.0,
        pnl=10.0,
    )
    entry2 = TradeJournalEntry(
        run_id="run_2",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        symbol="XAGUSD",
        side="sell",
        entry_price=20.0,
        exit_price=19.5,
        quantity=10.0,
        pnl=5.0,
    )
    entry3 = TradeJournalEntry(
        run_id="run_3",
        hypothesis_id="hyp.other.v1",
        strategy="strat.statarb.pairs",
        symbol="EURUSD",
        side="buy",
        entry_price=1.1,
        exit_price=1.105,
        quantity=10000.0,
        pnl=50.0,
    )
    store.add_trade(entry1)
    store.add_trade(entry2)
    store.add_trade(entry3)

    results = store.get_by_hypothesis("hyp.test.v1")
    assert len(results) == 2
    for r in results:
        assert r["hypothesis_id"] == "hyp.test.v1"


def test_journal_store_search():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "journal_search.db"
    store = JournalStore(db)

    entry = TradeJournalEntry(
        run_id="run_123",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        symbol="XAUUSD",
        side="buy",
        entry_price=1800.0,
        exit_price=1810.0,
        quantity=1.0,
        pnl=10.0,
        rationale="z-score entry on gold",
    )
    store.add_trade(entry)

    results = store.search("gold", limit=10)
    assert len(results) == 1
    assert "gold" in results[0]["rationale"].lower()


def test_build_trade_entries_from_fills():
    fills = [
        ("plan_1", "XAUUSD", "sell", 1810.0, 1.0),
        ("plan_2", "XAGUSD", "buy", 20.0, 50.0),
        ("plan_3", "XAUUSD", "buy", 1800.0, 1.0),
        ("plan_4", "XAGUSD", "sell", 19.5, 50.0),
    ]
    entries = build_trade_entries_from_fills(
        run_id="run_123",
        hypothesis_id="hyp.test.v1",
        strategy="strat.statarb.pairs",
        fills=fills,
        rationale="stat arb entry",
    )
    assert len(entries) == 2  # two round trips (one per symbol)
    for e in entries:
        assert e.run_id == "run_123"
        assert e.hypothesis_id == "hyp.test.v1"
        assert e.strategy == "strat.statarb.pairs"


def test_build_run_entry_from_metrics():
    metrics = Metrics(
        trade_count=6,
        total_pnl=101.45,
        expectancy=16.91,
        win_rate=0.167,
        payoff_ratio=11.17,
        profit_factor=2.23,
        sharpe=0.21,
        max_drawdown=82.17,
        turnover=600.0,
    )
    entry = build_run_entry_from_metrics(
        run_id="run_123",
        strategy="strat.statarb.pairs",
        run_type="backtest",
        status="completed",
        started_at="2024-01-01T00:00:00",
        finished_at="2024-01-01T01:00:00",
        metrics=metrics,
    )
    assert entry.run_id == "run_123"
    assert entry.total_trades == 6
    assert entry.total_pnl == 101.45
    assert entry.sharpe == 0.21


def teardown_module():
    cleanup_test_tmp()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])