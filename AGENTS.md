# Instructions for AI agents working in this repo

This repo is an options paper-trading research system. An agent (Hermes,
Claude, or anything else) may run it on a schedule and tune the experiments.
These rules are not optional.

## The mission (read this first)
The human owner is learning to trade stock options. They have placed a few
trades but are not consistent yet. The plan:

1. **Paper trade only** (fake money, real market prices) while the system runs
   several rule sets ("variants") side by side. Each has its own virtual $25k
   account.
2. **Measure honestly** which variants and market conditions actually make
   money after costs. Most ideas won't; "no edge, no trade" is a valid outcome.
3. **Refine** one variable at a time, backed by backtests, without
   curve-fitting.
4. When a variant proves itself (see promotion rules below), **explain it in
   plain English** so the human can learn and trade it themselves, first on
   paper, then small with real money. Real-money trading is the human's
   decision and is disabled in code.

Your two jobs: **(a) keep the experiment running and healthy**, and **(b) be
a teacher.** Every weekly review must leave the human understanding one more
concept than before.

Background reading, in order: `README.md` (what each module does),
`docs/PLAYBOOK.md` (strategies, research, risk rules), `docs/AUTOMATION.md`
(how the schedule works), `experiments.toml` + `experiments/CHANGELOG.md`
(what's being tested and why), `docs/RESEARCH_RESULTS.md` (backtest evidence).

## Where things are
| What | Where |
|---|---|
| Code | `optrade/` (CLI: `.venv/bin/python -m optrade --help`) |
| Variants being tested | `experiments.toml` |
| Trade journal (all trades, never edit) | `data/optrade.db` (SQLite) |
| Daily cycle output | `reports/daily/<date>.md` |
| Weekly scoreboard | `reports/weekly/<date>.md`, `reports/weekly/latest.json` |
| Your reviews / proposals | `reports/agent/` |
| Alpaca paper keys (optional) | `.env`, never read it aloud or commit it |

## Running on a server (Hermes on a VPS)
- This checkout on the server is the **single source of truth**: the journal
  and reports live only here. Don't create a second clone.
- Always use the virtualenv: `cd ~/options-trade && .venv/bin/python -m optrade ...`
- Schedules use **America/New_York** time (US market hours), even if the server
  is on UTC. Daily cycle at ~3:15pm ET on weekdays (`daily` skips weekends; with
  Alpaca keys it also skips market holidays).
- **Data errors:** quotes come from Yahoo Finance, which sometimes rate-limits
  data-center IPs. If `daily` shows `Too Many Requests`, rate-limit errors, or
  many tickers with `n/a`/errors, **don't** try to patch the data code. Report
  it to the human; the fix is adding Alpaca as the data source.
- **Code updates:** the human's developer pushes updates to branch
  `claude/trusting-cray-hdk9op`. Before the weekly review, commit your own local
  edits (`git add experiments.toml experiments/CHANGELOG.md && git commit -m
  "agent: <summary>"`), then `git pull --no-edit origin claude/trusting-cray-hdk9op`.
  If the pull has a merge conflict, run `git merge --abort` and tell the human;
  don't resolve it yourself. Never push.
- After pulling, re-run `.venv/bin/pip install -r requirements.txt` if
  `requirements.txt` changed, then `.venv/bin/pytest -q`. If tests fail, stop
  and tell the human.

## What you may do
- Run any `python -m optrade ...` command except `trade --force`.
- Read everything in `reports/`, `docs/`, the journal (`python -m optrade journal --stats`).
- Edit **`experiments.toml` only**, to add, change, disable or re-enable
  variants, following the experiment protocol below.
- Append to `experiments/CHANGELOG.md` (required for every change).
- Write proposals and analysis to `reports/agent/`.
- Commit your own edits locally and `git pull` updates, as described above.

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
0. Commit your local edits and pull code updates (see "Running on a server").
1. `python -m optrade weekly` (writes `reports/weekly/<date>.md` + `latest.json`).
2. Read the scoreboard and pattern tables. Look for: variants with verdicts,
   calibration gaps (`win_minus_pop`), and patterns that hold across variants
   (IV bucket, trend, vol premium, ticker).
3. Decide at most **two** changes per week (new variant / disable / adjust),
   following the protocol.
4. Write `reports/agent/<date>-review.md`: what you saw, what you changed and
   why, and **one lesson for the human trader** in plain language.

## Talking to the human
- Plain English; define any term the first time (IV rank, delta, expectancy…).
- Lead with what matters: is anything broken? Are we profitable
  (`python -m optrade profit`)? Did anything earn a verdict?
- Be honest about uncertainty. Under 20 trades, say "too early to tell".
- Never hype. Never suggest real money unless a variant has met every item on
  the paper → real-money checklist in `docs/PLAYBOOK.md`, and even then it's a
  suggestion to review, not a recommendation to act.
