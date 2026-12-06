"""Position sizing and portfolio risk limits.

The #1 reason new options traders blow up is size, not strategy. These rules
make sure no single trade (or cluster of trades) can do serious damage.
"""
from __future__ import annotations

import math

from .config import SETTINGS
from .db import connect


def open_risk() -> float:
    """Sum of max loss across open trades of the current variant."""
    with connect() as c:
        row = c.execute("SELECT COALESCE(SUM(max_loss),0) FROM trades "
                        "WHERE status IN ('open','pending_open') AND variant=?", (SETTINGS.variant,)).fetchone()
    return float(row[0])


def open_tickers() -> dict[str, int]:
    with connect() as c:
        rows = c.execute("SELECT ticker, COUNT(*) FROM trades WHERE status IN ('open','pending_open') "
                         "AND variant=? GROUP BY ticker", (SETTINGS.variant,)).fetchall()
    return {r[0]: r[1] for r in rows}


def size(max_loss_per_contract: float, equity: float | None = None) -> dict:
    """How many contracts fit the per-trade and portfolio risk budgets."""
    equity = equity or SETTINGS.account_size
    if max_loss_per_contract <= 0 or math.isinf(max_loss_per_contract):
        return {"contracts": 0, "reason": "undefined or zero risk"}
    per_trade_budget = equity * SETTINGS.max_risk_per_trade
    remaining_total = equity * SETTINGS.max_total_risk - open_risk()
    budget = min(per_trade_budget, remaining_total)
    n = int(budget // max_loss_per_contract)
    reason = "ok"
    if n == 0:
        if remaining_total < max_loss_per_contract:
            reason = f"portfolio risk limit reached (${open_risk():,.0f} already at risk)"
        else:
            reason = (f"1 contract risks ${max_loss_per_contract:,.0f} > "
                      f"{SETTINGS.max_risk_per_trade:.0%} of ${equity:,.0f} (${per_trade_budget:,.0f})")
    return {"contracts": n, "budget": round(budget, 2), "reason": reason}


def allowed_ticker(ticker: str) -> bool:
    return open_tickers().get(ticker, 0) < SETTINGS.max_positions_per_ticker
