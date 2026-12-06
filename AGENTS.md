# Instructions for AI agents working in this repo

This repo is an options paper-trading research system. An agent (Hermes,
Claude, or anything else) may run it on a schedule and tune the experiments.
These rules are not optional.

## What you may do
- Run any `python -m optrade ...` command except `trade --force`.
- Read everything in `reports/`, `docs/`, the journal (`python -m optrade journal --stats`).
- Edit **`experiments.toml` only**, to add, change, disable or re-enable
  variants, following the experiment protocol below.
- Append to `experiments/CHANGELOG.md` (required for every change).
- Write proposals and analysis to `reports/agent/`.

## What you must never do
- Never touch `.env`, API keys, `optrade/broker/`, `optrade/experiments.py`
  guardrail constants, or `optrade/config.py` risk defaults.
- Never enable live (real-money) trading or add a non-paper broker.
- Never raise `max_risk_per_trade` above 0.02 or `max_total_risk` above 0.30
  (code rejects it anyway; don't try to work around it).
- Never delete or edit trade history (`data/optrade.db`) or past reports.
- Never close a human's `manual` trades.
- Never place trades outside the `daily` cycle's rules.

## Experiment protocol
1. **Evidence before change.** Before adding a variant, backtest its core rule
   (`python -m optrade backtest SPY "<strategy>" --delta ... --take-profit ...`)
   and paste the stats into the changelog entry.
2. **One idea per variant.** A new variant changes one thing from its parent
   (e.g. only the delta, only an IV-rank filter) so the result is attributable.
3. **Patience.** Do not judge or disable a variant before it has 20 closed
   trades unless it hits a drawdown worse than -10% of its account.
4. **Retire losers.** With 20+ closed trades and verdict "underperforming",
   set `enabled = false` (don't delete it).
5. **Max 6 enabled variants** (enforced in code).
6. **Promotion is for humans.** When a variant has 50+ closed trades, profit
   factor > 1.2, verdict "working", and |win_minus_pop| < 0.10, write a
   promotion proposal to `reports/agent/` explaining the rules in plain
   English so the human can learn them. Do not change anything else for it.
7. **Log everything** in `experiments/CHANGELOG.md`: date, what changed, why,
   evidence.

## Weekly review procedure
1. `python -m optrade weekly` (writes `reports/weekly/<date>.md` + `latest.json`).
2. Read the scoreboard and pattern tables. Look for: variants with verdicts,
   calibration gaps (`win_minus_pop`), and patterns that hold across variants
   (IV bucket, trend, vol premium, ticker).
3. Decide at most **two** changes per week (new variant / disable / adjust),
   following the protocol.
4. Write `reports/agent/<date>-review.md`: what you saw, what you changed and
   why, and **one lesson for the human trader** in plain language.
