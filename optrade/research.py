"""Research runner: backtest every strategy x ticker x filter and write a report.

Re-run after changing rules (python -m optrade research) and compare reports
over time. The report is the evidence for which rules stay in the playbook.
"""
from __future__ import annotations

from datetime import date
from dataclasses import replace

import pandas as pd

from .backtest import BTConfig, _market, run, grid
from .config import ROOT

STRATS = ["Bull Put Spread", "Cash-Secured Put", "Iron Condor", "Bear Call Spread",
          "Bull Call Spread", "Bear Put Spread"]
FILTERS = {
    "always": {},
    "playbook regime": {"use_regime_filter": True},
    "IV rank >= 30": {"min_iv_rank": 30.0},
    "IV rank < 30": {"max_iv_rank": 30.0},
}


def run_matrix(tickers: list[str] | None = None, start: str = "2012-01-01") -> str:
    tickers = tickers or ["SPY", "QQQ", "GLD"]
    rows = []
    for t in tickers:
        mkt = _market(t)
        for s in STRATS:
            for fname, f in FILTERS.items():
                r = run(t, replace(BTConfig(strategy=s, start=start), **f), mkt)
                st = r["stats"]
                rows.append({"ticker": t, "strategy": s, "filter": fname, "iv_source": r["iv_source"],
                             **{k: st.get(k) for k in ("trades", "win_rate", "expectancy",
                                                       "profit_factor", "cagr", "max_drawdown", "sharpe")}})
    df = pd.DataFrame(rows)
    wf = grid("SPY", BTConfig(strategy="Bull Put Spread", start="2010-01-01"),
              {"short_delta": [0.16, 0.25, 0.30], "take_profit": [0.5, 0.75, 1.0], "exit_dte": [0, 21]},
              split="2019-01-01")

    def md(d: pd.DataFrame) -> str:
        return d.to_markdown(index=False, floatfmt=".3f") if hasattr(d, "to_markdown") else d.to_string(index=False)

    best = df[df.trades >= 30].sort_values("sharpe", ascending=False).head(10)
    out = ROOT / "docs" / "RESEARCH_RESULTS.md"
    out.write_text(f"""# Backtest research results

Generated {date.today()} by `python -m optrade research`. Period: {start} to today.
Rules: 45 DTE entries weekly, max 3 open, 2% of a $25k account risked per trade,
50% take-profit, 2x-credit stop (debit: 50% stop), 21-DTE exit.

> How to read this: these are simulated prices (Black-Scholes using real
> historical volatility-index IV for SPY/QQQ/GLD), not real fills. Use it to
> compare rules against each other, not as a P&L promise. Low CAGR is expected:
> only ~6% of the account is at risk at any time.

## Top 10 by Sharpe (30+ trades)

{md(best)}

## Walk-forward: SPY bull put spread parameters

In-sample 2010-2018, out-of-sample 2019-today. Trust rules that work in BOTH.

{md(wf)}

## Full matrix

{md(df)}
""")
    return str(out)
