"""The rulebook: which strategy fits which market regime, and why.

Two questions decide the strategy:
  1. Direction (trend): bullish / neutral / bearish
  2. Volatility (IV rank): are options expensive (sell them) or cheap (buy them)?

                 | IV rank LOW (<25)  | IV rank MID         | IV rank HIGH (>50)
  ---------------+--------------------+---------------------+---------------------
  Bullish        | Bull Call Spread   | Bull Put Spread,    | Bull Put Spread,
                 |                    | Bull Call Spread    | Cash-Secured Put
  Neutral        | (wait / no trade)  | Iron Condor         | Iron Condor
  Bearish        | Bear Put Spread    | Bear Call Spread,   | Bear Call Spread
                 |                    | Bear Put Spread     |

See docs/PLAYBOOK.md for the research and reasoning behind each rule.
"""
from __future__ import annotations

from .config import SETTINGS

MATRIX = {
    ("bullish", "low"): ["Bull Call Spread"],
    ("bullish", "mid"): ["Bull Put Spread", "Bull Call Spread"],
    ("bullish", "high"): ["Bull Put Spread", "Cash-Secured Put"],
    ("neutral", "low"): [],
    ("neutral", "mid"): ["Iron Condor"],
    ("neutral", "high"): ["Iron Condor"],
    ("bearish", "low"): ["Bear Put Spread"],
    ("bearish", "mid"): ["Bear Call Spread", "Bear Put Spread"],
    ("bearish", "high"): ["Bear Call Spread"],
}

WHY = {
    "Bull Put Spread": "Sell a put spread below the market: you profit if the stock stays above the short strike. Collects rich premium when IV is elevated; defined risk.",
    "Bear Call Spread": "Sell a call spread above the market: profit if the stock stays below the short strike. The bearish mirror of the bull put.",
    "Iron Condor": "Sell both a put spread and a call spread: profit if the stock stays in a range. Best when IV is high and there's no clear trend.",
    "Bull Call Spread": "Buy a call spread: a cheaper, defined-risk bullish bet. Preferred when options are cheap (low IV) so you're not overpaying for premium.",
    "Bear Put Spread": "Buy a put spread: defined-risk bearish bet. Best when IV is low.",
    "Cash-Secured Put": "Sell a put backed by cash to buy 100 shares: get paid to wait for a lower entry price on a stock you'd own. Needs a lot of capital.",
    "Covered Call": "Own 100 shares and sell a call against them for income; caps your upside.",
    "Long Call": "Buy a call: unlimited upside, but you fight time decay and usually overpay for volatility. Low win rate.",
    "Long Put": "Buy a put: bearish bet or hedge. Fights time decay.",
}


def iv_bucket(ivr: float | None) -> str:
    if ivr is None:
        return "mid"
    if ivr >= SETTINGS.high_iv_rank:
        return "high"
    if ivr <= SETTINGS.low_iv_rank:
        return "low"
    return "mid"


def strategies_for(trend: str, ivr: float | None) -> list[str]:
    return MATRIX.get((trend, iv_bucket(ivr)), [])
