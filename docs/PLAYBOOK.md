# The Options Playbook

This is the rulebook the system trades by, and the reasoning behind every
rule. Read it once fully, then re-read the strategy section before each trade
until you know it cold.

---

## 1. Where an edge in options actually comes from

Most retail options traders lose money. Studies of retail flow show the
losses come mainly from three things: buying short-dated, out-of-the-money
calls (lottery tickets), paying wide bid/ask spreads, and overpaying for
options before earnings (Bryzgalova, Pavlova & Sikorskaya, *Journal of
Finance* 2023; de Silva, Smith & So, "Losing is Optional", 2023). So step one
is to **stop doing what loses**.

There are only a few durable sources of edge available to a small trader:

| Source | What it is | How we use it |
|---|---|---|
| **Volatility risk premium (VRP)** | Implied volatility is, on average, higher than the volatility that actually happens. Option buyers pay for insurance; sellers collect it. Documented across decades (Carr & Wu 2009, *Variance Risk Premiums*; Bakshi & Kapadia 2003). | Sell premium (credit spreads, cash-secured puts) when IV is high relative to our volatility forecast. |
| **Equity drift** | Stocks rise over time on average. Bearish bets fight this headwind. | Lean bullish. Our backtests: every bearish strategy lost money on SPY/QQQ 2012-2026. |
| **Process** | Mechanical entries, sizing and exits avoid the behavioral mistakes (holding losers, cutting winners, oversizing) that sink most traders. | Every rule below is mechanical and logged. |
| **Costs** | Edge is small; slippage eats it. | Trade only liquid chains, use limit orders near mid, avoid wide markets. |

What is **not** a durable edge: predicting direction day to day, chart
patterns, tips, or "this stock always bounces". The system uses trend only as a
filter, and we're testing whether even that helps (see §6).

The VRP has a catch: premium sellers collect small, steady gains and then give
some back in sharp crashes (2008, Feb 2018, Mar 2020). The Cboe S&P 500
PutWrite index has historically earned stock-like returns with lower
volatility, but with deep drawdowns in crashes. That is why we **only sell
defined-risk spreads or fully cash-secured puts, and size small**.

---

## 2. Choosing a strategy: the regime matrix

Two questions pick the strategy:

1. **Trend:** bullish, neutral or bearish? (price vs 20/50/200-day moving
   averages, 20-day slope)
2. **Volatility:** is IV rank high (options expensive → sell them) or low
   (options cheap → buy them)?

|             | IV rank < 25 (cheap) | 25-50 | IV rank > 50 (expensive) |
|-------------|----------------------|-------|--------------------------|
| **Bullish** | Bull call spread | Bull put spread, bull call spread | Bull put spread, cash-secured put |
| **Neutral** | No trade | Iron condor | Iron condor |
| **Bearish** | Bear put spread | Bear call spread, bear put spread | Bear call spread |

**IV rank** = where today's implied vol sits in its 1-year range (0 = lowest
of the year, 100 = highest). For SPY/QQQ/GLD the system uses the real
VIX/VXN/GVZ indexes. For single stocks it uses a proxy until `snapshot` has
stored 60+ days of real IV history, so **run `python -m optrade snapshot`
every trading day**.

**Vol premium** (scanner column) = current IV − our volatility forecast.
Positive means options are priced above what we expect the stock to move:
good for sellers.

---

## 3. Strategy cards

Default entry for all: **30-60 DTE (target 45)**, monthly expirations
preferred, liquid chains only (open interest ≥ 100, bid/ask ≤ 15% of mid), no
earnings before expiry.

### Bull put spread (credit, bullish)
- **Setup:** sell a ~25-delta put, buy a put one width lower.
- **Wins if:** stock stays above the short strike. ~70-80% win rate.
- **Credit:** ≥ 20% of the width, or it isn't worth the risk.
- **Manage:** take profit at **50%** of the max; stop at a loss of **2× the
  credit**; close at **21 DTE**.
- **Backtest note:** 25 delta + 50% take-profit held up in both 2010-18 and
  2019-26 (walk-forward). 16-delta spreads rarely paid enough to cover costs.

### Bear call spread (credit, bearish)
- Mirror image above the market. **Backtests: negative expectancy** on SPY/QQQ
  (stocks drift up). Use sparingly, only in clear downtrends with high IV.

### Iron condor (credit, neutral)
- Sell a ~16-delta put spread and a ~16-delta call spread.
- **Wins if:** stock stays in the range. Needs high IV and no trend.
- **Backtest note:** weak to negative on SPY/QQQ in "always on" mode. The call
  side gets run over in rallies. Treat as experimental until paper results
  say otherwise.

### Cash-secured put (credit, bullish, needs capital)
- Sell a ~25-30-delta put with cash set aside to buy 100 shares.
- Only on stocks/ETFs you would be happy to own at the strike.
- **Backtest note:** among the most consistent results (SPY, QQQ, GLD),
  especially when **IV rank ≥ 30**. But one SPY contract needs about $55k+ of
  cash, so for smaller accounts this means lower-priced names or a bull put
  spread as the substitute.
- If assigned: you own the shares; sell covered calls against them (the
  "wheel").

### Bull call spread (debit, bullish)
- Buy a ~60-delta call, sell a call higher up. Pay ≤ 55% of the width.
- Best when IV is low (options cheap). Lower win rate (~55-60%), bigger
  winners.
- **Manage:** take profit at 75% of max; stop at 50% of the debit; close at
  21 DTE.
- **Backtest note:** consistently positive on SPY and QQQ: it harvests the
  equity drift with defined risk.

### Bear put spread (debit, bearish)
- **Backtests: strongly negative** on index ETFs. Use as a hedge, not a
  profit strategy.

### Long calls/puts, covered calls
- Available in the Strategy Lab to learn the payoff shapes. Long options fight
  time decay and usually overpay for volatility. Covered calls cap upside and
  keep the full downside of the stock (Israelov & Nielsen, "Covered Calls
  Uncovered", 2015).

---

## 4. Risk rules (non-negotiable)

1. **Max loss per trade: 2% of the account.** Spread width is chosen so one
   contract fits.
2. **Max total risk: 30% of the account** across all open trades.
3. **One position per ticker.** SPY/QQQ/IWM are highly correlated; treat them
   as nearly the same bet.
4. **Defined risk only.** No naked calls, no naked puts beyond what cash can
   cover.
5. **No earnings inside the trade** unless it's a deliberate earnings
   experiment, logged as such.
6. **Exit rules are mechanical.** The manager flags them; you don't negotiate.
7. **Write a thesis before every trade**, and a lesson after.

---

## 5. Weekly routine to get sharper

| When | What |
|---|---|
| Daily (after the close, ~5 min) | `snapshot` → `review --close` |
| 2-3× per week | `scan`; read *why* each idea passed or failed; place 0-2 trades with a thesis |
| Weekly (30 min) | `journal --stats`. For each closed trade, grade the **process** (A-F: did I follow the rules?) and write one lesson. |
| Monthly | Compare paper results to backtest expectations. Change **one** rule, re-run `research`, keep it only if it helps in both in-sample and out-of-sample. |

**Paper → real money checklist.** Go live only when all are true:
- [ ] ≥ 50 closed paper trades over ≥ 3 months
- [ ] Positive expectancy after costs, profit factor > 1.2
- [ ] Paper win rate within ~10 points of the predicted POP (the model is
      calibrated)
- [ ] Max drawdown < 10% of the paper account
- [ ] Process grade A/B on ≥ 90% of trades
- [ ] Start live at ¼ size for the first month

---

## 6. What the backtests say (and open questions)

See `docs/RESEARCH_RESULTS.md` (regenerate with `python -m optrade research`).
Key findings as of the first run:

1. **Bullish beats bearish.** Bull call spreads and cash-secured puts were
   positive on SPY, QQQ and GLD; bearish spreads lost consistently.
2. **IV rank matters for premium selling.** Cash-secured puts with IV rank ≥
   30 had higher win rates and profit factors than "always on".
3. **The trend filter as currently built does not add much.** It cut the
   number of trades without improving results. **Open question:** can a better
   regime model (e.g. 200-day MA only, or a VIX term-structure signal) help?
4. **Management works.** 50% take-profit beat holding to expiry for 25-delta
   put spreads, both in- and out-of-sample.
5. **Costs decide everything for narrow spreads.** Far-OTM (16-delta) spreads
   on a small account barely cover costs.

**Limits of the backtest:** option prices are reconstructed with
Black-Scholes from real underlying prices and real historical volatility
indexes (VIX etc.), plus a simple skew model. It's ideal for comparing rules,
not for exact P&L. Paper trading against real quotes is the real test, which
is why the journal compares realized win rate to predicted POP.

---

## Glossary

- **Delta:** ≈ change in option price per $1 stock move; also a rough
  probability the option finishes in the money.
- **Theta:** daily time decay (positive = you earn it).
- **Vega:** P&L per 1-point IV change (negative = you profit if IV falls).
- **IV:** implied volatility, the market's priced-in expected move.
- **HV:** historical (realized) volatility.
- **POP:** probability of profit at expiry.
- **DTE:** days to expiration.
- **Credit/debit:** cash received / paid to open.
- **Expectancy:** average P&L per trade. The single most important number.
- **Profit factor:** gross wins ÷ gross losses. > 1 = profitable.
