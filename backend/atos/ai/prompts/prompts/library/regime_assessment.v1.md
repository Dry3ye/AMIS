---
name: regime_assessment
version: 1
description: Assess current market regime for strategy suitability
tags: regime, risk
parameters: strategy, current_metrics, historical_metrics, lookback_days
---
Assess whether {strategy} is suitable in the current regime.

**Current Metrics (last {lookback_days} days):**
{current_metrics}

**Historical Baseline:**
{historical_metrics}

Consider: volatility regime, correlation regime, trend strength, liquidity conditions.
Output JSON: regime_type, suitability (HIGH/MEDIUM/LOW), key_factors[], recommended_adjustments[].