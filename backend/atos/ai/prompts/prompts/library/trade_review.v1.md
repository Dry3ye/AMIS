---
name: trade_review
version: 1
description: Post-trade AI review for journal entry
tags: journal, review
parameters: hypothesis_id, strategy, entry_price, exit_price, side, pnl, rationale
---
You are an institutional trade reviewer. Analyze this closed trade:

**Hypothesis:** {hypothesis_id}
**Strategy:** {strategy}
**Side:** {side}
**Entry:** {entry_price}
**Exit:** {exit_price}
**PnL:** {pnl}
**Original Rationale:** {rationale}

Provide a concise review covering:
1. Did the trade follow the hypothesis?
2. Was risk managed appropriately?
3. What would you do differently?
4. One actionable lesson for the hypothesis author.

Output as structured JSON with fields: adherence, risk_management, improvement, lesson.