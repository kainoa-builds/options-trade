# Experiment changelog

Every change to `experiments.toml` gets an entry: date, change, why, evidence.

## 2026-12-06: initial variants
- **playbook**: baseline, full regime matrix.
- **put_spread_25d**: bull put spreads at 25 delta with 50% take profit. Best
  walk-forward combo on SPY (2010-18 in-sample Sharpe 0.29, 2019-26
  out-of-sample 0.60).
- **put_spread_high_iv**: same, only when IV rank >= 30. Backtest SPY
  2012-26: 168 trades, win 82%, PF 1.16 vs 1.05 unfiltered.
- **call_debit_drift**: bull call spreads, EV gate off. Backtest SPY 2012-26:
  597 trades, win 56%, PF 1.40, Sharpe 0.67.
