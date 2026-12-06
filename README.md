# optrade: a system for learning to trade stock options

A research, paper-trading and journaling system for options on US stocks and
ETFs. The goal is to get sharp *before* risking real money: find which rules
have an edge, trade them on paper against live quotes, measure the results
honestly, refine, repeat.

> Not financial advice. No model predicts markets reliably. This system's job
> is to keep you disciplined, measure what works, and stop you from doing the
> things that make most options traders lose.

## What's in it

| Module | What it does |
|---|---|
| `pricing.py` | Black-Scholes, Greeks, implied vol solver, probabilities, expected move |
| `data.py` | Live chains (Yahoo), our own IV/Greeks per contract, IV rank (true from VIX/VXN/GVZ, or proxy), vol forecast, fat-tailed return distributions |
| `indicators.py` | Trend regime (20/50/200-day MAs), RSI, historical vol |
| `strategies.py` | Builds 9 strategies from a live chain; payoff, max profit/loss, breakevens, POP, Greeks, **edge** (EV after slippage using the stock's real return history) |
| `playbook.py` | Regime matrix: which strategy for which trend × IV |
| `scanner.py` | Runs the playbook across the watchlist; hard rules + ranking; explains every rejection |
| `risk.py` | Position sizing (2%/trade, 30% total), one position per ticker |
| `broker/` | `sim` (local paper fills vs live quotes) and `alpaca` (real paper account, multi-leg orders) |
| `manager.py` | Places trades, syncs fills, marks positions, enforces exits (50% profit, 2× stop, 21 DTE) |
| `journal.py` | SQLite trade log with thesis, lesson, process grade; stats by strategy/regime |
| `backtest.py` | Replays the rules over 10+ years; walk-forward parameter grid |
| `research.py` | Strategy × ticker × filter matrix → `docs/RESEARCH_RESULTS.md` |
| `app/dashboard.py` | Web dashboard: Scanner, Strategy Lab (payoff charts), Positions, Journal, Backtest, Playbook |

Read **[docs/PLAYBOOK.md](docs/PLAYBOOK.md)** first: it's the strategy
research and the rules.

**Automated experiments:** `experiments.toml` runs several rule variants side
by side on paper. `python -m optrade daily` trades them; `python -m optrade weekly`
scores them and finds patterns. An AI agent such as Hermes can run the weekly
review under the guardrails in [AGENTS.md](AGENTS.md). Setup:
**[docs/AUTOMATION.md](docs/AUTOMATION.md)**.

## Setup

Needs **Python 3.11 or newer** (tested on 3.13). On a Mac, the built-in
`python3` is 3.9 and too old: install 3.13 from python.org and use `python3.13`.

```bash
git clone -b claude/trusting-cray-hdk9op https://github.com/kainoa-builds/options-trade.git
cd options-trade
python3.13 -m venv .venv        # or any python >= 3.11
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

**Where it runs:** the automated system runs on an always-on cloud server
(Hermes Agent on a Hostinger VPS); see [docs/AUTOMATION.md](docs/AUTOMATION.md).
That server copy holds the real journal. A laptop copy is handy for the
Strategy Lab and backtests, but don't schedule trading in two places: each
copy keeps its own separate journal.

### Alpaca paper trading (optional, recommended)

Works without this: the built-in `sim` broker paper-trades against live Yahoo
quotes. To use a real paper brokerage account:

1. Sign up free at alpaca.markets and open the **Paper Trading** dashboard.
2. Set the paper account balance to what you'd *actually* trade with later.
3. Generate paper API keys, then `cp .env.example .env` and fill them in.
   `.env` is git-ignored: never commit keys.
4. `python -m optrade account --broker alpaca`

## Daily use

```bash
streamlit run app/dashboard.py          # the dashboard
```

or the command line:

```bash
python -m optrade snapshot              # daily: store ATM IV (builds true IV rank)
python -m optrade scan                  # ideas that pass every rule
python -m optrade scan --all            # ...plus rejected ones and why
python -m optrade analyze AAPL          # deep-dive one ticker
python -m optrade trade SPY "Bull Put Spread" --thesis "IVR 45, uptrend, 50% target"
python -m optrade review --close        # mark positions, close on exit rules
python -m optrade journal --stats
python -m optrade journal --lesson-id 3 --grade B --lesson "entered before plan said"
python -m optrade auto                  # one fully rules-based cycle (manage + open)
python -m optrade backtest SPY "Bull Put Spread" --delta 0.25 --take-profit 0.5
python -m optrade research              # regenerate the research report
```

## Tuning the system

All rules live in `optrade/config.py`. Override any of them without editing
code in `config.local.toml` (git-ignored), e.g.:

```toml
account_size = 10000
max_risk_per_trade = 0.02
short_delta = 0.25
take_profit_credit = 0.5
watchlist = ["SPY", "QQQ", "IWM", "AAPL", "MSFT"]
```

Change one rule at a time, re-run `research`/`backtest`, and keep a change only
if it helps both in-sample and out-of-sample.

## Data and honesty notes

- Yahoo option quotes are ~15 minutes delayed during market hours. Fine for
  45-DTE swing trades, not for scalping. Alpaca's data feed can replace it.
- Backtests price options with Black-Scholes from real underlying prices and
  real VIX/VXN/GVZ history (SPY/QQQ/GLD). Other tickers use a realized-vol
  proxy. Good for comparing rules, not exact P&L.
- "Edge EV" uses the stock's own 10-year return history (fat tails included),
  scaled to our vol forecast, after estimated slippage.
- Live (real money) trading is deliberately disabled in this build.

## Roadmap

- [ ] Alpaca real-time option quotes as the primary data source
- [ ] Calendar/diagonal spreads (needs two expirations)
- [ ] Earnings-specific module (IV crush study)
- [ ] Better regime model (VIX term structure, breadth) and test it in `research`
- [ ] Calibration chart: predicted POP vs realized win rate
- [ ] Portfolio Greeks and beta-weighted delta across positions
