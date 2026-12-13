"""Pine parity harness: the machinery, and the honesty of a missing reference.

The real Pine source is not in the repository, so these tests use a synthetic
reference export. They prove the comparison works and — more importantly — that
an absent reference is reported as absent rather than as a pass.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.errors import ValidationError
from atos.research.pine_parity import (
    PINE_UNKNOWNS,
    PineSignal,
    compare,
    parse_pine_signals,
    run_parity,
)

START = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


def _csv(rows: list[str], header: str | None = None) -> bytes:
    head = header or "timestamp,model,side,entry_reference,stop_price,target_price"
    return ("\n".join([head, *rows])).encode()


def _signals(*specs: tuple[datetime, str, str, float]) -> list[PineSignal]:
    return [
        PineSignal(timestamp=ts, model=model, side=side, entry_reference=entry)
        for ts, model, side, entry in specs
    ]


class TestParsing:
    def test_parses_a_well_formed_export(self) -> None:
        payload = _csv(
            [
                "2026-01-05T09:00:00Z,opening_break,long,2650.0,2640.0,2680.0",
                "2026-01-06T14:30:00+00:00,sweep_reclaim,short,2655.5,,",
            ]
        )
        signals = parse_pine_signals(payload)
        assert len(signals) == 2
        assert signals[0].model == "opening_break"
        assert signals[0].stop_price == 2640.0
        assert signals[1].stop_price is None

    def test_sorts_by_timestamp(self) -> None:
        payload = _csv(
            [
                "2026-01-06T09:00:00Z,opening_break,long,1,,",
                "2026-01-05T09:00:00Z,opening_break,long,2,,",
            ]
        )
        signals = parse_pine_signals(payload)
        assert [signal.entry_reference for signal in signals] == [2.0, 1.0]

    def test_missing_columns_are_named(self) -> None:
        with pytest.raises(ValidationError, match="missing columns"):
            parse_pine_signals(b"timestamp,model\n2026-01-05T09:00:00Z,opening_break\n")

    def test_naive_timestamps_are_refused(self) -> None:
        # Assuming UTC would shift every signal silently; a chart timezone is
        # not the same thing as UTC.
        payload = _csv(["2026-01-05T09:00:00,opening_break,long,2650.0,,"])
        with pytest.raises(ValidationError, match="naive timestamp"):
            parse_pine_signals(payload)

    def test_bad_side_is_refused(self) -> None:
        payload = _csv(["2026-01-05T09:00:00Z,opening_break,sideways,2650.0,,"])
        with pytest.raises(ValidationError, match="long/short"):
            parse_pine_signals(payload)

    def test_indicator_columns_are_captured(self) -> None:
        payload = _csv(
            ["2026-01-05T09:00:00Z,opening_break,long,2650.0,,,1.25,0.42"],
            header="timestamp,model,side,entry_reference,stop_price,target_price,ind_atr,ind_eff",
        )
        signal = parse_pine_signals(payload)[0]
        assert signal.indicator_values == {"ind_atr": 1.25, "ind_eff": 0.42}

    def test_empty_body_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="no header"):
            parse_pine_signals(b"")


class TestCompare:
    def test_identical_sets_establish_parity(self) -> None:
        theirs = _signals((START, "opening_break", "long", 100.0))
        ours = _signals((START, "opening_break", "long", 100.0))
        report = compare(theirs, ours, reference="synthetic")
        assert report.status == "compared"
        assert report.mismatches == ()
        assert report.parity_established is True

    def test_a_missing_signal_is_classified(self) -> None:
        theirs = _signals(
            (START, "opening_break", "long", 100.0),
            (START + timedelta(days=1), "sweep_reclaim", "short", 101.0),
        )
        ours = _signals((START, "opening_break", "long", 100.0))
        report = compare(theirs, ours, reference="synthetic")
        assert report.parity_established is False
        assert [mismatch.kind for mismatch in report.mismatches] == ["missing_in_ours"]

    def test_an_extra_signal_is_classified(self) -> None:
        theirs = _signals((START, "opening_break", "long", 100.0))
        ours = _signals(
            (START, "opening_break", "long", 100.0),
            (START + timedelta(days=1), "sweep_reclaim", "short", 101.0),
        )
        report = compare(theirs, ours, reference="synthetic")
        assert [mismatch.kind for mismatch in report.mismatches] == ["extra_in_ours"]

    def test_same_bar_different_side_is_two_mismatches(self) -> None:
        theirs = _signals((START, "opening_break", "long", 100.0))
        ours = _signals((START, "opening_break", "short", 100.0))
        report = compare(theirs, ours, reference="synthetic")
        kinds = sorted(mismatch.kind for mismatch in report.mismatches)
        assert kinds == ["extra_in_ours", "missing_in_ours"]

    def test_a_level_difference_names_the_field(self) -> None:
        theirs = [PineSignal(START, "opening_break", "long", 100.0, stop_price=99.0)]
        ours = [PineSignal(START, "opening_break", "long", 100.0, stop_price=98.5)]
        report = compare(theirs, ours, reference="synthetic")
        assert [mismatch.kind for mismatch in report.mismatches] == ["level"]
        assert "stop_price" in report.mismatches[0].detail

    def test_tolerance_absorbs_rounding_noise(self) -> None:
        theirs = [PineSignal(START, "opening_break", "long", 100.0, stop_price=99.0)]
        ours = [PineSignal(START, "opening_break", "long", 100.0, stop_price=99.0000001)]
        assert compare(theirs, ours, reference="s", tolerance=1e-5).parity_established
        assert not compare(theirs, ours, reference="s", tolerance=1e-9).parity_established

    def test_mismatches_carry_the_unknowns(self) -> None:
        theirs = _signals((START, "opening_break", "long", 100.0))
        ours = _signals()
        report = compare(theirs, ours, reference="synthetic")
        assert report.unknowns == PINE_UNKNOWNS

    def test_tolerance_must_be_positive(self) -> None:
        with pytest.raises(ValidationError, match="tolerance"):
            compare([], [], reference="s", tolerance=0)


class TestRunParity:
    def test_no_export_reports_reference_missing_not_pass(self) -> None:
        # The single most important test in this file: an absent reference must
        # never look like a green result.
        report = run_parity(None, produce_ours=lambda: [])
        assert report.status == "reference_missing"
        assert report.parity_established is False
        assert report.unknowns == PINE_UNKNOWNS

    def test_reference_missing_lists_the_specific_gaps(self) -> None:
        report = run_parity(None, produce_ours=lambda: [])
        payload = report.to_dict()
        assert len(payload["unknowns"]) >= 6
        assert any("ATR" in item for item in payload["unknowns"])
        assert payload["note"]

    def test_with_an_export_it_actually_compares(self) -> None:
        export = _csv(["2026-01-05T09:00:00Z,opening_break,long,100.0,,"])
        report = run_parity(
            export,
            produce_ours=lambda: _signals((START, "opening_break", "long", 100.0)),
        )
        assert report.status == "compared"
        assert report.parity_established is True
        assert report.compared_signals == 1

    def test_an_export_with_no_matching_signals_fails_parity(self) -> None:
        export = _csv(["2026-01-05T09:00:00Z,opening_break,long,100.0,,"])
        report = run_parity(export, produce_ours=lambda: _signals())
        assert report.parity_established is False

    def test_report_serialises_without_leaking_objects(self) -> None:
        import json

        report = run_parity(None, produce_ours=lambda: [])
        json.dumps(report.to_dict())
