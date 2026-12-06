# Automation: let the system paper-trade and learn on its own

```
 every trading day, ~3:15pm New York time       every Saturday morning
 ┌──────────────────────────────┐               ┌────────────────────────────────┐
 │ optrade daily  (no AI)       │               │ AI agent (Hermes) weekly review│
 │  • record IV snapshot        │  journal +    │  • optrade weekly → scoreboard │
 │  • each variant:             │  reports ───▶ │  • find patterns, verdicts     │
 │    manage exits, scan, open  │               │  • ≤2 guarded experiment edits │
 └──────────────────────────────┘ ◀──────────── │  • write a lesson for you      │
        experiments.toml (the rules being tested)  └────────────────────────────────┘
```

**Design choice: the AI does not place trades.** The daily cycle is plain,
deterministic code: same inputs, same trades, fully logged. That's what makes
results trustworthy and comparable. The AI's job is the part that needs
judgment: reading results, spotting patterns, deciding what to test next, and
teaching you. Hard guardrails in code (`optrade/experiments.py`) stop any edit
from loosening risk limits or enabling real money. The agent's full rules are
in [AGENTS.md](../AGENTS.md).

## The variants (experiment arms)

`experiments.toml` defines several rule sets that trade side by side, each on
its own virtual $25k account. List them with:

```bash
.venv/bin/python -m optrade experiments
```

Starting arms: the full playbook, 25-delta put spreads, the same with an IV
rank ≥ 30 filter, and bull call spreads. The weekly report gives each a
verdict once it has 20+ closed trades. Expect 3-6 weeks before the first
verdicts.

## Our setup: Hermes Agent on a cloud server (Hostinger VPS)

The system runs on an always-on Linux server, with Hermes Agent (Nous
Research) handling the schedule. **The server copy of the repo is the single
source of truth**: the trade journal (`data/optrade.db`) and all reports live
there.

### 1. Install the repo on the server

Ask Hermes:

> Set up the options paper-trading system on this server. Clone
> `https://github.com/kainoa-builds/options-trade.git` with
> `-b claude/trusting-cray-hdk9op` into `~/options-trade`, or `git pull` if it
> exists. Check `python3 --version`. If it's older than 3.11, install Python
> 3.12 (deadsnakes PPA or `uv`). Create `~/options-trade/.venv` with it, then
> run `pip install -r requirements.txt` and `.venv/bin/pytest -q`. Then run
> `.venv/bin/python -m optrade daily --force` and show me the full output,
> especially any errors mentioning "Too Many Requests", "rate limit", or empty
> data. Read `AGENTS.md` and follow it at all times.

**If Yahoo blocks the server:** Yahoo Finance sometimes rate-limits
data-center IPs. If the test run shows those errors, the fix is adding Alpaca
(free paper account) as the data source. That's a code change: ask the
developer, and don't let the agent improvise one.

### 2. Optional: Alpaca paper account

The built-in `sim` broker works with no keys. To also use Alpaca: put the
paper keys in `~/options-trade/.env` on the server yourself (see
`.env.example`), rather than pasting them into a chat. With keys present,
`daily` also skips market holidays.

### 3. Create the two scheduled jobs

Install the skill, then create both jobs. Ask Hermes:

> Install the skill at `~/options-trade/skills/optrade-weekly-review`.

> Create a recurring cron job that runs every weekday at 3:15pm
> America/New_York (2:15pm Central). It should be a script-only job with no AI.
> It runs:
> `cd ~/options-trade && .venv/bin/python -m optrade daily --brief 2>&1 | tee -a reports/cron.log`
> Send its output to me on Telegram after every run.

`--brief` prints a short, phone-sized summary: trades opened and closed today,
a profit check (overall and per variant: profitable or losing, $ and %,
win/loss count), and any errors. `python -m optrade profit` prints the same
profit check on demand. The full report is
still saved to `reports/daily/<date>.md`.

> Create a recurring cron job every Saturday at 9:00am America/New_York that
> uses the optrade-weekly-review skill. Prompt: "Run the optrade weekly
> review in ~/options-trade, following AGENTS.md and the skill steps exactly.
> Then send me the short summary on Telegram."

Then ask Hermes to list its cron jobs and confirm both times are right. Hermes
command syntax can change between versions, so these steps ask in plain
English. Check Hermes's cron docs if a job doesn't fire.

**Fallback without Hermes's scheduler:** use the server's own crontab
(`crontab -e`). Most VPSes run on UTC: 3:15pm New York is 20:15 UTC in winter
and 19:15 UTC in summer. Hermes's America/New_York setting handles the change
automatically.

```
15 20 * * 1-5 cd ~/options-trade && .venv/bin/python -m optrade daily >> reports/cron.log 2>&1
```

### 4. Viewing the dashboard from your Mac

Don't open the dashboard port to the internet, because it has no login. Use an
SSH tunnel instead:

1. On the server (ask Hermes, or SSH in), start it in the background:
   `cd ~/options-trade && nohup .venv/bin/streamlit run app/dashboard.py --server.address 127.0.0.1 --server.headless true > reports/dashboard.log 2>&1 &`
2. On your Mac: `ssh -L 8501:localhost:8501 <user>@<server-ip>`. Your
   Hostinger panel has the user and IP.
3. Open http://localhost:8501 on the Mac. You're now seeing the server's live
   journal and positions. The **Experiments** tab is the main view: total
   paper P&L, P&L per variant, cumulative P&L over time, pattern tables, open
   positions, and every daily/weekly report and Hermes review.

### 5. Code updates

The developer pushes improvements to the `claude/trusting-cray-hdk9op` branch.
The weekly review pulls them automatically (see AGENTS.md: it commits the
agent's own edits first, never pushes, and stops on conflicts or failing
tests). To update right away, ask Hermes: *"Update ~/options-trade following
AGENTS.md."*

## Alternative: run everything on a Mac

Possible, but the Mac must be awake at 3:15pm New York time every weekday.
Use the same steps, with the Mac's `crontab -e`, using your local time.

## Weekly human routine (10 minutes)

1. Read Hermes's summary and `reports/agent/<date>-review.md`. Focus on the
   lesson.
2. Skim `reports/weekly/<date>.md`. Do you agree with the agent's call?
3. Open the dashboard (SSH tunnel) → Journal tab, and grade a few auto
   trades.
4. When a variant earns a promotion proposal (50+ trades, profit factor > 1.2,
   calibrated), learn its rules from the proposal plus `docs/PLAYBOOK.md`,
   trade it manually on paper for a few weeks, then work through the
   playbook's paper → real-money checklist.
