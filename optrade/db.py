"""SQLite storage: trade journal, IV history snapshots, scan log."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS iv_history (
    ticker TEXT NOT NULL,
    date   TEXT NOT NULL,
    atm_iv REAL NOT NULL,
    hv20   REAL,
    price  REAL,
    PRIMARY KEY (ticker, date)
);

CREATE TABLE IF NOT EXISTS trades (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    opened_at     TEXT NOT NULL,
    closed_at     TEXT,
    ticker        TEXT NOT NULL,
    strategy      TEXT NOT NULL,
    direction     TEXT,           -- bullish / bearish / neutral
    legs_json     TEXT NOT NULL,  -- list of legs (symbol, type, strike, expiry, side, qty)
    contracts     INTEGER NOT NULL,
    entry_price   REAL NOT NULL,  -- per spread, + = credit received, - = debit paid
    exit_price    REAL,           -- per spread, cost to close (same sign convention)
    max_profit    REAL,           -- $ for the whole position
    max_loss      REAL,           -- $ for the whole position (positive number)
    pop           REAL,           -- probability of profit at entry
    iv_rank       REAL,
    underlying_at_entry REAL,
    underlying_at_exit  REAL,
    regime        TEXT,
    thesis        TEXT,
    exit_reason   TEXT,
    pnl           REAL,           -- realized $
    status        TEXT NOT NULL DEFAULT 'open',  -- pending_open / open / pending_close / closed / cancelled
    broker        TEXT NOT NULL DEFAULT 'sim',   -- sim / alpaca
    broker_order_id TEXT,
    close_order_id  TEXT,
    last_mark     REAL,           -- latest spread value (original convention)
    last_marked_at TEXT,
    notes         TEXT,
    lesson        TEXT,           -- what you learned (fill this in!)
    grade         TEXT,           -- A-F: did you follow the plan? (not: did it win)
    variant       TEXT DEFAULT 'manual',  -- experiment arm (see experiments.toml)
    dte_at_entry  INTEGER,
    short_delta   REAL,
    vol_premium   REAL,           -- IV minus our vol forecast at entry
    edge_ev       REAL            -- model expected value at entry ($)
);

CREATE TABLE IF NOT EXISTS scans (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at    TEXT NOT NULL,
    ticker    TEXT NOT NULL,
    strategy  TEXT NOT NULL,
    score     REAL,
    details_json TEXT
);
"""


MIGRATIONS = {  # columns added after the first release
    "trades": {"variant": "TEXT DEFAULT 'manual'", "dte_at_entry": "INTEGER",
               "short_delta": "REAL", "vol_premium": "REAL", "edge_ev": "REAL"},
}


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
