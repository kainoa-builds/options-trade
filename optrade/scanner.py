"""Scanner: run the playbook across the watchlist and rank trade ideas.

For each ticker:
  1. classify the trend and measure IV rank
  2. look up which strategies the playbook allows
  3. build each strategy from the live chain
  4. apply hard rules (liquidity, credit/debit vs width, earnings)
  5. score by expected value per $ risked under our own vol forecast,
     using the stock's real historical return distribution (fat tails)
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime

from . import data, playbook, risk
from .config import SETTINGS
from .db import connect
from .indicators import classify
from .strategies import BUILDERS, Position


@dataclass
class Idea:
    ticker: str
    strategy: str
    position: Position | None
    score: float
    passed: bool
    reasons: list[str] = field(default_factory=list)   # why it failed rules
    context: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    sizing: dict = field(default_factory=dict)

    def row(self) -> dict:
        s = self.summary
        e = s.get("edge", {})
        return {
            "ticker": self.ticker, "strategy": self.strategy, "pass": self.passed,
            "score": round(self.score, 2), "trend": self.context.get("trend"),
            "iv_rank": self.context.get("iv_rank"), "expiry": s.get("expiry"),
            "dte": self.context.get("dte"), "legs": " / ".join(s.get("legs", [])),
            "premium": s.get("net_premium"), "max_profit": s.get("max_profit"),
            "max_loss": s.get("max_loss"), "pop": s.get("pop"),
            "edge_ev": e.get("ev"), "edge_win": e.get("win_rate"),
            "contracts": self.sizing.get("contracts"),
            "issues": "; ".join(self.reasons),
        }


def rule_check(pos: Position, earnings: date | None) -> list[str]:
    reasons = []
    ok, liq = pos.liquidity_ok()
    reasons += liq
    width = pos.width()
    if pos.category == "credit" and width > 0:
        ratio = pos.net_premium / width
        if ratio < SETTINGS.min_credit_to_width:
            reasons.append(f"credit only {ratio:.0%} of width (< {SETTINGS.min_credit_to_width:.0%})")
    if pos.category == "debit" and width > 0:
        ratio = -pos.net_premium / width
        if ratio > SETTINGS.max_debit_to_width:
            reasons.append(f"debit {ratio:.0%} of width (> {SETTINGS.max_debit_to_width:.0%})")
    if earnings and date.today() <= earnings <= date.fromisoformat(pos.expiry):
        reasons.append(f"earnings {earnings} before expiry (binary event)")
    if pos.underlying < SETTINGS.min_underlying_price:
        reasons.append("stock price too low")
    return reasons


def analyze_ticker(ticker: str, strategies: list[str] | None = None) -> tuple[dict, list[Idea]]:
    hist = data.history(ticker)
    reg = classify(hist)
    expiry = data.pick_expiry(ticker)
    ctx = {"ticker": ticker, "price": round(reg.price, 2), "trend": reg.trend,
           "trend_score": reg.trend_score, "rsi": round(reg.rsi, 1),
           "hv20": round(reg.hv20, 3), "notes": reg.notes, "expiry": expiry}
    if not expiry:
        ctx["error"] = "no expiry in DTE window"
        return ctx, []
    ivr = data.iv_rank(ticker, data.atm_iv(ticker, expiry))
    fv = data.forecast_vol(ticker)
    earn = data.next_earnings(ticker)
    d = data.dte(expiry)
    ctx.update({"iv": ivr["iv"], "iv_rank": ivr["iv_rank"], "iv_source": ivr["source"],
                "forecast_vol": round(fv, 3), "iv_bucket": playbook.iv_bucket(ivr["iv_rank"]),
                "earnings": earn.isoformat() if earn else None, "dte": d})
    if ivr["iv"]:
        ctx["vol_premium"] = round(ivr["iv"] - fv, 3)   # + means options are rich vs forecast

    chosen = strategies or SETTINGS.strategies or playbook.strategies_for(reg.trend, ivr["iv_rank"])
    ivr_now = ivr["iv_rank"]
    if not strategies and ivr_now is not None and (
            (SETTINGS.min_iv_rank is not None and ivr_now < SETTINGS.min_iv_rank)
            or (SETTINGS.max_iv_rank is not None and ivr_now > SETTINGS.max_iv_rank)):
        chosen = []
        ctx["skipped"] = f"IV rank {ivr_now} outside variant range"
    ctx["playbook"] = chosen
    if not chosen:
        return ctx, []
    ch = data.chain(ticker, expiry)
    lr = data.return_distribution(ticker, d, fv)
    ideas = []
    for name in chosen:
        pos = BUILDERS[name](ticker, ch)
        if pos is None:
            ideas.append(Idea(ticker, name, None, -999, False, ["could not build from chain"], ctx))
            continue
        summ = pos.summary(fv, lr)
        reasons = rule_check(pos, earn)
        if not risk.allowed_ticker(ticker):
            reasons.append("already have a position in this ticker")
        ml = summ["max_loss"] or math.inf
        sz = risk.size(ml)
        if name != "Cash-Secured Put" and sz["contracts"] == 0:
            reasons.append(sz["reason"])
        ev = summ["edge"]["ev"]
        pos._edge_ev = ev
        if ev <= SETTINGS.min_edge_ev:
            reasons.append(f"no edge: expected value ${ev:,.0f} after slippage")
        score = 100 * ev / ml if ml and not math.isinf(ml) else -999
        ideas.append(Idea(ticker, name, pos, score, not reasons, reasons, ctx, summ, sz))
    return ctx, ideas


def scan(tickers: list[str] | None = None, progress=None) -> tuple[list[dict], list[Idea]]:
    tickers = tickers or SETTINGS.watchlist
    contexts, ideas = [], []
    for i, t in enumerate(tickers):
        if progress:
            progress(i, len(tickers), t)
        try:
            ctx, its = analyze_ticker(t)
        except Exception as e:  # keep scanning other tickers
            ctx, its = {"ticker": t, "error": str(e)}, []
        contexts.append(ctx)
        ideas.extend(its)
    ideas.sort(key=lambda x: (x.passed, x.score), reverse=True)
    _log(ideas)
    return contexts, ideas


def _log(ideas: list[Idea]):
    now = datetime.now().isoformat(timespec="seconds")
    with connect() as c:
        c.executemany("INSERT INTO scans (run_at, ticker, strategy, score, details_json) VALUES (?,?,?,?,?)",
                      [(now, i.ticker, i.strategy, i.score, json.dumps(i.row(), default=str)) for i in ideas])
