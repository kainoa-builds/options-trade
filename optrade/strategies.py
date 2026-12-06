"""Multi-leg option positions: construction from a live chain + analytics.

Sign convention
---------------
* leg.side = +1 for long (bought), -1 for short (sold)
* net_premium > 0 means a CREDIT received, < 0 means a DEBIT paid (per share)
* All $ figures are for the full position: per-share * 100 * contracts

Two kinds of probability
------------------------
* Risk-neutral (using the option's implied vol) is what the market prices in.
  Expected value under it is ~zero by construction before costs.
* "Forecast" (using our own volatility forecast, e.g. from realized vol) is
  where an edge can show up: if implied vol > the vol that actually happens,
  option sellers have a positive expectancy (the volatility risk premium).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd
from scipy.stats import norm

from . import pricing
from .config import SETTINGS


@dataclass
class Leg:
    type: str            # call / put / stock
    side: int            # +1 long, -1 short
    strike: float = 0.0
    expiry: str = ""
    price: float = 0.0   # per share (mid at entry)
    qty: int = 1         # ratio per 1 unit of the strategy
    symbol: str = ""
    iv: float = float("nan")
    delta: float = float("nan")
    bid: float = 0.0
    ask: float = 0.0
    oi: int = 0

    def payoff(self, S: np.ndarray) -> np.ndarray:
        """Value at expiry per share (not P&L)."""
        if self.type == "call":
            v = np.maximum(S - self.strike, 0.0)
        elif self.type == "put":
            v = np.maximum(self.strike - S, 0.0)
        else:
            v = S
        return self.side * self.qty * v

    def value(self, S: float, T: float, iv: float | None = None, r: float | None = None) -> float:
        r = SETTINGS.risk_free_rate if r is None else r
        if self.type == "stock":
            return self.side * self.qty * S
        sig = iv if iv is not None else self.iv
        return self.side * self.qty * pricing.bs_price(S, self.strike, T, r, sig, self.type)

    def describe(self) -> str:
        s = "+" if self.side > 0 else "-"
        if self.type == "stock":
            return f"{s}{self.qty * 100} shares"
        return f"{s}{self.qty} {self.expiry} {self.strike:g}{self.type[0].upper()} @ {self.price:.2f}"


@dataclass
class Position:
    name: str
    ticker: str
    underlying: float
    legs: list[Leg]
    direction: str = "neutral"
    category: str = "credit"   # credit / debit / stock
    contracts: int = 1
    notes: list[str] = field(default_factory=list)

    # --- basic quantities --------------------------------------------------
    @property
    def expiry(self) -> str:
        exps = [l.expiry for l in self.legs if l.type != "stock"]
        return min(exps) if exps else ""

    @property
    def net_premium(self) -> float:
        """Per share. + = credit, - = debit."""
        return sum(-l.side * l.qty * l.price for l in self.legs if l.type != "stock")

    @property
    def natural_premium(self) -> float:
        """Worst-case fill: sell at bid, buy at ask (per share)."""
        tot = 0.0
        for l in self.legs:
            if l.type == "stock":
                continue
            tot += (l.bid if l.side < 0 else -l.ask) * l.qty
        return tot

    def _grid(self) -> np.ndarray:
        strikes = [l.strike for l in self.legs if l.type != "stock"]
        hi = max(strikes + [self.underlying]) * 3
        g = np.linspace(0.01, hi, 6001)
        return np.unique(np.concatenate([g, strikes]))

    def pnl_at_expiry(self, S) -> np.ndarray:
        S = np.asarray(S, dtype=float)
        stock_cost = sum(l.side * l.qty * self.underlying for l in self.legs if l.type == "stock")
        val = sum(l.payoff(S) for l in self.legs)
        return (val - stock_cost + self.net_premium) * 100 * self.contracts

    def pnl_before_expiry(self, S, days_forward: int, iv_shift: float = 0.0) -> np.ndarray:
        """Theoretical P&L if the stock is at S after `days_forward` days."""
        from .data import years_to_expiry
        S = np.atleast_1d(np.asarray(S, dtype=float))
        out = np.zeros_like(S)
        stock_cost = sum(l.side * l.qty * self.underlying for l in self.legs if l.type == "stock")
        for leg in self.legs:
            if leg.type == "stock":
                out += leg.side * leg.qty * S
                continue
            T = max(years_to_expiry(leg.expiry) - days_forward / 365.0, 0.0)
            iv = max(leg.iv + iv_shift, 0.01)
            out += np.array([leg.value(s, T, iv) for s in S])
        return (out - stock_cost + self.net_premium) * 100 * self.contracts

    # --- risk profile -------------------------------------------------------
    def max_profit(self) -> float:
        g = self._grid()
        p = self.pnl_at_expiry(g)
        if p[-1] > p[-2] + 1e-9:
            return math.inf
        return float(p.max())

    def max_loss(self) -> float:
        """Positive number: the most you can lose at expiry."""
        g = self._grid()
        p = self.pnl_at_expiry(g)
        if p[-1] < p[-2] - 1e-9:
            return math.inf
        return float(max(0.0, -p.min()))

    def breakevens(self) -> list[float]:
        g = self._grid()
        p = self.pnl_at_expiry(g)
        idx = np.where(np.diff(np.sign(p)) != 0)[0]
        out = []
        for i in idx:
            x0, x1, y0, y1 = g[i], g[i + 1], p[i], p[i + 1]
            out.append(float(x0 - y0 * (x1 - x0) / (y1 - y0)) if y1 != y0 else float(x0))
        return [round(b, 2) for b in out]

    def atm_iv(self) -> float:
        ivs = [l.iv for l in self.legs if l.type != "stock" and not math.isnan(l.iv)]
        return float(np.mean(ivs)) if ivs else 0.3

    def _terminal_distribution(self, sigma: float, n: int = 4000):
        """Discretized lognormal distribution of the stock price at expiry."""
        from .data import years_to_expiry
        T = years_to_expiry(self.expiry)
        mu = -0.5 * sigma**2 * T
        z = np.linspace(-6, 6, n)
        S = self.underlying * np.exp(mu + sigma * math.sqrt(T) * z)
        w = norm.pdf(z)
        return S, w / w.sum()

    def pop(self, sigma: float | None = None) -> float:
        """Probability of any profit at expiry (> $0), lognormal at `sigma`."""
        S, w = self._terminal_distribution(sigma or self.atm_iv())
        return float(w[self.pnl_at_expiry(S) > 0].sum())

    def expected_value(self, sigma: float | None = None) -> float:
        S, w = self._terminal_distribution(sigma or self.atm_iv())
        return float((self.pnl_at_expiry(S) * w).sum())

    def edge(self, log_returns: np.ndarray, slippage: float | None = None) -> dict:
        """Expected P&L and win rate under an empirical return distribution.

        `log_returns` are terminal log returns to expiry (see
        data.return_distribution). Slippage defaults to giving up 25% of the
        bid/ask spread on every leg on entry, and again on exit: what a
        patient limit order near the mid typically gives up.
        """
        S = self.underlying * np.exp(log_returns)
        pnl = self.pnl_at_expiry(S)
        if slippage is None:
            slippage = sum((l.ask - l.bid) * 0.25 * l.qty for l in self.legs if l.type != "stock") * 2
        cost = slippage * 100 * self.contracts
        pnl = pnl - cost
        losses = pnl[pnl < 0]
        return {
            "ev": round(float(pnl.mean()), 2),
            "win_rate": round(float((pnl > 0).mean()), 3),
            "cvar_5": round(float(np.sort(pnl)[: max(1, len(pnl) // 20)].mean()), 2),
            "avg_loss": round(float(losses.mean()), 2) if len(losses) else 0.0,
            "slippage_cost": round(cost, 2),
        }

    def greeks(self) -> dict:
        from .data import years_to_expiry
        tot = dict(delta=0.0, gamma=0.0, theta=0.0, vega=0.0)
        for l in self.legs:
            if l.type == "stock":
                tot["delta"] += l.side * l.qty * 100
                continue
            g = pricing.greeks(self.underlying, l.strike, years_to_expiry(l.expiry),
                               SETTINGS.risk_free_rate, l.iv, l.type)
            m = l.side * l.qty * 100
            tot["delta"] += g.delta * m
            tot["gamma"] += g.gamma * m
            tot["theta"] += g.theta * m
            tot["vega"] += g.vega * m
        return {k: round(v * self.contracts, 3) for k, v in tot.items()}

    def width(self) -> float:
        ks = sorted({l.strike for l in self.legs if l.type != "stock"})
        if len(ks) < 2:
            return 0.0
        # Widest single wing (verticals = width; condor = wider wing)
        puts = sorted(l.strike for l in self.legs if l.type == "put")
        calls = sorted(l.strike for l in self.legs if l.type == "call")
        w = [puts[-1] - puts[0] if len(puts) > 1 else 0, calls[-1] - calls[0] if len(calls) > 1 else 0]
        return max(w)

    def capital_required(self) -> float:
        """Approx. buying power: max loss for defined risk; collateral for CSP."""
        ml = self.max_loss()
        if math.isinf(ml):
            return math.inf
        if self.name == "Cash-Secured Put":
            return self.legs[0].strike * 100 * self.contracts - self.net_premium * 100 * self.contracts
        return ml

    def liquidity_ok(self) -> tuple[bool, list[str]]:
        issues = []
        for l in self.legs:
            if l.type == "stock":
                continue
            mid = (l.bid + l.ask) / 2 if l.bid > 0 and l.ask > 0 else l.price
            if mid <= 0 or l.bid <= 0:
                issues.append(f"{l.strike:g}{l.type[0].upper()}: no bid")
                continue
            if (l.ask - l.bid) / mid > SETTINGS.max_bid_ask_pct:
                issues.append(f"{l.strike:g}{l.type[0].upper()}: wide market {l.bid:.2f}/{l.ask:.2f}")
            if l.oi < SETTINGS.min_open_interest:
                issues.append(f"{l.strike:g}{l.type[0].upper()}: low open interest ({l.oi})")
        return (not issues), issues

    def summary(self, forecast_vol: float | None = None,
                log_returns: np.ndarray | None = None) -> dict:
        mp, ml = self.max_profit(), self.max_loss()
        d = {
            "ticker": self.ticker, "strategy": self.name, "direction": self.direction,
            "expiry": self.expiry, "legs": [l.describe() for l in self.legs],
            "contracts": self.contracts, "net_premium": round(self.net_premium, 2),
            "natural_premium": round(self.natural_premium, 2),
            "max_profit": None if math.isinf(mp) else round(mp, 2),
            "max_loss": None if math.isinf(ml) else round(ml, 2),
            "breakevens": self.breakevens(),
            "pop": round(self.pop(), 3),
            "greeks": self.greeks(),
        }
        if forecast_vol:
            d["pop_forecast"] = round(self.pop(forecast_vol), 3)
        if log_returns is not None:
            d["edge"] = self.edge(log_returns)
        if not math.isinf(ml) and ml > 0 and not math.isinf(mp):
            d["return_on_risk"] = round(mp / ml, 3)
        return d

    def to_legs_json(self) -> list[dict]:
        return [{k: v for k, v in asdict(l).items() if k in
                 ("type", "side", "strike", "expiry", "price", "qty", "symbol", "iv")} for l in self.legs]


# --------------------------------------------------------------------------
# Builders: pick strikes from a normalized chain (see data.chain)
# --------------------------------------------------------------------------

def _leg_from_row(row, side: int, qty: int = 1) -> Leg:
    return Leg(type=row["type"], side=side, strike=float(row["strike"]), expiry=row["expiry"],
               price=float(row["mid"]), qty=qty, symbol=row["symbol"], iv=float(row["iv"]),
               delta=float(row["delta"]), bid=float(row["bid"]), ask=float(row["ask"]),
               oi=int(row["oi"]))


def _usable(ch: pd.DataFrame, kind: str) -> pd.DataFrame:
    return ch[(ch.type == kind) & ch.delta.notna() & (ch.mid > 0)].sort_values("strike")


def _by_delta(ch: pd.DataFrame, kind: str, target: float) -> pd.Series | None:
    side = _usable(ch, kind)
    if side.empty:
        return None
    tgt = abs(target) if kind == "call" else -abs(target)
    return side.loc[(side.delta - tgt).abs().idxmin()]


def _by_strike(ch: pd.DataFrame, kind: str, strike: float) -> pd.Series | None:
    side = _usable(ch, kind)
    if side.empty:
        return None
    return side.loc[(side.strike - strike).abs().idxmin()]


def _width(S: float, ch: pd.DataFrame, width: float | None) -> float:
    if width:
        return width
    strikes = np.sort(ch.strike.unique())
    incr = float(np.median(np.diff(strikes[np.abs(strikes - S) < S * 0.1]))) if len(strikes) > 3 else 1.0
    w = S * SETTINGS.spread_width_pct
    # Keep 1 contract's max loss inside the per-trade risk budget
    # (width * 100 is the most a vertical can lose before the credit).
    budget_w = SETTINGS.account_size * SETTINGS.max_risk_per_trade / 100.0 / 0.8
    w = min(w, budget_w)
    return max(incr, math.floor(w / incr) * incr)


def _debit_width(S: float, ch: pd.DataFrame, width: float | None) -> float:
    """Debit spreads risk the whole debit (~55% of width), so they can be
    wider than credit spreads for the same risk budget."""
    if width:
        return width
    strikes = np.sort(ch.strike.unique())
    incr = float(np.median(np.diff(strikes[np.abs(strikes - S) < S * 0.1]))) if len(strikes) > 3 else 1.0
    budget_w = SETTINGS.account_size * SETTINGS.max_risk_per_trade / 100.0 / SETTINGS.max_debit_to_width
    w = min(S * SETTINGS.spread_width_pct * 2, budget_w)
    return max(incr, math.floor(w / incr) * incr)


def bull_put_spread(ticker, ch, delta=None, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    short = _by_delta(ch, "put", delta or SETTINGS.short_delta)
    if short is None:
        return None
    long_ = _by_strike(ch, "put", short.strike - _width(S, ch, width))
    if long_ is None or long_.strike >= short.strike:
        return None
    return Position("Bull Put Spread", ticker, S,
                    [_leg_from_row(short, -1), _leg_from_row(long_, +1)], "bullish", "credit")


def bear_call_spread(ticker, ch, delta=None, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    short = _by_delta(ch, "call", delta or SETTINGS.short_delta)
    if short is None:
        return None
    long_ = _by_strike(ch, "call", short.strike + _width(S, ch, width))
    if long_ is None or long_.strike <= short.strike:
        return None
    return Position("Bear Call Spread", ticker, S,
                    [_leg_from_row(short, -1), _leg_from_row(long_, +1)], "bearish", "credit")


def iron_condor(ticker, ch, delta=None, width=None) -> Position | None:
    d = delta or SETTINGS.condor_delta
    p = bull_put_spread(ticker, ch, d, width)
    c = bear_call_spread(ticker, ch, d, width)
    if not p or not c or p.legs[0].strike >= c.legs[0].strike:
        return None
    return Position("Iron Condor", ticker, p.underlying, p.legs + c.legs, "neutral", "credit")


def bull_call_spread(ticker, ch, delta=None, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    long_ = _by_delta(ch, "call", delta or SETTINGS.debit_long_delta)
    if long_ is None:
        return None
    short = _by_strike(ch, "call", long_.strike + _debit_width(S, ch, width))
    if short is None or short.strike <= long_.strike:
        return None
    return Position("Bull Call Spread", ticker, S,
                    [_leg_from_row(long_, +1), _leg_from_row(short, -1)], "bullish", "debit")


def bear_put_spread(ticker, ch, delta=None, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    long_ = _by_delta(ch, "put", delta or SETTINGS.debit_long_delta)
    if long_ is None:
        return None
    short = _by_strike(ch, "put", long_.strike - _debit_width(S, ch, width))
    if short is None or short.strike >= long_.strike:
        return None
    return Position("Bear Put Spread", ticker, S,
                    [_leg_from_row(long_, +1), _leg_from_row(short, -1)], "bearish", "debit")


def cash_secured_put(ticker, ch, delta=0.30, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    short = _by_delta(ch, "put", delta)
    if short is None:
        return None
    return Position("Cash-Secured Put", ticker, S, [_leg_from_row(short, -1)], "bullish", "credit")


def covered_call(ticker, ch, delta=0.30, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    short = _by_delta(ch, "call", delta)
    if short is None:
        return None
    return Position("Covered Call", ticker, S,
                    [Leg("stock", +1, price=S), _leg_from_row(short, -1)], "bullish", "stock")


def long_call(ticker, ch, delta=0.50, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    row = _by_delta(ch, "call", delta)
    return None if row is None else Position("Long Call", ticker, S, [_leg_from_row(row, +1)], "bullish", "debit")


def long_put(ticker, ch, delta=0.50, width=None) -> Position | None:
    S = float(ch.underlying.iloc[0])
    row = _by_delta(ch, "put", delta)
    return None if row is None else Position("Long Put", ticker, S, [_leg_from_row(row, +1)], "bearish", "debit")


BUILDERS = {
    "Bull Put Spread": bull_put_spread,
    "Bear Call Spread": bear_call_spread,
    "Iron Condor": iron_condor,
    "Bull Call Spread": bull_call_spread,
    "Bear Put Spread": bear_put_spread,
    "Cash-Secured Put": cash_secured_put,
    "Covered Call": covered_call,
    "Long Call": long_call,
    "Long Put": long_put,
}
