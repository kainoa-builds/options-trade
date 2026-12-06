"""Local paper broker: fills against live Yahoo quotes with realistic slippage.

No account or API keys needed. Fills assume a patient limit order that gives
up 25% of each leg's bid/ask spread versus the mid price.
"""
from __future__ import annotations

import uuid

import yfinance as yf

from ..config import SETTINGS
from ..db import connect
from .base import Broker, OrderResult

SLIP = 0.25


class SimBroker(Broker):
    name = "sim"

    def account(self) -> dict:
        with connect() as c:
            realized = c.execute(
                "SELECT COALESCE(SUM(pnl),0) FROM trades WHERE status='closed' AND broker='sim'").fetchone()[0]
            at_risk = c.execute(
                "SELECT COALESCE(SUM(max_loss),0) FROM trades WHERE status='open' AND broker='sim'").fetchone()[0]
        equity = SETTINGS.account_size + realized
        return {"broker": "sim", "equity": equity, "realized_pnl": realized,
                "at_risk": at_risk, "buying_power": equity - at_risk}

    def quotes(self, symbols: list[str]) -> dict[str, tuple[float, float]]:
        from ..data import chain
        out = {}
        # group by (underlying, expiry) parsed from OCC symbol: ROOT YYMMDD C/P STRIKE
        groups: dict[tuple[str, str], list[str]] = {}
        for s in symbols:
            root, rest = s[:-15], s[-15:]
            exp = f"20{rest[0:2]}-{rest[2:4]}-{rest[4:6]}"
            groups.setdefault((root, exp), []).append(s)
        for (root, exp), syms in groups.items():
            try:
                ch = chain(root, exp).set_index("symbol")
            except Exception:
                continue
            for s in syms:
                if s in ch.index:
                    r = ch.loc[s]
                    out[s] = (float(r.bid), float(r.ask))
        return out

    def _fill(self, legs, closing: bool) -> float:
        q = self.quotes([l["symbol"] for l in legs])
        prem = 0.0
        for l in legs:
            bid, ask = q.get(l["symbol"], (0.0, 0.0))
            mid = (bid + ask) / 2 if bid > 0 and ask > 0 else max(bid, ask)
            half = (ask - bid) * SLIP if bid > 0 and ask > 0 else 0.0
            # side of THIS order: opening uses leg side, closing reverses it
            side = -l["side"] if closing else l["side"]
            px = mid + half if side > 0 else mid - half   # buy higher, sell lower
            prem += -l["side"] * l.get("qty", 1) * px      # in original-position terms
        return round(prem, 2)

    def open(self, legs, contracts, limit_price) -> OrderResult:
        fill = self._fill(legs, closing=False)
        # credit: need fill >= limit ; debit (negative): need fill >= limit too
        if fill + 1e-9 < limit_price:
            return OrderResult(False, "rejected", fill, message=f"market {fill:.2f} worse than limit {limit_price:.2f}")
        return OrderResult(True, "filled", fill, "sim-" + uuid.uuid4().hex[:10])

    def close(self, legs, contracts, limit_price) -> OrderResult:
        value = self._fill(legs, closing=True)    # spread value, original convention
        return OrderResult(True, "filled", -value, "sim-" + uuid.uuid4().hex[:10])
