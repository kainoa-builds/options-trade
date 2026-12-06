"""Trade journal: every trade, its thesis, outcome and lesson, plus stats.

Getting sharper comes from reviewing results honestly. The stats here answer:
  * Is the system profitable after costs? (expectancy)
  * Which strategies / regimes / IV buckets actually work?
  * Are wins and losses the size the model predicted?
  * Did I follow the rules? (grade) vs did I get lucky?
"""
from __future__ import annotations

import json
from datetime import datetime

import pandas as pd

from .db import connect


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def record_open(pos, contracts: int, entry_price: float | None, broker: str, order_id: str | None,
                ctx: dict | None = None, thesis: str = "", status: str = "open") -> int:
    from .config import SETTINGS
    ctx = ctx or {}
    s = pos.summary()
    short = [l for l in pos.legs if l.side < 0 and l.type != "stock"]
    long_ = [l for l in pos.legs if l.side > 0 and l.type != "stock"]
    key_leg = (short or long_)[0] if (short or long_) else None
    with connect() as c:
        cur = c.execute(
            """INSERT INTO trades (opened_at, ticker, strategy, direction, legs_json, contracts,
               entry_price, max_profit, max_loss, pop, iv_rank, underlying_at_entry, regime,
               thesis, status, broker, broker_order_id, variant, dte_at_entry, short_delta,
               vol_premium, edge_ev)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (now(), pos.ticker, pos.name, pos.direction, json.dumps(pos.to_legs_json()), contracts,
             entry_price if entry_price is not None else pos.net_premium,
             (s["max_profit"] or 0) * contracts, (s["max_loss"] or 0) * contracts, s["pop"],
             ctx.get("iv_rank"), pos.underlying,
             f"{ctx.get('trend', '?')}/{ctx.get('iv_bucket', '?')} IV", thesis, status, broker, order_id,
             SETTINGS.variant, ctx.get("dte"),
             abs(key_leg.delta) if key_leg is not None and key_leg.delta == key_leg.delta else None,
             ctx.get("vol_premium"), (getattr(pos, "_edge_ev", None))))
        return cur.lastrowid


def recompute_risk(trade_id: int, entry_price: float):
    """After the real fill, recompute max profit/loss from the actual price."""
    t = get(trade_id)
    legs = json.loads(t["legs_json"])
    puts = sorted(l["strike"] for l in legs if l["type"] == "put")
    calls = sorted(l["strike"] for l in legs if l["type"] == "call")
    width = max(puts[-1] - puts[0] if len(puts) > 1 else 0, calls[-1] - calls[0] if len(calls) > 1 else 0)
    n = t["contracts"]
    if width > 0:
        if entry_price >= 0:   # credit
            mp, ml = entry_price * 100 * n, (width - entry_price) * 100 * n
        else:
            mp, ml = (width + entry_price) * 100 * n, -entry_price * 100 * n
        with connect() as c:
            c.execute("UPDATE trades SET entry_price=?, max_profit=?, max_loss=? WHERE id=?",
                      (entry_price, mp, ml, trade_id))
    else:
        with connect() as c:
            c.execute("UPDATE trades SET entry_price=? WHERE id=?", (entry_price, trade_id))


def record_close(trade_id: int, exit_value: float, reason: str, underlying: float | None = None):
    """exit_value: spread value at close in the original convention (+credit)."""
    t = get(trade_id)
    pnl = (t["entry_price"] - exit_value) * 100 * t["contracts"]
    with connect() as c:
        c.execute("""UPDATE trades SET closed_at=?, exit_price=?, exit_reason=?, pnl=?,
                     underlying_at_exit=?, status='closed' WHERE id=?""",
                  (now(), exit_value, reason, round(pnl, 2), underlying, trade_id))
    return pnl


def update(trade_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE trades SET {cols} WHERE id=?", (*fields.values(), trade_id))


def get(trade_id: int) -> dict:
    with connect() as c:
        r = c.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
    if not r:
        raise KeyError(f"trade {trade_id} not found")
    return dict(r)


def trades(status: str | None = None) -> pd.DataFrame:
    q = "SELECT * FROM trades"
    args: tuple = ()
    if status:
        q += " WHERE status=?"
        args = (status,)
    with connect() as c:
        return pd.read_sql_query(q + " ORDER BY id DESC", c, params=args)


def stats(df: pd.DataFrame | None = None) -> dict:
    df = trades("closed") if df is None else df
    if df.empty:
        return {"trades": 0}
    wins, losses = df[df.pnl > 0], df[df.pnl <= 0]
    gross_win, gross_loss = wins.pnl.sum(), -losses.pnl.sum()
    equity = df.sort_values("closed_at").pnl.cumsum()
    dd = (equity - equity.cummax()).min()
    out = {
        "trades": len(df),
        "win_rate": round(len(wins) / len(df), 3),
        "total_pnl": round(df.pnl.sum(), 2),
        "avg_win": round(wins.pnl.mean(), 2) if len(wins) else 0,
        "avg_loss": round(losses.pnl.mean(), 2) if len(losses) else 0,
        "expectancy": round(df.pnl.mean(), 2),
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "max_drawdown": round(float(dd), 2),
        "predicted_pop": round(df["pop"].mean(), 3) if "pop" in df and df["pop"].notna().any() else None,
    }
    return out


def breakdown(by: str, df: pd.DataFrame | None = None) -> pd.DataFrame:
    df = trades("closed") if df is None else df
    if df.empty:
        return pd.DataFrame()
    g = df.groupby(by)
    return pd.DataFrame({
        "trades": g.size(),
        "win_rate": g.apply(lambda x: (x.pnl > 0).mean()).round(3),
        "total_pnl": g.pnl.sum().round(2),
        "expectancy": g.pnl.mean().round(2),
        "predicted_pop": g["pop"].mean().round(3),
    }).sort_values("total_pnl", ascending=False)
