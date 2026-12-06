# Automation: let the system paper-trade and learn on its own

```
 every trading day, ~3:15pm New York time       every Saturday morning
 ┌──────────────────────────────┐               ┌───────────────────────────────┐
 │ optrade daily  (no AI)       │               │ AI agent (Hermes) weekly review│
 │  • record IV snapshot        │  journal +    │  • optrade weekly → scoreboard │
 │  • each variant:             │  reports ───▶ │  • find patterns, verdicts     │
 │    manage exits, scan, open  │               │  • ≤2 guarded experiment edits │
 └──────────────────────────────┘ ◀──────────── │  • write lesson for you        │
            experiments.toml (the rules being tested)  └───────────────────────────────┘
```

**Design choice: the AI does not place trades.** The daily cycle is plain,
deterministic code: same inputs, same trades, fully logged. That's what makes
results trustworthy and comparable. The AI's job is the part that needs
judgment: reading results, spotting patterns, deciding what to test next, and
teaching you. Hard guardrails in code (`optrade/experiments.py`) stop any edit
from loosening risk limits or enabling real money.

## The variants (experiment arms)

`experiments.toml` defines several rule sets that trade side by side, each on
its own virtual $25k account. List them with:

```bash
python -m optrade experiments
```

Starting arms: the full playbook, 25-delta put spreads, the same with an IV
rank ≥ 30 filter, and bull call spreads. The weekly report gives each a
verdict once it has 20+ closed trades.

## Option A: Hermes Agent

Hermes Agent (Nous Research) has a built-in scheduler with two kinds of jobs:
script-only jobs that run a command with no AI, and AI jobs that can use skills.

1. Install and set up Hermes on your Mac, following its docs at
   hermes-agent.nousresearch.com. Pick the model/provider you want it to use.
2. Install the skill from this repo: copy `skills/optrade-weekly-review/` into
   Hermes's skills folder. Or tell Hermes: *"Install the skill at
   ~/options-trade/skills/optrade-weekly-review."*
3. In a Hermes chat, create the two jobs. Paste these messages:

   > Create a recurring cron job that runs every weekday at 3:15pm
   > America/New_York. It should be a script-only job with no AI. It runs:
   > `cd ~/options-trade && .venv/bin/python -m optrade daily`
   > Save the output, and send me a message only if the output contains "error".

   > Create a recurring cron job every Saturday at 9:00am America/New_York
   > that uses the optrade-weekly-review skill. Prompt: "Run the optrade weekly
   > review in ~/options-trade, following AGENTS.md and the skill steps
   > exactly. Then send me the short summary."

4. Ask Hermes to list its cron jobs and check both appear with the right times.

Command syntax can change between Hermes versions, which is why the steps
above ask Hermes in plain English. Check its cron docs if a job doesn't run.

## Option B: no AI, just the Mac's scheduler

The daily cycle works on its own with `cron`. Run `crontab -e` and add this
line. Change `15 12` to 3:15pm New York time in your local time zone; this
example is for US Pacific:

```
15 12 * * 1-5 cd ~/options-trade && .venv/bin/python -m optrade daily >> reports/cron.log 2>&1
```

Then run `python -m optrade weekly` yourself on weekends and read the report,
or paste it to an AI and ask it to review the report using `AGENTS.md`.

## Important: your Mac must be awake

Scheduled jobs only run while the Mac is on and awake. Keep it plugged in, and
in System Settings → Battery/Energy, prevent automatic sleep while on power.
Or run the jobs on an always-on machine (a small cloud server), set up the
same way.

## Weekly human routine (10 minutes)

1. Read `reports/agent/<date>-review.md`. Pay most attention to the lesson.
2. Skim `reports/weekly/<date>.md`. Do you agree with the agent's call?
3. Open the dashboard Journal tab and grade a few auto trades.
4. Once a variant earns a promotion proposal (50+ trades, profit factor > 1.2,
   calibrated), learn its rules from the proposal plus `docs/PLAYBOOK.md`,
   trade it manually on paper for a few weeks, then go through the playbook's
   paper → real-money checklist.
