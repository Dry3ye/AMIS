"""Pre-registered hypotheses for the three session models (ADR-005 §1).

ADR-005 requires a hypothesis *before* data work, with a claim, mechanism, exact
signal, metric, cost model, kill criteria and regime clause. The models in
``strat/session`` were implemented before these records existed, which the M5
reconciliation flagged. They are written now from the brief's model table and
the code's actual thresholds, so they describe what the code does rather than
what it was hoped to do.

Two honesty constraints shape every record below:

* The thresholds come from the brief's prose. The original Pine source is not in
  the repository, so these are *our* implementation of a described rule, not a
  verified match to the original. The claim is therefore about the rule as
  implemented.
* Every kill criterion is measurable from an evaluation report. "Does not work"
  is not a kill criterion.
"""

from __future__ import annotations

from atos.domain.research_protocol import HypothesisRecord

COST_MODEL = "spread 0.30 + slippage 0.05/side + fee 0.05/fill (ResearchCosts v1)"

_COMMON_SCOPE = (
    "XAUUSD / US30 / US100, 5-minute bars, London 08:00-16:30 and New York "
    "09:30-16:00 exchange-local weekdays, one position per instrument, "
    "next-open fills with adverse costs"
)

_COMMON_REGIME = (
    "Liquid cash-session hours with normal volatility. ATR is not required to be "
    "inside any band, but a period where the average 14-bar ATR is below the "
    "instrument tick size makes every threshold meaningless and voids the test. "
    "Trend regimes dominate trend-pullback; range regimes dominate sweep-reclaim."
)


OPENING_BREAK = HypothesisRecord(
    hypothesis_id="H-2026-001-v1",
    claim=(
        "A decisive break of the prior 48-bar range during session bars 4-15, "
        "with an aligned bar body of at least 0.65 ATR, continues far enough to "
        "pay its costs more often than chance."
    ),
    mechanism=(
        "The first hour of a cash session concentrates order flow. When price "
        "clears a well-established range by a small buffer and closes strongly "
        "in that direction, resting stop orders beyond the boundary are filled "
        "and the resulting imbalance tends to persist for the remainder of the "
        "session."
    ),
    scope=_COMMON_SCOPE,
    signal=(
        "bars 4-15 of the session; prior close inside the boundary; close beyond "
        "prior 48-bar range by 0.05 ATR; aligned body >= 0.65 ATR; bar span "
        "<= 2.5 ATR; stop at the range edge + 0.15 ATR, floored at 0.7 ATR, "
        "rejected above 2.5 ATR; target per selected R"
    ),
    metric=(
        "net P&L after costs, expectancy in R, profit factor, and coverage "
        "(traded session dates / eligible session dates)"
    ),
    cost_model=COST_MODEL,
    kill_criteria=(
        "profit factor below 1.0 after costs over a full walk-forward test set",
        "expectancy at or below 0.0 R after costs across at least 30 closed trades",
        "coverage below 0.05 on a verified dataset with no data-quality warnings",
    ),
    regime_assumptions=_COMMON_REGIME,
    phase="explore",
    instrument_ids=("XAUUSD", "US30", "US100"),
    notes=(
        "Deferred experiment: confirmed retest after the breakout. Not "
        "implemented; the baseline takes the first qualifying breakout."
    ),
)


TREND_PULLBACK = HypothesisRecord(
    hypothesis_id="H-2026-002-v1",
    claim=(
        "Within an established intraday trend, a pullback that touches the 20-period "
        "EMA and then breaks the prior bar's extreme in the trend direction "
        "resumes at a favourable price relative to the risk placed at the "
        "three-bar extreme."
    ),
    mechanism=(
        "Trend persistence with mean reversion at the short moving average: "
        "participants who missed the initial move add on the pullback, and the "
        "touch plus reclaim marks where sellers (or buyers) failed. Risk is "
        "defined by the pullback extreme, which is close to the entry, so the "
        "trade's reward-to-risk is structurally better than chasing the trend."
    ),
    scope=_COMMON_SCOPE,
    signal=(
        "prior 12-bar efficiency >= 0.30; prior EMA20/50 separation >= 0.25 ATR; "
        "aligned trend and EMA20 slope; bar touches EMA20 within tolerance; close "
        "breaks prior bar high (long) or low (short); aligned body >= 0.25 ATR; "
        "stop at three-bar extreme + 0.15 ATR, floored at 0.7 ATR, rejected above "
        "2.5 ATR"
    ),
    metric=(
        "net P&L after costs, expectancy in R, profit factor, and the share of "
        "qualifying setups that were suppressed by Auto priority"
    ),
    cost_model=COST_MODEL,
    kill_criteria=(
        "profit factor below 1.0 after costs over a full walk-forward test set",
        "expectancy at or below 0.0 R after costs across at least 30 closed trades",
        "fewer than 30 qualifying observations on a verified dataset, which makes "
        "the test inconclusive rather than passed",
    ),
    regime_assumptions=_COMMON_REGIME,
    phase="explore",
    instrument_ids=("XAUUSD", "US30", "US100"),
    notes=(
        "This model produced zero trades under Auto on the 2026 fixture because "
        "opening break fires first in the priority order. That is the priority "
        "order working, not evidence about the model. It must be evaluated in "
        "isolation. Deferred experiment: completed higher-timeframe trend filter."
    ),
)


SWEEP_RECLAIM = HypothesisRecord(
    hypothesis_id="H-2026-003-v1",
    claim=(
        "A sweep beyond the prior 12-bar extreme that fails and closes back "
        "inside the range, from a discount (longs) or premium (shorts) position, "
        "reverts far enough to pay costs more often than chance."
    ),
    mechanism=(
        "Stop runs and liquidity grabs: a wick beyond a visible extreme triggers "
        "resting orders, and if the bar closes back inside the prior range the "
        "pierce was liquidity, not information. Entering on the reclaim puts the "
        "stop beyond the sweep wick, a natural invalidation point, with the "
        "target in the opposing side of the range."
    ),
    scope=_COMMON_SCOPE,
    signal=(
        "12-bar efficiency < 0.30; pierce prior extreme by more than 0.05 ATR; "
        "reclaim with a directional close in discount (long) or premium (short); "
        "bar span <= 2.5 ATR; stop at the sweep wick + 0.15 ATR, floored at "
        "0.7 ATR, rejected above 2.5 ATR"
    ),
    metric="net P&L after costs, expectancy in R, profit factor, and win rate",
    cost_model=COST_MODEL,
    kill_criteria=(
        "profit factor below 1.0 after costs over a full walk-forward test set",
        "expectancy at or below 0.0 R after costs across at least 30 closed trades",
        "a stop-out rate above 80% with a fixed 1.5R target, which means the "
        "reclaim is not holding",
    ),
    regime_assumptions=_COMMON_REGIME,
    phase="explore",
    instrument_ids=("XAUUSD", "US30", "US100"),
    notes="Deferred experiment: displacement after the reclaim.",
)


RECORDS: tuple[HypothesisRecord, ...] = (OPENING_BREAK, TREND_PULLBACK, SWEEP_RECLAIM)

# Map each implemented model id to the hypothesis that pre-registers it. A test
# asserts this covers every model in ``strat.session.config.MODELS``, so a new
# model cannot ship without a hypothesis record (ADR-005 compliance).
BY_MODEL: dict[str, HypothesisRecord] = {
    "opening_break": OPENING_BREAK,
    "trend_pullback": TREND_PULLBACK,
    "sweep_reclaim": SWEEP_RECLAIM,
}


def hypothesis_for(model: str) -> HypothesisRecord:
    """Return the pre-registered hypothesis for an implemented model."""
    try:
        return BY_MODEL[model]
    except KeyError as exc:
        from atos.errors import ValidationError

        raise ValidationError(
            f"model '{model}' has no pre-registered hypothesis (ADR-005); "
            f"expected one of {', '.join(sorted(BY_MODEL))}"
        ) from exc


def records() -> tuple[HypothesisRecord, ...]:
    return RECORDS
