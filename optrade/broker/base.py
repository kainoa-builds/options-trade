"""Broker interface shared by the simulator and Alpaca."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class OrderResult:
    ok: bool
    status: str            # filled / pending / rejected
    # Net premium of THIS order per spread: + = cash received, - = cash paid.
    # (Closing a credit spread is a debit, so its fill_price is negative.)
    fill_price: float | None = None
    order_id: str | None = None
    message: str = ""


class Broker(ABC):
    name: str = "base"

    @abstractmethod
    def account(self) -> dict: ...

    @abstractmethod
    def open(self, legs: list[dict], contracts: int, limit_price: float) -> OrderResult:
        """legs: [{symbol, side(+1/-1), qty, type, strike, expiry}], limit = per-spread
        premium (+credit / -debit)."""

    @abstractmethod
    def close(self, legs: list[dict], contracts: int, limit_price: float) -> OrderResult:
        """Close previously opened legs. limit = per-spread premium of the closing
        trade expressed in the ORIGINAL position's convention (what the spread is
        worth now: + = it costs you to close a credit trade)."""

    @abstractmethod
    def quotes(self, symbols: list[str]) -> dict[str, tuple[float, float]]:
        """symbol -> (bid, ask)."""

    def order_status(self, order_id: str) -> OrderResult:
        return OrderResult(True, "filled", order_id=order_id)

    def mark(self, legs: list[dict]) -> dict:
        """Current per-spread premium (+credit/-debit) at mid and at natural."""
        q = self.quotes([l["symbol"] for l in legs if l.get("type") != "stock"])
        mid = nat = 0.0
        for l in legs:
            if l.get("type") == "stock":
                continue
            bid, ask = q.get(l["symbol"], (0.0, 0.0))
            m = (bid + ask) / 2 if bid > 0 and ask > 0 else max(bid, ask)
            mid += -l["side"] * l.get("qty", 1) * m
            # to CLOSE: buy back shorts at ask, sell longs at bid
            nat += -l["side"] * l.get("qty", 1) * (ask if l["side"] < 0 else bid)
        return {"mid": round(mid, 4), "natural": round(nat, 4), "quotes": q}
