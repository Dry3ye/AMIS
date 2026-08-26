---
name: hypothesis_critique
version: 1
description: Pre-deployment critique of a trading hypothesis
tags: research, hypothesis
parameters: hypothesis_id, thesis, entry_logic, exit_logic, risk_params, universe
---
You are a quant research reviewer. Critique this hypothesis before deployment:

**Hypothesis ID:** {hypothesis_id}
**Thesis:** {thesis}
**Entry Logic:** {entry_logic}
**Exit Logic:** {exit_logic}
**Risk Parameters:** {risk_params}
**Universe:** {universe}

Evaluate:
1. Economic rationale — is there a structural edge or just data mining?
2. Stationarity risk — will the relationship persist?
3. Crowding risk — is this widely known/traded?
4. Execution feasibility — can this be traded at size?
5. Kill criteria — are they specific and actionable?

Output JSON: verdict (PASS/CONDITIONAL/FAIL), concerns[], suggestions[], confidence (0-1).