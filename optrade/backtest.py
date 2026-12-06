"""Backtester: replay strategy rules over years of history.

How option prices are reconstructed (be honest about what this is):
  * Free historical option quotes don't exist, so each option is priced with
    Black-Scholes from the underlying's real daily close.
  * Implied vol: for SPY / QQQ / GLD we use the real historical volatility
    index (VIX / VXN / GVZ) as at-the-money IV. That captures the real
    volatility risk premium and real vol spikes (2018, 2020, 2022...).
    For other tickers IV = realized vol x a markup: much rougher.
  * A simple skew makes OTM puts pricier than OTM calls, like real markets.
  * Costs: each leg pays a bid/ask haircut on entry and exit.

So: great for comparing rules against each other (does 50% profit-taking beat
holding? is 16 delta better than 30?), not a promise of exact P&L.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from . import pricing
from .config import SETTINGS
from .data import history, VOL_INDEX
from .indicators import hv, sma
from .playbook import strategies_for


@dataclass
class BTConfig:
    strategy: str = "Bull Put Spread"
    start: str | None = None
    end: str | None = None
    entry_every: int = 5            # trading days between entries (5 = weekly)
    max_open: int = 3               # max concurrent positions
    dte: int = 45
    short_delta: float = 0.25
    long_delta: float = 0.60        # debit spreads
    width_pct: float = 0.025        # wing width as % of price
    take_profit: float = 0.50       # fraction of max profit
    stop_loss: float = 2.0          # credit: multiple of credit; debit: fraction of debit
    exit_dte: int = 21
    use_regime_filter: bool = False # only enter when the playbook picks this strategy
    min_iv_rank: float | None = None
    max_iv_rank: float | None = None
    equity: float = 25_000.0
    risk_per_trade: float = 0.02
    fixed_contracts: int | None = None
    cost_pct: float = 0.015         # bid/ask haircut per leg per side, % of option price
    min_cost: float = 0.02          # ...but at least $0.02 per leg per side
    iv_markup: float = 1.10         # IV = HV20 x markup when no vol index
    vol_index_scale: float = 0.92   # VIX-style indexes run ~1-2 pts above ATM IV
    put_skew: float = 1.5           # IV multiplier slope for OTM puts
    call_skew: float = 0.5


def _market(ticker: str) -> pd.DataFrame:
    """Daily frame: close, ATM IV, IV rank, trend label."""
    h = history(ticker, "max")
    df = pd.DataFrame({"close": h.Close})
    if ticker in VOL_INDEX:
        v = history(VOL_INDEX[ticker], "max").Close / 100.0
        df["iv"] = v.reindex(df.index).ffill()
        df["iv_src"] = VOL_INDEX[ticker]
    else:
        df["iv"] = np.nan
        df["iv_src"] = "hv-proxy"
    df["hv20"] = hv(df.close, 20)
    c = df.close
    s20, s50, s200 = sma(c, 20), sma(c, 50), sma(c, 200)
    score = (np.where(c > s50, 0.3, -0.3) + np.where(s50 > s200, 0.3, -0.3)
             + np.where(s20 > s20.shift(5), 0.2, -0.2) + np.where(c > s20, 0.2, -0.2))
    df["trend"] = np.where(score >= 0.4, "bullish", np.where(score <= -0.4, "bearish", "neutral"))
    return df.dropna(subset=["hv20"]).iloc[200:]


def _iv_series(df: pd.DataFrame, cfg: BTConfig) -> pd.DataFrame:
    df = df.copy()
    df["iv"] = (df["iv"] * cfg.vol_index_scale).fillna(df.hv20 * cfg.iv_markup)
    lo = df.iv.rolling(252, min_periods=60).min()
    hi = df.iv.rolling(252, min_periods=60).max()
    df["iv_rank"] = (100 * (df.iv - lo) / (hi - lo)).clip(0, 100)
    return df


def _skew_iv(atm: float, S: float, K: float, cfg: BTConfig) -> float:
    m = math.log(K / S)
    mult = 1 - (cfg.put_skew if m < 0 else cfg.call_skew) * m
    return max(0.05, atm * mult)


def _increment(S: float, ticker: str) -> float:
    if ticker in ("SPY", "QQQ", "IWM", "DIA"):
        return 1.0
    return 0.5 if S < 50 else 1.0 if S < 200 else 5.0


def _rnd(x: float, inc: float) -> float:
    return round(x / inc) * inc


@dataclass
class _Trade:
    entry_date: pd.Timestamp
    expiry_date: pd.Timestamp
    legs: list           # (type, side, strike)
    credit: float        # per share, + credit / - debit (after costs)
    contracts: int
    width: float
    S0: float
    iv_rank: float
    trend: str
    exit_date: pd.Timestamp | None = None
    exit_value: float | None = None
    reason: str = ""


def _price_legs(legs, S, T, atm, cfg, r):
    vals = []
    for typ, side, K in legs:
        iv = _skew_iv(atm, S, K, cfg)
        vals.append((typ, side, K, pricing.bs_price(S, K, T, r, iv, typ)))
    return vals


def _net(vals, cfg, closing: bool) -> float:
    """Per-share premium in the position's convention (+ = credit side) after
    bid/ask haircut. Opening: what you collect (+) or pay (-). Closing: what
    the spread is worth to close (+ = you must pay that to exit a credit trade).
    """
    tot = 0.0
    for typ, side, K, p in vals:
        cost = max(cfg.min_cost, cfg.cost_pct * p)
        order_side = -side if closing else side
        px = p + cost if order_side > 0 else max(0.0, p - cost)
        tot += -side * px
    return tot


def _build(strategy, S, T, atm, cfg, r, ticker, equity, width=None):
    inc = _increment(S, ticker)
    if width is None:
        # same rule as live: keep 1 contract's risk inside the per-trade budget
        width = min(S * cfg.width_pct, equity * cfg.risk_per_trade / 100.0 / 0.8)
    w = max(inc, math.floor(width / inc) * inc)
    def k_for(delta, kind):
        k = pricing.strike_for_delta(S, T, r, atm, delta, kind)
        # re-solve with skewed IV at that strike for a better delta match
        k = pricing.strike_for_delta(S, T, r, _skew_iv(atm, S, k, cfg), delta, kind)
        return _rnd(k, inc)
    sd, ld = cfg.short_delta, cfg.long_delta
    if strategy == "Bull Put Spread":
        k = k_for(sd, "put"); return [("put", -1, k), ("put", +1, k - w)], w
    if strategy == "Bear Call Spread":
        k = k_for(sd, "call"); return [("call", -1, k), ("call", +1, k + w)], w
    if strategy == "Iron Condor":
        kp, kc = k_for(sd, "put"), k_for(sd, "call")
        return [("put", -1, kp), ("put", +1, kp - w), ("call", -1, kc), ("call", +1, kc + w)], w
    if strategy == "Bull Call Spread":
        k = k_for(ld, "call"); return [("call", +1, k), ("call", -1, k + 2 * w)], 2 * w
    if strategy == "Bear Put Spread":
        k = k_for(ld, "put"); return [("put", +1, k), ("put", -1, k - 2 * w)], 2 * w
    if strategy == "Cash-Secured Put":
        k = k_for(sd, "put"); return [("put", -1, k)], k
    raise ValueError(f"backtest does not support {strategy}")


def run(ticker: str, cfg: BTConfig | None = None, market: pd.DataFrame | None = None) -> dict:
    cfg = cfg or BTConfig()
    r = SETTINGS.risk_free_rate
    df = _iv_series(market if market is not None else _market(ticker), cfg)
    if cfg.start:
        df = df[df.index >= pd.Timestamp(cfg.start)]
    if cfg.end:
        df = df[df.index <= pd.Timestamp(cfg.end)]
    dates = df.index
    open_trades: list[_Trade] = []
    closed: list[_Trade] = []
    equity = cfg.equity
    curve = []
    credit_strat = cfg.strategy in ("Bull Put Spread", "Bear Call Spread", "Iron Condor", "Cash-Secured Put")

    for i, d in enumerate(dates):
        row = df.loc[d]
        S, atm = float(row.close), float(row.iv)
        # ---- manage open trades
        still = []
        unreal = 0.0
        for t in open_trades:
            T = max((t.expiry_date - d).days, 0) / 365.0
            dte_left = (t.expiry_date - d).days
            vals = _price_legs(t.legs, S, T, atm, cfg, r)
            close_val = _net(vals, cfg, closing=True)  # spread value, original convention
            pnl = (t.credit - close_val) * 100 * t.contracts
            if credit_strat:
                max_p = t.credit * 100 * t.contracts
                hit_tp = pnl >= cfg.take_profit * max_p
                hit_sl = pnl <= -cfg.stop_loss * t.credit * 100 * t.contracts
            else:
                max_p = (t.width + t.credit) * 100 * t.contracts
                hit_tp = pnl >= cfg.take_profit * max_p
                hit_sl = pnl <= -cfg.stop_loss * abs(t.credit) * 100 * t.contracts
            reason = ("take profit" if hit_tp else "stop loss" if hit_sl
                      else "time exit" if dte_left <= cfg.exit_dte
                      else "expiry" if dte_left <= 0 else "")
            if reason:
                if dte_left <= 0:  # settle at intrinsic, no costs
                    close_val = sum(-s * (max(S - K, 0) if ty == "call" else max(K - S, 0))
                                    for ty, s, K in t.legs)
                    pnl = (t.credit - close_val) * 100 * t.contracts
                t.exit_date, t.exit_value, t.reason = d, close_val, reason
                equity += pnl
                closed.append(t)
            else:
                unreal += pnl
                still.append(t)
        open_trades = still

        # ---- new entries
        if i % cfg.entry_every == 0 and len(open_trades) < cfg.max_open and i < len(dates) - 5:
            ok = True
            if cfg.use_regime_filter:
                ok = cfg.strategy in strategies_for(row.trend, row.iv_rank if not np.isnan(row.iv_rank) else None)
            if cfg.min_iv_rank is not None and not (row.iv_rank >= cfg.min_iv_rank):
                ok = False
            if cfg.max_iv_rank is not None and not (row.iv_rank <= cfg.max_iv_rank):
                ok = False
            if ok:
                T = cfg.dte / 365.0
                inc = _increment(S, ticker)
                w_try, n = None, 0
                for _ in range(20):  # narrow the spread until 1 contract fits the budget
                    legs, width = _build(cfg.strategy, S, T, atm, cfg, r, ticker, equity, w_try)
                    vals = _price_legs(legs, S, T, atm, cfg, r)
                    credit = _net(vals, cfg, closing=False)
                    if credit_strat:
                        risk = (width - credit) * 100 if cfg.strategy != "Cash-Secured Put" else (legs[0][2] - credit) * 100
                    else:
                        risk = -credit * 100
                    if not (risk > 0 and (credit > 0) == credit_strat):
                        n = 0
                        break
                    if cfg.fixed_contracts:
                        n = cfg.fixed_contracts
                    elif cfg.strategy == "Cash-Secured Put":
                        n = 1 if legs[0][2] * 100 <= equity else 0
                    else:
                        n = int(equity * cfg.risk_per_trade // risk)
                    if n > 0 or cfg.strategy == "Cash-Secured Put" or width <= inc:
                        break
                    base = width / 2 if cfg.strategy in ("Bull Call Spread", "Bear Put Spread") else width
                    if base <= inc:
                        break
                    w_try = base - inc
                if n > 0:
                        open_trades.append(_Trade(d, d + pd.Timedelta(days=cfg.dte), legs, credit, n,
                                                  width, S, float(row.iv_rank), row.trend))
        curve.append((d, equity + unreal))

    # close anything left at last mark (excluded from stats as incomplete)
    trades = pd.DataFrame([{
        "entry": t.entry_date.date(), "exit": t.exit_date.date(), "days": (t.exit_date - t.entry_date).days,
        "S0": round(t.S0, 2), "legs": " ".join(f"{'+' if s > 0 else '-'}{K:g}{ty[0].upper()}" for ty, s, K in t.legs),
        "contracts": t.contracts, "entry_px": round(t.credit, 2), "exit_px": round(t.exit_value, 2),
        "pnl": round((t.credit - t.exit_value) * 100 * t.contracts, 2), "reason": t.reason,
        "iv_rank": round(t.iv_rank, 1) if not np.isnan(t.iv_rank) else None, "trend": t.trend,
    } for t in closed])
    eq = pd.Series(dict(curve), name="equity")
    return {"ticker": ticker, "config": cfg, "trades": trades, "equity": eq,
            "stats": _stats(trades, eq, cfg, df), "iv_source": df.iv_src.iloc[0]}


def _stats(trades: pd.DataFrame, eq: pd.Series, cfg: BTConfig, df: pd.DataFrame) -> dict:
    if trades.empty:
        return {"trades": 0}
    wins, losses = trades[trades.pnl > 0], trades[trades.pnl <= 0]
    gl = -losses.pnl.sum()
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
    final = float(eq.iloc[-1])
    rets = eq.pct_change().dropna()
    dd = float(((eq - eq.cummax()) / eq.cummax()).min())
    bh = float(df.close.iloc[-1] / df.close.iloc[0]) ** (1 / years) - 1
    return {
        "trades": len(trades),
        "win_rate": round(len(wins) / len(trades), 3),
        "avg_win": round(wins.pnl.mean(), 2) if len(wins) else 0.0,
        "avg_loss": round(losses.pnl.mean(), 2) if len(losses) else 0.0,
        "expectancy": round(trades.pnl.mean(), 2),
        "profit_factor": round(wins.pnl.sum() / gl, 2) if gl > 0 else None,
        "total_pnl": round(trades.pnl.sum(), 2),
        "cagr": round((final / cfg.equity) ** (1 / years) - 1, 4) if final > 0 else -1.0,
        "max_drawdown": round(dd, 4),
        "sharpe": round(float(rets.mean() / rets.std() * math.sqrt(252)), 2) if rets.std() > 0 else None,
        "buy_hold_cagr": round(bh, 4),
        "exits": trades.reason.value_counts().to_dict(),
        "years": round(years, 1),
    }


def grid(ticker: str, base: BTConfig, params: dict[str, list], split: str | None = None) -> pd.DataFrame:
    """Try every combination of params. With `split` (a date), report
    in-sample (before) and out-of-sample (after) results side by side: a rule
    that only works in-sample is curve-fit noise.
    """
    import itertools
    market = _market(ticker)
    keys = list(params)
    rows = []
    for combo in itertools.product(*params.values()):
        cfg = replace(base, **dict(zip(keys, combo)))
        row = dict(zip(keys, combo))
        periods = [("", cfg)] if not split else [
            ("is_", replace(cfg, end=split)), ("oos_", replace(cfg, start=split))]
        for pre, c in periods:
            s = run(ticker, c, market)["stats"]
            for k in ("trades", "win_rate", "expectancy", "profit_factor", "cagr", "max_drawdown", "sharpe"):
                row[pre + k] = s.get(k)
        rows.append(row)
    sort_key = "oos_sharpe" if split else "sharpe"
    return pd.DataFrame(rows).sort_values(sort_key, ascending=False, na_position="last")
