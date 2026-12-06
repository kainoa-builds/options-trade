"""Market data: prices, options chains, IV and IV rank.

Default source is Yahoo Finance via yfinance (free, about 15 min delayed for
options quotes during market hours). For real-time quotes, the Alpaca adapter
can also supply option snapshots once API keys are set (see broker/alpaca.py).
"""
from __future__ import annotations

import math
import time
from datetime import datetime, date, timezone
from functools import wraps

import numpy as np
import pandas as pd
import logging
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Volatility indexes with long daily history on Yahoo: exact IV rank for these.
VOL_INDEX = {"SPY": "^VIX", "QQQ": "^VXN", "GLD": "^GVZ"}

from . import pricing
from .config import SETTINGS
from .db import connect
from .indicators import hv

_CACHE: dict = {}


def ttl_cache(seconds: int):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = (fn.__name__, args, tuple(sorted(kwargs.items())))
            hit = _CACHE.get(key)
            if hit and time.time() - hit[0] < seconds:
                return hit[1]
            val = fn(*args, **kwargs)
            _CACHE[key] = (time.time(), val)
            return val
        return wrapper
    return deco


def clear_cache():
    _CACHE.clear()


def years_to_expiry(expiry: str | date, now: datetime | None = None) -> float:
    """Time to 4pm ET on expiry day, in years (min ~1 hour)."""
    if isinstance(expiry, str):
        expiry = date.fromisoformat(expiry)
    now = now or datetime.now(timezone.utc)
    exp_dt = datetime(expiry.year, expiry.month, expiry.day, 21, 0, tzinfo=timezone.utc)
    secs = max((exp_dt - now).total_seconds(), 3600)
    return secs / (365.0 * 86400)


def dte(expiry: str | date) -> int:
    if isinstance(expiry, str):
        expiry = date.fromisoformat(expiry)
    return (expiry - date.today()).days


@ttl_cache(3600)
def history(ticker: str, period: str = "2y") -> pd.DataFrame:
    df = yf.Ticker(ticker).history(period=period, auto_adjust=True)
    if df.empty:
        raise ValueError(f"No price history for {ticker}")
    df.index = df.index.tz_localize(None)
    return df


@ttl_cache(30)
def spot(ticker: str) -> float:
    t = yf.Ticker(ticker)
    try:
        p = t.fast_info["last_price"]
        if p and not math.isnan(p):
            return float(p)
    except Exception:
        pass
    return float(history(ticker).Close.iloc[-1])


@ttl_cache(3600)
def expirations(ticker: str) -> list[str]:
    return list(yf.Ticker(ticker).options)


def pick_expiry(ticker: str, target_dte: int | None = None,
                min_dte: int | None = None, max_dte: int | None = None) -> str | None:
    target_dte = target_dte or SETTINGS.target_dte
    min_dte = min_dte or SETTINGS.min_dte
    max_dte = max_dte or SETTINGS.max_dte
    exps = [e for e in expirations(ticker) if min_dte <= dte(e) <= max_dte]
    if not exps:
        return None
    # Monthly expirations (3rd Friday) carry most of the open interest, so
    # prefer them; give them a 10-day "bonus" when choosing nearest to target.
    def is_monthly(e: str) -> bool:
        d = date.fromisoformat(e)
        return d.weekday() == 4 and 15 <= d.day <= 21
    return min(exps, key=lambda e: abs(dte(e) - target_dte) - (10 if is_monthly(e) else 0))


@ttl_cache(60)
def chain(ticker: str, expiry: str) -> pd.DataFrame:
    """Normalized chain for one expiry with our own IV + Greeks per contract."""
    S = spot(ticker)
    oc = yf.Ticker(ticker).option_chain(expiry)
    T = years_to_expiry(expiry)
    r = SETTINGS.risk_free_rate
    frames = []
    for kind, df in (("call", oc.calls), ("put", oc.puts)):
        df = df.copy()
        df["type"] = kind
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df = df.rename(columns={
        "contractSymbol": "symbol", "lastPrice": "last", "openInterest": "oi",
        "impliedVolatility": "yahoo_iv",
    })
    df["bid"] = df["bid"].fillna(0.0)
    df["ask"] = df["ask"].fillna(0.0)
    df["volume"] = df["volume"].fillna(0).astype(int)
    df["oi"] = df["oi"].fillna(0).astype(int)
    df["mid"] = np.where((df.bid > 0) & (df.ask > 0), (df.bid + df.ask) / 2, df["last"])
    df["spread_pct"] = np.where(df.mid > 0, (df.ask - df.bid) / df.mid, np.inf)

    raw = []
    for row in df.itertuples():
        iv = pricing.implied_vol(row.mid, S, row.strike, T, r, row.type) if row.mid > 0 else None
        if iv is None or iv < 0.01:
            iv = row.yahoo_iv if row.yahoo_iv and 0.01 < row.yahoo_iv < 3 else np.nan
        raw.append(iv)
    df["raw_iv"] = raw
    # In-the-money quotes are thin and their IVs unreliable. Standard practice:
    # use the out-of-the-money option's IV at each strike for both call and put.
    otm = df[((df.type == "call") & (df.strike >= S)) | ((df.type == "put") & (df.strike < S))]
    otm_iv = otm.set_index("strike")["raw_iv"].dropna()
    otm_iv = otm_iv[~otm_iv.index.duplicated()]
    ivs, deltas, gammas, thetas, vegas = [], [], [], [], []
    for row in df.itertuples():
        iv = otm_iv.get(row.strike, row.raw_iv)
        if not np.isnan(iv):
            g = pricing.greeks(S, row.strike, T, r, iv, row.type)
            deltas.append(g.delta); gammas.append(g.gamma); thetas.append(g.theta); vegas.append(g.vega)
        else:
            deltas.append(np.nan); gammas.append(np.nan); thetas.append(np.nan); vegas.append(np.nan)
        ivs.append(iv)
    df["iv"], df["delta"], df["gamma"], df["theta"], df["vega"] = ivs, deltas, gammas, thetas, vegas
    df["expiry"] = expiry
    df["dte"] = dte(expiry)
    df["underlying"] = S
    cols = ["symbol", "type", "strike", "expiry", "dte", "bid", "ask", "mid", "last",
            "spread_pct", "volume", "oi", "iv", "delta", "gamma", "theta", "vega", "underlying"]
    return df[cols].sort_values(["type", "strike"]).reset_index(drop=True)


def atm_iv(ticker: str, expiry: str | None = None) -> float | None:
    """Average of ATM call and put IV for the expiry nearest 30 DTE."""
    expiry = expiry or pick_expiry(ticker, 30, 14, 60)
    if not expiry:
        return None
    ch = chain(ticker, expiry)
    S = ch.underlying.iloc[0]
    vals = []
    for kind in ("call", "put"):
        side = ch[(ch.type == kind) & ch.iv.notna()]
        if side.empty:
            continue
        nearest = side.iloc[(side.strike - S).abs().argsort()[:2]]
        vals.extend(nearest.iv.tolist())
    return float(np.mean(vals)) if vals else None


def record_iv(ticker: str) -> float | None:
    """Store today's ATM IV snapshot. Run daily to build true IV-rank history."""
    iv = atm_iv(ticker)
    if iv is None:
        return None
    h = history(ticker)
    hv20 = float(hv(h.Close).iloc[-1])
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO iv_history VALUES (?,?,?,?,?)",
                  (ticker, date.today().isoformat(), iv, hv20, float(h.Close.iloc[-1])))
    return iv


def iv_rank(ticker: str, current_iv: float | None = None) -> dict:
    """IV rank (0-100): where current IV sits in its 1-year range.

    True IV rank needs a year of daily IV history. Free sources don't provide
    it, so until enough snapshots are stored (60+ days via `record_iv`) we use
    a clearly-labelled proxy blending:
      * HV percentile: where 20-day realized vol sits in its 1-year range
      * IV/HV ratio: how rich options are versus realized movement
    """
    current_iv = current_iv if current_iv is not None else atm_iv(ticker)
    if current_iv is None:
        return {"iv": None, "iv_rank": None, "source": "unavailable"}
    with connect() as c:
        rows = c.execute(
            "SELECT atm_iv FROM iv_history WHERE ticker=? ORDER BY date DESC LIMIT 252",
            (ticker,)).fetchall()
    hist_ivs = [r[0] for r in rows]
    h = history(ticker)
    hv20_series = hv(h.Close).dropna()
    hv20 = float(hv20_series.iloc[-1])
    ratio = current_iv / hv20 if hv20 > 0 else 1.0

    if ticker in VOL_INDEX:
        vix = history(VOL_INDEX[ticker], "1y").Close / 100.0
        lo, hi = float(vix.min()), float(vix.max())
        cur = float(vix.iloc[-1])
        rank = 100 * (cur - lo) / (hi - lo) if hi > lo else 50.0
        source = f"true ({VOL_INDEX[ticker]} 1y range)"
    elif len(hist_ivs) >= 60:
        lo, hi = min(hist_ivs + [current_iv]), max(hist_ivs + [current_iv])
        rank = 100 * (current_iv - lo) / (hi - lo) if hi > lo else 50.0
        source = f"true ({len(hist_ivs)}d history)"
    else:
        yr = hv20_series.iloc[-252:]
        # Rank current IV against the past year of realized vol, scaled by the
        # typical IV premium (~1.15x HV) so a "normal" day lands mid-range.
        scaled = yr * 1.15
        lo, hi = float(scaled.min()), float(scaled.max())
        range_rank = 100 * (current_iv - lo) / (hi - lo) if hi > lo else 50.0
        ratio_score = float(np.clip((ratio - 0.8) / (1.6 - 0.8) * 100, 0, 100))
        rank = 0.6 * float(np.clip(range_rank, 0, 100)) + 0.4 * ratio_score
        source = "proxy (HV-based)"
    return {"iv": current_iv, "iv_rank": round(float(np.clip(rank, 0, 100)), 1),
            "hv20": hv20, "iv_hv_ratio": round(ratio, 2), "source": source}


def forecast_vol(ticker: str) -> float:
    """Our own volatility forecast for the next ~month.

    Realized vol mean-reverts, so blend short, medium and long windows.
    """
    c = history(ticker, "2y").Close
    h20, h60, h252 = (float(hv(c, w).iloc[-1]) for w in (20, 60, 252))
    return 0.4 * h20 + 0.3 * h60 + 0.3 * h252


def return_distribution(ticker: str, days: int, target_vol: float | None = None,
                        max_samples: int = 3000) -> np.ndarray:
    """Empirical distribution of `days`-calendar-day log returns.

    Uses the stock's own history (up to 10y; fat tails, crash skew included),
    de-meaned, then rescaled so its volatility equals `target_vol`.
    """
    c = history(ticker, "10y").Close
    n = max(1, round(days * 252 / 365))
    lr = np.log(c).diff(n).dropna().values
    lr = lr - lr.mean()
    if target_vol:
        lr = lr * (target_vol * math.sqrt(days / 365.0)) / lr.std()
    if len(lr) > max_samples:
        lr = lr[np.linspace(0, len(lr) - 1, max_samples).astype(int)]
    return lr


def next_earnings(ticker: str) -> date | None:
    """Next earnings date if known (ETFs return None)."""
    try:
        cal = yf.Ticker(ticker).calendar
        if isinstance(cal, dict):
            d = cal.get("Earnings Date")
            if d:
                d0 = d[0] if isinstance(d, (list, tuple)) else d
                return d0 if isinstance(d0, date) else pd.Timestamp(d0).date()
    except Exception:
        pass
    return None
