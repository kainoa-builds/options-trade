"""Central settings for the system.

Every rule the system trades by lives here, so refining the model means
changing numbers in one place (or in config.local.toml) and re-running the
backtest/paper results to see if it helped.
"""
from __future__ import annotations

import os
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass, field, fields, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "optrade.db"
LOCAL_CONFIG = ROOT / "config.local.toml"


@dataclass
class Settings:
    # --- Universe -----------------------------------------------------------
    watchlist: list[str] = field(default_factory=lambda: [
        # Liquid ETFs and mega-caps: tight bid/ask spreads matter a lot for
        # small accounts, so start with the most liquid chains in the market.
        "SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN", "META",
        "GOOGL", "AMD", "TSLA", "JPM", "XLF", "SMH", "GLD",
    ])

    # --- Account / risk -----------------------------------------------------
    account_size: float = 25_000.0      # equity used for sizing (set to what you'd really trade)
    max_risk_per_trade: float = 0.02     # 2% of equity max loss per trade
    max_total_risk: float = 0.30         # 30% of equity at risk across all trades
    max_positions_per_ticker: int = 1

    # --- Entry rules --------------------------------------------------------
    target_dte: int = 45                 # aim for ~45 days to expiration
    min_dte: int = 25
    max_dte: int = 60
    short_delta: float = 0.25            # credit spreads: sell ~25 delta
    condor_delta: float = 0.16           # iron condor: sell ~16 delta wings
    debit_long_delta: float = 0.60       # debit spreads: buy ~60 delta
    spread_width_pct: float = 0.025      # wing width as % of stock price
    min_credit_to_width: float = 0.20    # credit spreads must collect >= 20% of width
    max_debit_to_width: float = 0.55     # debit spreads pay <= 55% of width
    min_edge_ev: float = 0.0             # trade only if expected value (after slippage) > this $

    # --- Volatility regime --------------------------------------------------
    high_iv_rank: float = 50.0           # IV rank above this = sell premium
    low_iv_rank: float = 25.0            # IV rank below this = buy premium

    # --- Liquidity filters --------------------------------------------------
    min_open_interest: int = 100
    max_bid_ask_pct: float = 0.15        # (ask-bid)/mid per leg
    min_underlying_price: float = 20.0

    # --- Exit rules (managing winners/losers) --------------------------------
    take_profit_credit: float = 0.50     # close credit trades at 50% of max profit
    take_profit_debit: float = 0.75      # close debit trades at 75% of max profit
    stop_loss_credit: float = 2.0        # close if loss = 2x credit received
    stop_loss_debit: float = 0.50        # close if debit trade loses 50%
    exit_dte: int = 21                   # close anything still open at 21 DTE

    # --- Model --------------------------------------------------------------
    risk_free_rate: float = 0.04

    # --- Experiments ----------------------------------------------------------
    variant: str = "manual"              # which experiment arm a trade belongs to
    strategies: list[str] = field(default_factory=list)  # empty = use the playbook matrix
    min_iv_rank: float | None = None     # skip tickers below this IV rank
    max_iv_rank: float | None = None     # skip tickers above this IV rank

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        if LOCAL_CONFIG.exists():
            with open(LOCAL_CONFIG, "rb") as f:
                overrides = tomllib.load(f)
            valid = {f.name for f in fields(cls)}
            for k, v in overrides.items():
                if k in valid:
                    setattr(s, k, v)
        return s

    def to_dict(self) -> dict:
        return asdict(self)


@contextmanager
def use_settings(overrides: dict | None):
    """Temporarily apply setting overrides (e.g. for one experiment variant)."""
    overrides = overrides or {}
    valid = {f.name for f in fields(Settings)}
    old = {k: getattr(SETTINGS, k) for k in overrides if k in valid}
    try:
        for k, v in overrides.items():
            if k in valid:
                setattr(SETTINGS, k, v)
        yield SETTINGS
    finally:
        for k, v in old.items():
            setattr(SETTINGS, k, v)


def alpaca_keys() -> tuple[str | None, str | None]:
    """Read Alpaca paper keys from the environment or a local .env file."""
    key, secret = os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_SECRET_KEY")
    env_file = ROOT / ".env"
    if (not key or not secret) and env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k == "ALPACA_API_KEY" and not key:
                    key = v
                elif k == "ALPACA_SECRET_KEY" and not secret:
                    secret = v
    return key, secret


SETTINGS = Settings.load()
DATA_DIR.mkdir(exist_ok=True)
