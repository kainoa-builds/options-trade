"""Offline tests for the math: run with `pytest -q` (no network needed)."""
import math

import numpy as np
import pandas as pd
import pytest

from optrade import pricing
from optrade.strategies import Leg, Position
from optrade import backtest as B


def test_put_call_parity():
    S, K, T, r, s = 100, 105, 0.5, 0.04, 0.3
    c = pricing.bs_price(S, K, T, r, s, "call")
    p = pricing.bs_price(S, K, T, r, s, "put")
    assert c - p == pytest.approx(S - K * math.exp(-r * T), abs=1e-8)


def test_greeks_match_finite_differences():
    S, K, T, r, s = 100, 100, 0.25, 0.03, 0.25
    g = pricing.greeks(S, K, T, r, s, "call")
    h = 0.01
    up, dn = pricing.bs_price(S + h, K, T, r, s), pricing.bs_price(S - h, K, T, r, s)
    assert g.delta == pytest.approx((up - dn) / (2 * h), rel=1e-4)
    assert g.gamma == pytest.approx((up - 2 * g.price + dn) / h**2, rel=1e-3)
    vega_fd = (pricing.bs_price(S, K, T, r, s + 0.01) - pricing.bs_price(S, K, T, r, s - 0.01)) / 2
    assert g.vega == pytest.approx(vega_fd, rel=1e-3)
    theta_fd = pricing.bs_price(S, K, T - 1 / 365, r, s) - g.price
    assert g.theta == pytest.approx(theta_fd, rel=2e-2)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_implied_vol_round_trip(kind):
    price = pricing.bs_price(250, 240, 0.2, 0.04, 0.37, kind)
    assert pricing.implied_vol(price, 250, 240, 0.2, 0.04, kind) == pytest.approx(0.37, abs=1e-5)


def test_strike_for_delta():
    S, T, r, s = 100, 45 / 365, 0.04, 0.3
    k = pricing.strike_for_delta(S, T, r, s, 0.25, "put")
    assert pricing.greeks(S, k, T, r, s, "put").delta == pytest.approx(-0.25, abs=1e-6)


def _bull_put(credit_short=2.0, credit_long=1.0):
    return Position("Bull Put Spread", "TEST", 100.0, [
        Leg("put", -1, 95, "2099-01-01", credit_short, iv=0.3),
        Leg("put", +1, 90, "2099-01-01", credit_long, iv=0.3)], "bullish", "credit")


def test_vertical_risk_profile():
    p = _bull_put()
    assert p.net_premium == pytest.approx(1.0)
    assert p.max_profit() == pytest.approx(100.0)
    assert p.max_loss() == pytest.approx(400.0)
    assert p.breakevens() == [94.0]
    assert p.width() == 5


def test_unbounded_detection():
    p = Position("Long Call", "TEST", 100.0, [Leg("call", +1, 100, "2099-01-01", 3.0, iv=0.3)])
    assert math.isinf(p.max_profit()) and p.max_loss() == pytest.approx(300.0)


def test_edge_accounts_for_slippage():
    p = _bull_put()
    flat = np.zeros(1000)  # stock never moves: spread expires worthless
    e = p.edge(flat, slippage=0.10)
    assert e["ev"] == pytest.approx(100.0 - 10.0)
    assert e["win_rate"] == 1.0


def _flat_market(n=600, price=100.0, iv=0.2):
    idx = pd.bdate_range("2015-01-01", periods=n)
    return pd.DataFrame({"close": price, "iv": iv, "iv_src": "test", "hv20": iv,
                         "trend": "neutral"}, index=idx)


def test_backtest_flat_market_credit_spread_wins():
    """A stock that never moves: short premium must make money every time."""
    r = B.run("TEST", B.BTConfig(strategy="Bull Put Spread", cost_pct=0, min_cost=0), _flat_market())
    t = r["trades"]
    assert len(t) > 10
    assert (t.pnl > 0).all()
    assert set(t.reason) <= {"take profit", "time exit"}


def test_backtest_crash_hits_stop():
    m = _flat_market()
    m.loc[m.index[300]:, "close"] = 70.0     # 30% gap down
    r = B.run("TEST", B.BTConfig(strategy="Bull Put Spread", cost_pct=0, min_cost=0), m)
    t = r["trades"]
    crash = t[t.exit.astype(str) == str(m.index[300].date())]
    assert len(crash) > 0 and (crash.pnl < 0).all() and (crash.reason == "stop loss").all()


def test_experiment_guardrails(tmp_path):
    from optrade import experiments as X
    ok = tmp_path / "ok.toml"
    ok.write_text('[variants.a]\nsettings = { short_delta = 0.3 }\n')
    assert X.load(ok)["a"]["broker"] == "sim"
    bad = tmp_path / "bad.toml"
    bad.write_text('[variants.a]\nsettings = { max_risk_per_trade = 0.05 }\n')
    with pytest.raises(X.GuardrailError):
        X.load(bad)
    many = tmp_path / "many.toml"
    many.write_text("".join(f"[variants.v{i}]\nsettings = {{}}\n" for i in range(7)))
    with pytest.raises(X.GuardrailError):
        X.load(many)
    live = tmp_path / "live.toml"
    live.write_text('[variants.a]\nbroker = "live"\nsettings = {}\n')
    with pytest.raises(X.GuardrailError):
        X.load(live)


def test_use_settings_restores():
    from optrade.config import SETTINGS, use_settings
    before = SETTINGS.short_delta
    with use_settings({"short_delta": 0.11, "variant": "x"}):
        assert SETTINGS.short_delta == 0.11 and SETTINGS.variant == "x"
    assert SETTINGS.short_delta == before and SETTINGS.variant == "manual"


def test_nyse_holidays():
    from datetime import date
    from optrade.experiments import nyse_holidays, is_trading_day
    h26, h27 = nyse_holidays(2026), nyse_holidays(2027)
    assert date(2026, 12, 25) in h26 and date(2026, 11, 26) in h26     # Christmas, Thanksgiving
    assert date(2026, 4, 3) in h26 and date(2026, 7, 3) in h26          # Good Friday, July 4 observed (Sat)
    assert date(2027, 1, 1) in h27 and date(2027, 3, 26) in h27         # New Year, Good Friday 2027
    assert date(2027, 1, 18) in h27 and date(2027, 6, 18) in h27        # MLK, Juneteenth observed (Sat)
    assert not is_trading_day(date(2026, 12, 25))
    assert not is_trading_day(date(2026, 12, 6))                         # Sunday
    assert is_trading_day(date(2026, 12, 7))
