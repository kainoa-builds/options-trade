"""Experiments: run several rule variants side by side on paper, then compare.

  experiments.toml      the variants (arms) and their setting overrides
  run_daily()           one trading cycle for every enabled variant
  weekly_report()       stats per variant + pattern breakdowns + verdicts

Each variant trades its own virtual account (its `account_size`), so arms
don't compete for risk budget and results are directly comparable.
"""
from __future__ import annotations

import json
import math
import tomllib
from dataclasses import replace
from datetime import date, datetime

import numpy as np
import pandas as pd

from . import data, journal, manager, scanner
from .broker.alpaca import get_broker
from .config import ROOT, SETTINGS, use_settings

EXPERIMENTS_FILE = ROOT / "experiments.toml"
REPORTS = ROOT / "reports"

# Hard guardrails: enforced here so no edit to experiments.toml (by a person or
# an AI agent) can loosen them.
MAX_RISK_PER_TRADE = 0.02
MAX_TOTAL_RISK = 0.30
MAX_ENABLED = 6
ALLOWED_BROKERS = {"sim", "alpaca"}   # both are paper-only in this build
MIN_TRADES_FOR_VERDICT = 20


class GuardrailError(ValueError):
    pass


def load(path=EXPERIMENTS_FILE) -> dict[str, dict]:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    variants = cfg.get("variants", {})
    enabled = [n for n, v in variants.items() if v.get("enabled", True)]
    if len(enabled) > MAX_ENABLED:
        raise GuardrailError(f"{len(enabled)} enabled variants; max is {MAX_ENABLED}")
    for name, v in variants.items():
        s = v.setdefault("settings", {})
        if s.get("max_risk_per_trade", 0) > MAX_RISK_PER_TRADE:
            raise GuardrailError(f"{name}: max_risk_per_trade > {MAX_RISK_PER_TRADE}")
        if s.get("max_total_risk", 0) > MAX_TOTAL_RISK:
            raise GuardrailError(f"{name}: max_total_risk > {MAX_TOTAL_RISK}")
        if v.get("broker", "sim") not in ALLOWED_BROKERS:
            raise GuardrailError(f"{name}: broker must be one of {ALLOWED_BROKERS}")
        if "variant" in s:
            raise GuardrailError(f"{name}: don't set 'variant' in settings")
        v.setdefault("enabled", True)
        v.setdefault("broker", "sim")
        v.setdefault("max_new_per_day", 2)
        v.setdefault("description", "")
    return variants


def _easter(y: int) -> date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(y, month, day)


def nyse_holidays(y: int) -> set[date]:
    """Full-day NYSE closures for year y (standard rules)."""
    from datetime import timedelta

    def nth_weekday(month, weekday, n):  # n-th weekday (0=Mon) of month
        d = date(y, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)

    def last_weekday(month, weekday):
        d = date(y, month + 1, 1) - timedelta(days=1) if month < 12 else date(y, 12, 31)
        return d - timedelta(days=(d.weekday() - weekday) % 7)

    def observed(d):  # Sat -> Fri, Sun -> Mon
        return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d

    hol = {
        nth_weekday(1, 0, 3),               # MLK Day
        nth_weekday(2, 0, 3),               # Presidents Day
        _easter(y) - timedelta(days=2),     # Good Friday
        last_weekday(5, 0),                 # Memorial Day
        observed(date(y, 6, 19)),           # Juneteenth
        observed(date(y, 7, 4)),            # Independence Day
        nth_weekday(9, 0, 1),               # Labor Day
        nth_weekday(11, 3, 4),              # Thanksgiving
        observed(date(y, 12, 25)),          # Christmas
    }
    ny = date(y, 1, 1)
    if ny.weekday() != 5:                   # NYSE doesn't close Fri Dec 31 for a Saturday New Year
        hol.add(observed(ny))
    return hol


def ny_today() -> date:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York")).date()


def is_trading_day(d: date | None = None) -> bool:
    d = d or ny_today()
    if d.weekday() >= 5 or d in nyse_holidays(d.year):
        return False
    try:  # Alpaca's calendar, when keys exist, also catches unscheduled closures
        from .config import alpaca_keys
        if all(alpaca_keys()):
            from alpaca.trading.client import TradingClient
            from alpaca.trading.requests import GetCalendarRequest
            k, s = alpaca_keys()
            cal = TradingClient(k, s, paper=True).get_calendar(GetCalendarRequest(start=d, end=d))
            return len(cal) > 0
    except Exception:
        pass
    return True


def run_daily(force: bool = False, open_new: bool = True) -> str:
    """Snapshot IV, then for each enabled variant: sync orders, manage exits,
    scan and open new trades. Returns the path of the daily report."""
    variants = load()
    today = date.today().isoformat()
    lines = [f"# Daily run {datetime.now().isoformat(timespec='minutes')}", ""]
    if not force and not is_trading_day():
        lines.append("Market closed today: no trading. (Use --force to run anyway.)")
        return _write(f"daily/{today}.md", lines)

    tickers = sorted({t for v in variants.values() if v["enabled"]
                      for t in v["settings"].get("watchlist", SETTINGS.watchlist)})
    snap = []
    for t in tickers:
        try:
            iv = data.record_iv(t)
            snap.append(f"{t} {iv:.3f}" if iv else f"{t} n/a")
        except Exception as e:
            snap.append(f"{t} error ({e.__class__.__name__})")
    lines += ["## IV snapshot", ", ".join(snap), ""]

    for name, v in variants.items():
        if not v["enabled"]:
            continue
        lines += [f"## Variant `{name}`", f"_{v['description']}_", ""]
        with use_settings({**v["settings"], "variant": name}):
            try:
                broker = get_broker(v["broker"])
            except Exception as e:
                lines += [f"broker error: {e}", ""]
                continue
            for m in manager.sync_orders(broker):
                lines.append(f"- order: {m}")
            rows = manager.review(broker, auto_close=True, variant=name)
            if rows:
                lines.append("**Open positions / exits**")
                lines.append(pd.DataFrame(rows).to_markdown(index=False))
            else:
                lines.append("No open positions.")
            if not open_new:
                lines.append("")
                continue
            _, ideas = scanner.scan(v["settings"].get("watchlist"))
            opened = 0
            for idea in ideas:
                if opened >= v["max_new_per_day"] or not idea.passed:
                    continue
                thesis = (f"AUTO[{name}]: {idea.context.get('trend')} trend, IV rank "
                          f"{idea.context.get('iv_rank')}, vol premium {idea.context.get('vol_premium')}, "
                          f"edge EV ${idea.summary['edge']['ev']}")
                r = manager.place(idea, broker, None, thesis)
                if r.get("ok"):
                    opened += 1
                    lines.append(f"- OPENED #{r['trade_id']} {idea.ticker} {idea.strategy} "
                                 f"{' / '.join(idea.summary['legs'])} @ {r['fill'] if r['fill'] is not None else r['limit']}")
                else:
                    lines.append(f"- could not open {idea.ticker} {idea.strategy}: {r.get('message')}")
            n_pass = sum(i.passed for i in ideas)
            lines.append(f"\nScanned {len({i.ticker for i in ideas})} tickers, {n_pass} ideas passed, opened {opened}.")
            if n_pass == 0 and ideas:
                top = pd.Series([r for i in ideas for r in i.reasons]).str.replace(r"\$[-\d,]+", "$x", regex=True)
                lines.append("Most common rejection reasons: " + "; ".join(
                    f"{k} ({c})" for k, c in top.value_counts().head(3).items()))
        lines.append("")
    return _write(f"daily/{today}.md", lines)


def brief_summary(report_path: str) -> str:
    """A short, phone-sized summary of today's run (for Telegram etc.)."""
    today = date.today().isoformat()
    text = open(report_path).read()
    if "Market closed today" in text:
        return f"optrade {today}: market closed, no trading."
    t = journal.trades()
    lines = [f"optrade daily {today}"]
    if not t.empty:
        opened = t[t.opened_at.str.startswith(today)]
        closed = t[t.closed_at.fillna("").str.startswith(today) & (t.status == "closed")]
        for r in opened.itertuples():
            lines.append(f"+ OPEN {r.ticker} {r.strategy} x{r.contracts} [{r.variant}]")
        for r in closed.itertuples():
            lines.append(f"- CLOSE {r.ticker} {r.strategy} {r.pnl:+.0f}$ ({r.exit_reason}) [{r.variant}]")
        if opened.empty and closed.empty:
            lines.append("No trades opened or closed today.")
        lines += [""] + profit_scoreboard(t)
    else:
        lines.append("No trades yet.")
    errors = [l for l in text.splitlines() if "error" in l.lower() or "too many requests" in l.lower()]
    if errors:
        lines.append(f"ERRORS ({len(errors)}): " + errors[0][:160])
    return "\n".join(lines)


def _unrealized(df: pd.DataFrame) -> float:
    op = df[(df.status == "open") & df.last_mark.notna()]
    return float(((op.entry_price - op.last_mark) * 100 * op.contracts).sum()) if not op.empty else 0.0


def profit_scoreboard(t: pd.DataFrame | None = None) -> list[str]:
    """Are we profitable? Overall and per variant, since the start.

    Realized = closed trades. Open = mark-to-market of open trades at mid
    price (what they'd be worth if closed now, before closing costs).
    """
    t = journal.trades() if t is None else t
    variants = load()
    t = t.assign(variant=t.variant.fillna("manual"))
    lines = ["PROFIT CHECK (paper, since start)"]
    tot_capital = tot_real = tot_unreal = 0.0
    rows, most_closed = [], 0
    for name, v in variants.items():
        d = t[t.variant == name]
        if d.empty and not v["enabled"]:
            continue
        capital = float(v["settings"].get("account_size", SETTINGS.account_size))
        closed = d[d.status == "closed"]
        real, unreal = float(closed.pnl.sum()), _unrealized(d)
        wins = int((closed.pnl > 0).sum())
        tot_capital += capital; tot_real += real; tot_unreal += unreal
        most_closed = max(most_closed, len(closed))
        total = real + unreal
        rows.append(f"- {name}: {total:+,.0f}$ ({total / capital:+.2%}) | "
                    f"{len(closed)} closed ({wins}W/{len(closed) - wins}L), "
                    f"{int((d.status == 'open').sum())} open")
    total = tot_real + tot_unreal
    status = "PROFITABLE" if total > 0 else "LOSING" if total < 0 else "FLAT"
    pct = total / tot_capital if tot_capital else 0.0
    lines.append(f"TOTAL: {status} {total:+,.0f}$ ({pct:+.2%}) = realized {tot_real:+,.0f}$ + open {tot_unreal:+,.0f}$")
    lines += rows
    if most_closed < MIN_TRADES_FOR_VERDICT:
        lines.append(f"Too early to judge: verdicts need {MIN_TRADES_FOR_VERDICT}+ closed trades per strategy "
                     f"(most so far: {most_closed}).")
    return lines


# ------------------------------------------------------------------ weekly
def _verdict(pnl: pd.Series) -> tuple[str, float | None]:
    n = len(pnl)
    if n < MIN_TRADES_FOR_VERDICT:
        return f"insufficient data ({n}/{MIN_TRADES_FOR_VERDICT} closed trades)", None
    se = pnl.std(ddof=1) / math.sqrt(n) if n > 1 else float("inf")
    t = pnl.mean() / se if se > 0 else 0.0
    if t >= 2:
        return "working (expectancy > 0, t >= 2)", t
    if t >= 1:
        return "promising (expectancy > 0, not yet significant)", t
    if t <= -1:
        return "underperforming (expectancy < 0)", t
    return "inconclusive (expectancy near 0)", t


def _bucket(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["iv_bucket"] = pd.cut(df.iv_rank, [-1, 25, 50, 101], labels=["IVR<25", "IVR 25-50", "IVR>50"])
    df["trend"] = df.regime.str.split("/").str[0]
    df["vol_premium_sign"] = np.where(df.vol_premium > 0, "IV > forecast", "IV <= forecast")
    df["model_said"] = np.where(df.edge_ev > 0, "edge > 0", "edge <= 0")
    return df


def _group(df: pd.DataFrame, by: str) -> pd.DataFrame:
    if df.empty or by not in df or df[by].isna().all():
        return pd.DataFrame()
    g = df.groupby(by, observed=True)
    return pd.DataFrame({"trades": g.size(), "win_rate": g.apply(lambda x: (x.pnl > 0).mean()).round(2),
                         "expectancy": g.pnl.mean().round(2), "total_pnl": g.pnl.sum().round(2),
                         "predicted_pop": g["pop"].mean().round(2)}).reset_index()


def weekly_report(backtest: bool = True) -> str:
    variants = load()
    all_trades = journal.trades()
    today = date.today().isoformat()
    lines = [f"# Weekly experiment report {today}", "",
             "Verdicts need at least 20 closed trades per variant. Until then, treat",
             "every number as noise. t = expectancy / standard error (t >= 2 is the",
             "usual bar for 'probably real').", ""]
    summary = {"date": today, "variants": {}}

    rows = []
    for name, v in variants.items():
        df = all_trades[all_trades.get("variant", pd.Series(dtype=str)).fillna("manual") == name] \
            if not all_trades.empty else all_trades
        closed = df[df.status == "closed"] if not df.empty else df
        open_ = df[df.status == "open"] if not df.empty else df
        st = journal.stats(closed) if not closed.empty else {"trades": 0}
        verdict, t = _verdict(closed.pnl) if not closed.empty else _verdict(pd.Series(dtype=float))
        unreal = float(((open_.entry_price - open_.last_mark) * 100 * open_.contracts).sum()) \
            if not open_.empty and open_.last_mark.notna().any() else 0.0
        calib = None
        if st.get("trades") and st.get("predicted_pop") is not None:
            calib = round(st["win_rate"] - st["predicted_pop"], 3)
        row = {"variant": name, "enabled": v["enabled"], "closed": st.get("trades", 0),
               "open": len(open_), "win_rate": st.get("win_rate"), "expectancy": st.get("expectancy"),
               "profit_factor": st.get("profit_factor"), "total_pnl": st.get("total_pnl"),
               "unrealized": round(unreal, 2), "max_dd": st.get("max_drawdown"),
               "win_minus_pop": calib, "t": round(t, 2) if t is not None else None, "verdict": verdict}
        rows.append(row)
        summary["variants"][name] = {**row, "description": v["description"], "settings": v["settings"]}

    lines += ["## Scoreboard", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    lines += ["`win_minus_pop`: realized win rate minus the model's predicted probability of",
              "profit. Near 0 = the model is calibrated; big negative = the model is too optimistic.", ""]

    closed_all = all_trades[all_trades.status == "closed"] if not all_trades.empty else all_trades
    if not closed_all.empty:
        b = _bucket(closed_all.assign(variant=closed_all.variant.fillna("manual")))
        lines += ["## Patterns across all closed trades", ""]
        for by, title in [("strategy", "By strategy"), ("iv_bucket", "By IV rank at entry"),
                          ("trend", "By trend at entry"), ("vol_premium_sign", "By vol premium at entry"),
                          ("model_said", "Did the model's edge estimate help?"), ("ticker", "By ticker"),
                          ("exit_reason", "By exit reason")]:
            g = _group(b, by)
            if not g.empty:
                lines += [f"### {title}", "", g.to_markdown(index=False), ""]
        summary["patterns"] = {by: _group(b, by).to_dict("records")
                               for by in ("strategy", "iv_bucket", "trend", "vol_premium_sign", "model_said")}
    else:
        lines += ["No closed trades yet: pattern tables appear once trades close.", ""]

    if backtest:
        lines += ["## Backtest evidence per variant (SPY, 2012-today)", "",
                  "What each variant's core rules did historically. Paper results far",
                  "below this suggest the backtest model is too optimistic, or the edge is fading.", ""]
        bt_rows = []
        for name, v in variants.items():
            if not v["enabled"]:
                continue
            for r in _backtest_variant(v):
                bt_rows.append({"variant": name, **r})
        if bt_rows:
            lines += [pd.DataFrame(bt_rows).to_markdown(index=False), ""]
        summary["backtests"] = bt_rows

    _write("weekly/latest.json", [json.dumps(summary, indent=2, default=str)])
    return _write(f"weekly/{today}.md", lines)


def _backtest_variant(v: dict) -> list[dict]:
    from .backtest import BTConfig, run
    s = v["settings"]
    strats = s.get("strategies") or ["Bull Put Spread", "Iron Condor", "Bull Call Spread"]
    out = []
    for strat in strats:
        if strat not in ("Bull Put Spread", "Bear Call Spread", "Iron Condor", "Bull Call Spread",
                         "Bear Put Spread", "Cash-Secured Put"):
            continue
        credit = strat in ("Bull Put Spread", "Bear Call Spread", "Iron Condor", "Cash-Secured Put")
        cfg = BTConfig(
            strategy=strat, start="2012-01-01",
            dte=s.get("target_dte", SETTINGS.target_dte),
            short_delta=s.get("condor_delta", SETTINGS.condor_delta) if strat == "Iron Condor"
            else s.get("short_delta", SETTINGS.short_delta),
            long_delta=s.get("debit_long_delta", SETTINGS.debit_long_delta),
            take_profit=s.get("take_profit_credit", SETTINGS.take_profit_credit) if credit
            else s.get("take_profit_debit", SETTINGS.take_profit_debit),
            stop_loss=s.get("stop_loss_credit", SETTINGS.stop_loss_credit) if credit
            else s.get("stop_loss_debit", SETTINGS.stop_loss_debit),
            exit_dte=s.get("exit_dte", SETTINGS.exit_dte),
            min_iv_rank=s.get("min_iv_rank"), max_iv_rank=s.get("max_iv_rank"),
            use_regime_filter=not s.get("strategies"),
            equity=s.get("account_size", SETTINGS.account_size),
            risk_per_trade=s.get("max_risk_per_trade", SETTINGS.max_risk_per_trade))
        try:
            st = run("SPY", cfg)["stats"]
        except Exception as e:
            out.append({"strategy": strat, "error": str(e)})
            continue
        out.append({"strategy": strat, **{k: st.get(k) for k in
                    ("trades", "win_rate", "expectancy", "profit_factor", "max_drawdown", "sharpe")}})
    return out


def _write(rel: str, lines: list[str]) -> str:
    p = REPORTS / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(str(x) for x in lines) + "\n")
    return str(p)
