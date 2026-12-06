"""Trade manager: open ideas, track fills, mark positions, enforce exits.

Exit rules (from config): mechanical management is a big part of the edge.
  Credit trades: take profit at 50% of max profit, stop at 2x the credit,
                 close at 21 DTE (gamma risk grows fast near expiry).
  Debit trades:  take profit at 75% of max profit, stop at 50% of the debit,
                 close at 21 DTE.
"""
from __future__ import annotations

import json
import math

from . import data, journal
from .broker.base import Broker
from .config import SETTINGS


def place(idea, broker: Broker, contracts: int | None = None, thesis: str = "",
          limit_price: float | None = None) -> dict:
    """Send an idea (from scanner) to the broker and journal it."""
    pos = idea.position
    n = contracts or idea.sizing.get("contracts") or 0
    if pos.name == "Cash-Secured Put" and not contracts:
        n = 1
    if n <= 0:
        return {"ok": False, "message": "position size is 0 contracts (see risk limits)"}
    pos.contracts = n
    legs = pos.to_legs_json()
    # Default limit: halfway between mid and natural (a realistic fill for spreads)
    lim = limit_price if limit_price is not None else round(
        pos.net_premium - 0.5 * (pos.net_premium - pos.natural_premium), 2)
    res = broker.open(legs, n, lim)
    if not res.ok:
        return {"ok": False, "message": res.message}
    status = "open" if res.status == "filled" else "pending_open"
    tid = journal.record_open(pos, n, res.fill_price if res.fill_price is not None else lim,
                              broker.name, res.order_id, idea.context, thesis, status)
    if res.status == "filled":
        journal.recompute_risk(tid, res.fill_price)
    return {"ok": True, "trade_id": tid, "status": status, "limit": lim,
            "fill": res.fill_price, "order_id": res.order_id}


def sync_orders(broker: Broker) -> list[str]:
    """Update pending opens/closes from the broker."""
    msgs = []
    df = journal.trades()
    for t in df[df.status.isin(["pending_open", "pending_close"])].to_dict("records"):
        if t["broker"] != broker.name:
            continue
        if t["status"] == "pending_open":
            r = broker.order_status(t["broker_order_id"])
            if r.status == "filled":
                journal.update(t["id"], status="open")
                journal.recompute_risk(t["id"], r.fill_price)
                msgs.append(f"#{t['id']} {t['ticker']} opened @ {r.fill_price:.2f}")
            elif not r.ok:
                journal.update(t["id"], status="cancelled", exit_reason=r.status)
                msgs.append(f"#{t['id']} {t['ticker']} open order {r.status}")
        else:
            r = broker.order_status(t["close_order_id"])
            if r.status == "filled":
                pnl = journal.record_close(t["id"], -r.fill_price, t["exit_reason"] or "closed",
                                           _spot(t["ticker"]))
                msgs.append(f"#{t['id']} {t['ticker']} closed, P&L ${pnl:,.2f}")
            elif not r.ok:
                journal.update(t["id"], status="open", close_order_id=None)
                msgs.append(f"#{t['id']} {t['ticker']} close order {r.status}; still open")
    return msgs


def _spot(ticker):
    try:
        return data.spot(ticker)
    except Exception:
        return None


def evaluate(t: dict, mark: float) -> tuple[str | None, dict]:
    """Return (exit_reason or None, metrics) for an open trade at the given mark."""
    n = t["contracts"]
    entry = t["entry_price"]
    pnl = (entry - mark) * 100 * n
    legs = json.loads(t["legs_json"])
    exp = min(l["expiry"] for l in legs if l["type"] != "stock")
    d = data.dte(exp)
    max_profit = t["max_profit"] or (abs(entry) * 100 * n)
    pct = pnl / max_profit if max_profit else 0.0
    m = {"pnl": round(pnl, 2), "pct_max_profit": round(pct, 3), "dte": d, "mark": round(mark, 2)}
    credit = entry > 0
    if credit:
        if pct >= SETTINGS.take_profit_credit:
            return f"take profit ({pct:.0%} of max)", m
        if pnl <= -SETTINGS.stop_loss_credit * entry * 100 * n:
            return f"stop loss ({SETTINGS.stop_loss_credit:g}x credit)", m
    else:
        if pct >= SETTINGS.take_profit_debit:
            return f"take profit ({pct:.0%} of max)", m
        if pnl <= -SETTINGS.stop_loss_debit * abs(entry) * 100 * n:
            return f"stop loss ({SETTINGS.stop_loss_debit:.0%} of debit)", m
    if d <= SETTINGS.exit_dte:
        return f"time exit ({d} DTE)", m
    return None, m


def review(broker: Broker, auto_close: bool = False, variant: str | None = None) -> list[dict]:
    """Mark every open trade, flag exits, optionally close them.

    variant: only this experiment arm's trades (its exit rules must be the
    active settings, see experiments.run_daily).
    """
    out = []
    for t in journal.trades("open").to_dict("records"):
        if t["broker"] != broker.name:
            continue
        if variant is not None and (t.get("variant") or "manual") != variant:
            continue
        legs = json.loads(t["legs_json"])
        mk = broker.mark(legs)
        mark = mk["mid"]
        reason, m = evaluate(t, mark)
        journal.update(t["id"], last_mark=mark, last_marked_at=journal.now())
        row = {"id": t["id"], "ticker": t["ticker"], "strategy": t["strategy"],
               "entry": t["entry_price"], **m, "action": reason or "hold"}
        if reason and auto_close:
            # Limit halfway between mid and natural so it actually fills
            lim = round(mark + 0.5 * (mk["natural"] - mark), 2)
            res = broker.close(legs, t["contracts"], lim)
            if res.ok and res.status == "filled":
                pnl = journal.record_close(t["id"], -res.fill_price, reason, _spot(t["ticker"]))
                row["action"] = f"CLOSED: {reason}, P&L ${pnl:,.2f}"
            elif res.ok:
                journal.update(t["id"], status="pending_close", close_order_id=res.order_id,
                               exit_reason=reason)
                row["action"] = f"close order sent: {reason}"
            else:
                row["action"] = f"close FAILED: {res.message}"
        out.append(row)
    return out


def close_trade(trade_id: int, broker: Broker, reason: str = "manual") -> dict:
    t = journal.get(trade_id)
    legs = json.loads(t["legs_json"])
    mk = broker.mark(legs)
    lim = round(mk["mid"] + 0.5 * (mk["natural"] - mk["mid"]), 2)
    res = broker.close(legs, t["contracts"], lim)
    if res.ok and res.status == "filled":
        pnl = journal.record_close(trade_id, -res.fill_price, reason, _spot(t["ticker"]))
        return {"ok": True, "pnl": pnl}
    if res.ok:
        journal.update(trade_id, status="pending_close", close_order_id=res.order_id, exit_reason=reason)
        return {"ok": True, "status": "pending_close"}
    return {"ok": False, "message": res.message}
