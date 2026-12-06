"""Alpaca paper-trading adapter (multi-leg options orders).

Setup:
  1. Create a free account at alpaca.markets, open the Paper Trading dashboard
  2. Generate API keys (paper), and make sure options trading is enabled
     (paper accounts have options approval level by default; check
     Account > Configuration if multi-leg orders get rejected)
  3. Put them in a .env file in the repo root (never commit it):
        ALPACA_API_KEY=...
        ALPACA_SECRET_KEY=...
"""
from __future__ import annotations

from ..config import alpaca_keys
from .base import Broker, OrderResult


class AlpacaBroker(Broker):
    name = "alpaca"

    def __init__(self, paper: bool = True):
        from alpaca.trading.client import TradingClient
        from alpaca.data.historical.option import OptionHistoricalDataClient

        key, secret = alpaca_keys()
        if not key or not secret:
            raise RuntimeError("Alpaca keys missing: set ALPACA_API_KEY / ALPACA_SECRET_KEY in .env")
        if not paper:
            raise RuntimeError("Live trading is disabled in this build. Paper first.")
        self.trading = TradingClient(key, secret, paper=True)
        self.data = OptionHistoricalDataClient(key, secret)

    def account(self) -> dict:
        a = self.trading.get_account()
        return {"broker": "alpaca", "equity": float(a.equity), "cash": float(a.cash),
                "buying_power": float(a.buying_power),
                "options_buying_power": float(getattr(a, "options_buying_power", 0) or 0),
                "options_level": getattr(a, "options_trading_level", None)}

    def quotes(self, symbols):
        from alpaca.data.requests import OptionLatestQuoteRequest
        if not symbols:
            return {}
        res = self.data.get_option_latest_quote(OptionLatestQuoteRequest(symbol_or_symbols=symbols))
        return {s: (float(q.bid_price or 0), float(q.ask_price or 0)) for s, q in res.items()}

    def _submit(self, legs, contracts, limit_price, closing: bool) -> OrderResult:
        from alpaca.trading.requests import LimitOrderRequest, OptionLegRequest
        from alpaca.trading.enums import OrderSide, OrderClass, TimeInForce, PositionIntent

        def side_for(l):
            s = -l["side"] if closing else l["side"]
            return OrderSide.BUY if s > 0 else OrderSide.SELL

        def intent_for(l):
            s = -l["side"] if closing else l["side"]
            if closing:
                return PositionIntent.BUY_TO_CLOSE if s > 0 else PositionIntent.SELL_TO_CLOSE
            return PositionIntent.BUY_TO_OPEN if s > 0 else PositionIntent.SELL_TO_OPEN

        opt_legs = [l for l in legs if l.get("type") != "stock"]
        # Price of THIS order: opening a credit spread = credit; closing it = debit.
        # Alpaca mleg convention: positive limit = debit paid, negative = credit received.
        order_premium = -limit_price if closing else limit_price   # + = we receive
        try:
            if len(opt_legs) == 1:
                l = opt_legs[0]
                req = LimitOrderRequest(symbol=l["symbol"], qty=contracts * l.get("qty", 1),
                                        side=side_for(l), time_in_force=TimeInForce.DAY,
                                        limit_price=round(abs(limit_price), 2),
                                        position_intent=intent_for(l))
            else:
                req = LimitOrderRequest(
                    qty=contracts, order_class=OrderClass.MLEG, time_in_force=TimeInForce.DAY,
                    limit_price=round(-order_premium, 2),
                    legs=[OptionLegRequest(symbol=l["symbol"], ratio_qty=l.get("qty", 1),
                                           side=side_for(l), position_intent=intent_for(l))
                          for l in opt_legs])
            o = self.trading.submit_order(req)
            return OrderResult(True, "pending", None, str(o.id), f"submitted ({o.status})")
        except Exception as e:
            return OrderResult(False, "rejected", message=str(e))

    def open(self, legs, contracts, limit_price):
        return self._submit(legs, contracts, limit_price, closing=False)

    def close(self, legs, contracts, limit_price):
        return self._submit(legs, contracts, limit_price, closing=True)

    def order_status(self, order_id: str) -> OrderResult:
        o = self.trading.get_order_by_id(order_id)
        st = str(o.status.value if hasattr(o.status, "value") else o.status)
        if st == "filled":
            # Rebuild the net premium from each leg's fill, so we don't depend
            # on the sign convention of the parent order's average price.
            legs = getattr(o, "legs", None) or [o]
            prem = 0.0
            for lg in legs:
                px = float(lg.filled_avg_price or 0)
                qty = float(lg.filled_qty or lg.qty or 1)
                ratio = qty / float(o.filled_qty or o.qty or 1) if legs is not None and lg is not o else 1.0
                side = str(lg.side.value if hasattr(lg.side, "value") else lg.side)
                prem += (px if side == "sell" else -px) * ratio
            return OrderResult(True, "filled", round(prem, 4), order_id)
        if st in ("canceled", "expired", "rejected"):
            return OrderResult(False, st, order_id=order_id)
        return OrderResult(True, "pending", order_id=order_id, message=st)

    def cancel(self, order_id: str):
        self.trading.cancel_order_by_id(order_id)


def get_broker(name: str | None = None) -> Broker:
    """'alpaca' if requested (or keys exist and name is None), else simulator."""
    from .sim import SimBroker
    key, secret = alpaca_keys()
    if name == "sim" or (name is None and not (key and secret)):
        return SimBroker()
    return AlpacaBroker()
