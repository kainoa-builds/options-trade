"""Command line: python -m optrade <command>

Daily workflow (paper trading):
  python -m optrade snapshot          # record today's IV (builds IV-rank history)
  python -m optrade scan              # find trade ideas across the watchlist
  python -m optrade trade SPY "Bull Put Spread" --thesis "why I'm taking this"
  python -m optrade review --close    # mark positions, close ones that hit exit rules
  python -m optrade journal --stats   # how is the system doing?

Or let the system run its own rules:
  python -m optrade auto              # review/close exits, then open top passing ideas

Automated experiments (schedule these; see docs/AUTOMATION.md):
  python -m optrade daily             # every variant in experiments.toml trades its rules
  python -m optrade weekly            # scoreboard, verdicts, patterns -> reports/weekly/
"""
from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_colwidth", 70)


def _broker(name):
    from .broker.alpaca import get_broker
    return get_broker(name)


def cmd_scan(a):
    from . import scanner
    tickers = [t.upper() for t in a.tickers] if a.tickers else None
    ctx, ideas = scanner.scan(tickers, progress=lambda i, n, t: print(f"  [{i+1}/{n}] {t}", file=sys.stderr))
    print("\nMARKET CONTEXT")
    cdf = pd.DataFrame(ctx)
    cols = [c for c in ["ticker", "price", "trend", "rsi", "iv", "iv_rank", "iv_source", "forecast_vol",
                        "vol_premium", "earnings", "playbook", "error"] if c in cdf]
    print(cdf[cols].to_string(index=False))
    rows = [i.row() for i in ideas if a.all or i.passed]
    print("\nTRADE IDEAS" + (" (all, incl. rejected)" if a.all else " (passing all rules)"))
    if not rows:
        print("  None pass today. That is a valid answer: no edge = no trade."
              "\n  Run with --all to see what was rejected and why.")
        return
    df = pd.DataFrame(rows)
    show = ["ticker", "strategy", "pass", "score", "expiry", "legs", "premium", "max_profit", "max_loss",
            "pop", "edge_ev", "edge_win", "contracts", "issues"]
    print(df[show].to_string(index=False))


def cmd_analyze(a):
    from . import scanner, playbook
    strategies = [a.strategy] if a.strategy else None
    ctx, ideas = scanner.analyze_ticker(a.ticker.upper(), strategies)
    print(json.dumps({k: v for k, v in ctx.items()}, indent=2, default=str))
    for i in ideas:
        print(f"\n=== {i.strategy}  ({'PASS' if i.passed else 'FAIL'})  score {i.score:.2f}")
        print("why:", playbook.WHY.get(i.strategy, ""))
        print(json.dumps(i.summary, indent=2, default=str))
        print("sizing:", i.sizing)
        if i.reasons:
            print("issues:", "; ".join(i.reasons))


def cmd_trade(a):
    from . import scanner, manager
    ctx, ideas = scanner.analyze_ticker(a.ticker.upper(), [a.strategy])
    if not ideas or ideas[0].position is None:
        print("Could not build that strategy from the current chain.")
        return
    idea = ideas[0]
    print(json.dumps(idea.summary, indent=2, default=str))
    if idea.reasons:
        print("\nRULE VIOLATIONS:", "; ".join(idea.reasons))
        if not a.force:
            print("Not placing. Use --force to override (and note why in --thesis).")
            return
    if not a.thesis:
        print("\nAdd --thesis \"...\": writing down WHY before every trade is how you learn.")
        return
    b = _broker(a.broker)
    if not a.yes:
        ans = input(f"Place on {b.name}? [y/N] ")
        if ans.lower() != "y":
            return
    print(manager.place(idea, b, a.contracts, a.thesis))


def cmd_review(a):
    from . import manager
    b = _broker(a.broker)
    for m in manager.sync_orders(b):
        print(m)
    rows = manager.review(b, auto_close=a.close)
    if not rows:
        print("No open positions.")
        return
    print(pd.DataFrame(rows).to_string(index=False))


def cmd_close(a):
    from . import manager
    print(manager.close_trade(a.id, _broker(a.broker), a.reason))


def cmd_auto(a):
    """One cycle of the fully rules-based system."""
    from . import manager, scanner
    b = _broker(a.broker)
    print(f"Broker: {b.name}  account: {b.account()}")
    for m in manager.sync_orders(b):
        print(m)
    print("\n-- Managing open positions")
    rows = manager.review(b, auto_close=True)
    print(pd.DataFrame(rows).to_string(index=False) if rows else "none open")
    print("\n-- Scanning")
    _, ideas = scanner.scan()
    opened = 0
    for idea in ideas:
        if opened >= a.max_new:
            break
        if not idea.passed:
            continue
        thesis = (f"AUTO: {idea.context.get('trend')} trend, IV rank {idea.context.get('iv_rank')}, "
                  f"edge EV ${idea.summary['edge']['ev']}")
        r = manager.place(idea, b, None, thesis)
        print(idea.ticker, idea.strategy, r)
        opened += r.get("ok", False)
    if opened == 0:
        print("No new trades: nothing passed all rules.")


def cmd_journal(a):
    from . import journal
    if a.lesson_id:
        journal.update(a.lesson_id, lesson=a.lesson, grade=a.grade)
        print("saved")
        return
    df = journal.trades(a.status)
    if df.empty:
        print("Journal is empty.")
    else:
        cols = ["id", "opened_at", "ticker", "strategy", "contracts", "entry_price", "exit_price", "pnl",
                "pop", "status", "exit_reason", "broker", "grade", "lesson"]
        print(df[cols].to_string(index=False))
    if a.stats:
        print("\nOVERALL", json.dumps(journal.stats(), indent=2, default=float))
        for by in ("strategy", "regime"):
            b = journal.breakdown(by)
            if not b.empty:
                print(f"\nBY {by.upper()}\n", b.to_string())


def cmd_backtest(a):
    from .backtest import run, BTConfig
    cfg = BTConfig(strategy=a.strategy, start=a.start, end=a.end, short_delta=a.delta,
                   take_profit=a.take_profit, exit_dte=a.exit_dte, dte=a.dte,
                   use_regime_filter=a.regime, min_iv_rank=a.min_ivr)
    r = run(a.ticker.upper(), cfg)
    print(f"IV source: {r['iv_source']}")
    print(json.dumps(r["stats"], indent=2, default=float))
    if a.trades and not r["trades"].empty:
        print(r["trades"].tail(a.trades).to_string(index=False))


def cmd_research(a):
    from .research import run_matrix
    path = run_matrix([t.upper() for t in a.tickers] if a.tickers else None, a.start)
    print(f"wrote {path}")


def cmd_snapshot(a):
    from . import data
    from .config import SETTINGS
    for t in a.tickers or SETTINGS.watchlist:
        try:
            iv = data.record_iv(t.upper())
            print(f"{t}: ATM IV {iv:.3f}" if iv else f"{t}: n/a")
        except Exception as e:
            print(f"{t}: error {e}")


def cmd_daily(a):
    from .experiments import run_daily
    path = run_daily(force=a.force, open_new=not a.manage_only)
    if a.brief:
        from .experiments import brief_summary
        print(brief_summary(path))
        print(f"(full report: {path})")
        return
    print(open(path).read())
    print(f"report: {path}")


def cmd_weekly(a):
    from .experiments import weekly_report
    path = weekly_report(backtest=not a.no_backtest)
    print(open(path).read())
    print(f"report: {path}")


def cmd_profit(a):
    from .experiments import profit_scoreboard
    print("\n".join(profit_scoreboard()))


def cmd_experiments(a):
    from .experiments import load
    for name, v in load().items():
        print(f"{'ON ' if v['enabled'] else 'off'} {name:22} broker={v['broker']:6} {v['description']}")
        if v["settings"]:
            print(f"    settings: {v['settings']}")


def cmd_account(a):
    print(json.dumps(_broker(a.broker).account(), indent=2, default=str))


def main(argv=None):
    p = argparse.ArgumentParser(prog="optrade", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="scan the watchlist for trade ideas")
    s.add_argument("tickers", nargs="*")
    s.add_argument("--all", action="store_true", help="show rejected ideas and why")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("analyze", help="deep-dive one ticker")
    s.add_argument("ticker"); s.add_argument("--strategy")
    s.set_defaults(fn=cmd_analyze)

    s = sub.add_parser("trade", help="open a trade (paper)")
    s.add_argument("ticker"); s.add_argument("strategy")
    s.add_argument("--contracts", type=int); s.add_argument("--thesis", default="")
    s.add_argument("--broker", choices=["sim", "alpaca"]); s.add_argument("--yes", action="store_true")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_trade)

    s = sub.add_parser("review", help="mark open positions and check exit rules")
    s.add_argument("--close", action="store_true", help="close positions that hit an exit rule")
    s.add_argument("--broker", choices=["sim", "alpaca"])
    s.set_defaults(fn=cmd_review)

    s = sub.add_parser("close", help="close a trade by journal id")
    s.add_argument("id", type=int); s.add_argument("--reason", default="manual")
    s.add_argument("--broker", choices=["sim", "alpaca"])
    s.set_defaults(fn=cmd_close)

    s = sub.add_parser("auto", help="run one cycle of the rules-based system")
    s.add_argument("--broker", choices=["sim", "alpaca"]); s.add_argument("--max-new", type=int, default=2)
    s.set_defaults(fn=cmd_auto)

    s = sub.add_parser("journal", help="show trades, stats, or record a lesson")
    s.add_argument("--status"); s.add_argument("--stats", action="store_true")
    s.add_argument("--lesson-id", type=int); s.add_argument("--lesson"); s.add_argument("--grade")
    s.set_defaults(fn=cmd_journal)

    s = sub.add_parser("backtest", help="backtest a strategy's rules")
    s.add_argument("ticker"); s.add_argument("strategy")
    s.add_argument("--start", default="2012-01-01"); s.add_argument("--end")
    s.add_argument("--delta", type=float, default=0.25); s.add_argument("--take-profit", type=float, default=0.5)
    s.add_argument("--exit-dte", type=int, default=21); s.add_argument("--dte", type=int, default=45)
    s.add_argument("--regime", action="store_true", help="only enter when the playbook agrees")
    s.add_argument("--min-ivr", type=float); s.add_argument("--trades", type=int, default=0)
    s.set_defaults(fn=cmd_backtest)

    s = sub.add_parser("research", help="backtest every strategy x ticker, write a report")
    s.add_argument("tickers", nargs="*"); s.add_argument("--start", default="2012-01-01")
    s.set_defaults(fn=cmd_research)

    s = sub.add_parser("snapshot", help="record today's ATM IV (run daily)")
    s.add_argument("tickers", nargs="*")
    s.set_defaults(fn=cmd_snapshot)

    s = sub.add_parser("daily", help="automated cycle for every experiment variant (schedule this)")
    s.add_argument("--force", action="store_true", help="run even if the market is closed today")
    s.add_argument("--manage-only", action="store_true", help="manage exits, open nothing new")
    s.add_argument("--brief", action="store_true", help="print a short summary (for Telegram); full report still saved")
    s.set_defaults(fn=cmd_daily)

    s = sub.add_parser("weekly", help="compare experiment variants, find patterns (schedule weekly)")
    s.add_argument("--no-backtest", action="store_true")
    s.set_defaults(fn=cmd_weekly)

    s = sub.add_parser("profit", help="are we profitable? overall and per variant")
    s.set_defaults(fn=cmd_profit)

    s = sub.add_parser("experiments", help="list experiment variants")
    s.set_defaults(fn=cmd_experiments)

    s = sub.add_parser("account", help="show broker account")
    s.add_argument("--broker", choices=["sim", "alpaca"])
    s.set_defaults(fn=cmd_account)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
