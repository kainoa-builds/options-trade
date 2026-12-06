"""Black-Scholes pricing, Greeks, implied volatility and probabilities.

This is the math engine. It is not a crystal ball: Black-Scholes assumes
lognormal returns and constant volatility, both of which are wrong in the
real world (fat tails, vol smile). It is still the industry's common
language for pricing and risk, and understanding it is step one.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq

TRADING_DAYS = 252


@dataclass
class Greeks:
    price: float
    delta: float
    gamma: float
    theta: float  # per calendar day
    vega: float   # per 1 vol point (1%)
    rho: float


def _d1d2(S, K, T, r, sigma, q=0.0):
    sqrtT = math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * sqrtT)
    return d1, d1 - sigma * sqrtT


def bs_price(S: float, K: float, T: float, r: float, sigma: float,
             kind: str = "call", q: float = 0.0) -> float:
    """Black-Scholes price. T in years, sigma annualized (0.25 = 25%)."""
    if T <= 0 or sigma <= 0:
        intrinsic = max(S - K, 0.0) if kind == "call" else max(K - S, 0.0)
        return intrinsic
    d1, d2 = _d1d2(S, K, T, r, sigma, q)
    if kind == "call":
        return S * math.exp(-q * T) * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
    return K * math.exp(-r * T) * norm.cdf(-d2) - S * math.exp(-q * T) * norm.cdf(-d1)


def greeks(S: float, K: float, T: float, r: float, sigma: float,
           kind: str = "call", q: float = 0.0) -> Greeks:
    price = bs_price(S, K, T, r, sigma, kind, q)
    if T <= 0 or sigma <= 0:
        itm = (S > K) if kind == "call" else (S < K)
        d = (1.0 if kind == "call" else -1.0) if itm else 0.0
        return Greeks(price, d, 0.0, 0.0, 0.0, 0.0)
    d1, d2 = _d1d2(S, K, T, r, sigma, q)
    pdf = norm.pdf(d1)
    sqrtT = math.sqrt(T)
    gamma = math.exp(-q * T) * pdf / (S * sigma * sqrtT)
    vega = S * math.exp(-q * T) * pdf * sqrtT / 100.0
    if kind == "call":
        delta = math.exp(-q * T) * norm.cdf(d1)
        theta = (-S * math.exp(-q * T) * pdf * sigma / (2 * sqrtT)
                 - r * K * math.exp(-r * T) * norm.cdf(d2)
                 + q * S * math.exp(-q * T) * norm.cdf(d1))
        rho = K * T * math.exp(-r * T) * norm.cdf(d2) / 100.0
    else:
        delta = -math.exp(-q * T) * norm.cdf(-d1)
        theta = (-S * math.exp(-q * T) * pdf * sigma / (2 * sqrtT)
                 + r * K * math.exp(-r * T) * norm.cdf(-d2)
                 - q * S * math.exp(-q * T) * norm.cdf(-d1))
        rho = -K * T * math.exp(-r * T) * norm.cdf(-d2) / 100.0
    return Greeks(price, delta, gamma, theta / 365.0, vega, rho)


def implied_vol(price: float, S: float, K: float, T: float, r: float,
                kind: str = "call", q: float = 0.0) -> float | None:
    """Solve for the volatility that makes BS price equal the market price."""
    if T <= 0 or price <= 0:
        return None
    intrinsic = max(S - K, 0.0) if kind == "call" else max(K - S, 0.0)
    if price < intrinsic * math.exp(-r * T) - 1e-6:
        return None
    f = lambda s: bs_price(S, K, T, r, s, kind, q) - price
    try:
        if f(1e-4) > 0 or f(5.0) < 0:
            return None
        return brentq(f, 1e-4, 5.0, xtol=1e-6)
    except ValueError:
        return None


def prob_above(S: float, K: float, T: float, sigma: float, r: float = 0.0) -> float:
    """Risk-neutral probability the stock finishes above K at expiry."""
    if T <= 0 or sigma <= 0:
        return 1.0 if S > K else 0.0
    _, d2 = _d1d2(S, K, T, r, sigma)
    return float(norm.cdf(d2))


def prob_touch(S: float, K: float, T: float, sigma: float) -> float:
    """Approximate probability the price touches K at any point before expiry.

    Rule of thumb: roughly 2x the probability of finishing beyond K.
    """
    p_beyond = prob_above(S, K, T, sigma) if K > S else 1 - prob_above(S, K, T, sigma)
    return min(1.0, 2 * p_beyond)


def expected_move(S: float, sigma: float, days: int) -> float:
    """1 standard-deviation move implied by volatility over `days` calendar days."""
    return S * sigma * math.sqrt(days / 365.0)


def strike_for_delta(S: float, T: float, r: float, sigma: float,
                     target_delta: float, kind: str) -> float:
    """Strike whose BS delta is ~target_delta (abs value)."""
    target = abs(target_delta)
    if kind == "call":
        d1 = norm.ppf(target)
    else:
        d1 = -norm.ppf(target)
    return S * math.exp(-(d1 * sigma * math.sqrt(T)) + (r + 0.5 * sigma**2) * T)


def lognormal_paths(S: float, sigma: float, days: int, n: int = 10_000,
                    mu: float = 0.0, seed: int | None = None) -> np.ndarray:
    """Terminal prices from a lognormal model, for Monte-Carlo P&L estimates."""
    rng = np.random.default_rng(seed)
    T = days / 365.0
    z = rng.standard_normal(n)
    return S * np.exp((mu - 0.5 * sigma**2) * T + sigma * math.sqrt(T) * z)
