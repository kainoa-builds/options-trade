"""Technical indicators and market-regime classification."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd


def hv(close: pd.Series, window: int = 20) -> pd.Series:
    """Annualized historical (realized) volatility from log returns."""
    r = np.log(close / close.shift(1))
    return r.rolling(window).std() * math.sqrt(252)


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


@dataclass
class Regime:
    trend: str          # bullish / bearish / neutral
    trend_score: float  # -1..+1
    rsi: float
    hv20: float
    hv_percentile: float  # where HV20 sits in its 1y range (0-100)
    price: float
    sma20: float
    sma50: float
    sma200: float
    notes: list[str]


def classify(df: pd.DataFrame) -> Regime:
    """Simple, explainable trend classification.

    Score components (each +/-):
      price vs 50-day MA, 50 vs 200-day MA, 20-day MA slope, price vs 20-day MA.
    """
    c = df["Close"]
    s20, s50, s200 = sma(c, 20), sma(c, 50), sma(c, 200)
    price = float(c.iloc[-1])
    last = lambda s: float(s.iloc[-1]) if not math.isnan(s.iloc[-1]) else float("nan")
    v20, v50, v200 = last(s20), last(s50), last(s200)
    slope20 = (s20.iloc[-1] - s20.iloc[-6]) / s20.iloc[-6] if len(s20.dropna()) > 6 else 0.0

    score, notes = 0.0, []
    if not math.isnan(v50):
        score += 0.3 if price > v50 else -0.3
        notes.append(f"price {'above' if price > v50 else 'below'} 50-day MA")
    if not math.isnan(v200) and not math.isnan(v50):
        score += 0.3 if v50 > v200 else -0.3
        notes.append("50-day MA " + ("above" if v50 > v200 else "below") + " 200-day (long-term " + ("up" if v50 > v200 else "down") + "trend)")
    score += 0.2 if slope20 > 0 else -0.2
    score += 0.2 if price > v20 else -0.2

    r = float(rsi(c).iloc[-1])
    if r > 70:
        notes.append(f"RSI {r:.0f}: overbought, chasing longs is risky")
    elif r < 30:
        notes.append(f"RSI {r:.0f}: oversold, shorting here is risky")

    h = hv(c)
    h_now = float(h.iloc[-1])
    window = h.dropna().iloc[-252:]
    hv_pct = float((window < h_now).mean() * 100) if len(window) else 50.0

    trend = "bullish" if score >= 0.4 else "bearish" if score <= -0.4 else "neutral"
    return Regime(trend, round(score, 2), r, h_now, hv_pct, price, v20, v50, v200, notes)
