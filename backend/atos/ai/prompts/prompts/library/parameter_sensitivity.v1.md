---
name: parameter_sensitivity
version: 1
description: Analyze parameter sensitivity for a strategy
tags: research, optimization
parameters: strategy, param_name, param_values, metrics_per_value
---
Analyze sensitivity of {strategy} to parameter {param_name}.

**Values tested:** {param_values}
**Metrics per value:** {metrics_per_value}

Identify:
1. Stability regions vs cliff edges
2. Optimal range with confidence
3. Overfitting indicators
4. Robustness recommendation

Output JSON: stable_range, optimal, cliff_edges[], overfitting_risk (LOW/MEDIUM/HIGH), recommendation.