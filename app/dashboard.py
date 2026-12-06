"""Dashboard: streamlit run app/dashboard.py"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from optrade import data, experiments, journal, manager, playbook, scanner  # noqa: E402
from optrade.backtest import BTConfig, run as bt_run  # noqa: E402
from optrade.broker.alpaca import get_broker  # noqa: E402
from optrade.config import SETTINGS, alpaca_keys, ROOT, use_settings  # noqa: E402
from optrade.strategies import BUILDERS  # noqa: E402

st.set_page_config(page_title="optrade", layout="wide")

# ---------------------------------------------------------------- sidebar
st.sidebar.title("optrade")
has_keys = all(alpaca_keys())
broker_name = st.sidebar.radio("Broker", ["sim", "alpaca"] if has_keys else ["sim"],
                               help="Add Alpaca paper keys to .env to enable Alpaca")
broker = get_broker(broker_name)
try:
    acct = broker.account()
    if broker.name == "sim":
        st.sidebar.metric("Sim realized P&L (all variants)", f"${acct['realized_pnl']:+,.0f}",
                          help="Each experiment variant has its own virtual account; see the Experiments tab")
    else:
        st.sidebar.metric("Equity", f"${acct['equity']:,.0f}")
    st.sidebar.caption(json.dumps({k: v for k, v in acct.items() if k != 'equity'}, default=str))
except Exception as e:
    st.sidebar.error(f"account error: {e}")
st.sidebar.caption(f"Risk per trade {SETTINGS.max_risk_per_trade:.0%} of ${SETTINGS.account_size:,.0f} "
                   f"| max total {SETTINGS.max_total_risk:.0%}")
if st.sidebar.button("Refresh market data"):
    data.clear_cache()
    st.cache_data.clear()


def payoff_chart(pos, title=""):
    S0 = pos.underlying
    lo, hi = S0 * 0.8, S0 * 1.2
    xs = np.linspace(lo, hi, 300)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=pos.pnl_at_expiry(xs), name="At expiry", line=dict(width=3)))
    d = data.dte(pos.expiry)
    for frac in (0.5,):
        days = int(d * frac)
        if days > 0:
            fig.add_trace(go.Scatter(x=xs, y=pos.pnl_before_expiry(xs, days), name=f"In {days} days",
                                     line=dict(dash="dash")))
    fig.add_trace(go.Scatter(x=xs, y=pos.pnl_before_expiry(xs, 0), name="Today", line=dict(dash="dot")))
    fig.add_hline(y=0, line_color="gray")
    fig.add_vline(x=S0, line_color="orange", annotation_text=f"now {S0:.2f}")
    iv = pos.atm_iv()
    em = data.pricing.expected_move(S0, iv, max(d, 1))
    fig.add_vrect(x0=S0 - em, x1=S0 + em, fillcolor="orange", opacity=0.07,
                  annotation_text="±1σ expected move", annotation_position="top left")
    for b in pos.breakevens():
        fig.add_vline(x=b, line_dash="dot", line_color="green")
    fig.update_layout(title=title, xaxis_title="Stock price", yaxis_title="P&L ($)", height=420,
                      margin=dict(t=40, b=10))
    return fig


(t_exp, t_scan, t_lab, t_pos, t_jour, t_bt, t_play) = st.tabs(
    ["Experiments", "Scanner", "Strategy Lab", "Positions", "Journal", "Backtest", "Playbook"])

# ---------------------------------------------------------------- experiments
with t_exp:
    st.subheader("Automated experiments: are we profitable?")
    try:
        arms = experiments.load()
    except Exception as e:
        arms = {}
        st.error(f"experiments.toml: {e}")
    tr = journal.trades()
    tr = tr.assign(variant=tr.variant.fillna("manual")) if not tr.empty else tr
    rows = []
    for name, v in arms.items():
        d = tr[tr.variant == name] if not tr.empty else tr
        cap = float(v["settings"].get("account_size", SETTINGS.account_size))
        closed = d[d.status == "closed"] if not d.empty else d
        real = float(closed.pnl.sum()) if not closed.empty else 0.0
        unreal = experiments._unrealized(d) if not d.empty else 0.0
        verdict, t = experiments._verdict(closed.pnl if not closed.empty else pd.Series(dtype=float))
        rows.append({"variant": name, "enabled": v["enabled"], "total_pnl": round(real + unreal, 2),
                     "return": f"{(real + unreal) / cap:+.2%}", "realized": round(real, 2),
                     "open_pnl": round(unreal, 2), "closed": len(closed),
                     "wins": int((closed.pnl > 0).sum()) if not closed.empty else 0,
                     "open": int((d.status == "open").sum()) if not d.empty else 0,
                     "win_rate": round(float((closed.pnl > 0).mean()), 2) if not closed.empty else None,
                     "verdict": verdict, "description": v["description"]})
    sb = pd.DataFrame(rows)
    if not sb.empty:
        total = sb.total_pnl.sum()
        cap_all = sum(float(v["settings"].get("account_size", SETTINGS.account_size)) for v in arms.values())
        c = st.columns(4)
        c[0].metric("Total paper P&L", f"${total:+,.0f}", f"{total / cap_all:+.2%}")
        c[1].metric("Realized (closed)", f"${sb.realized.sum():+,.0f}")
        c[2].metric("Open (mark-to-market)", f"${sb.open_pnl.sum():+,.0f}")
        c[3].metric("Closed / open trades", f"{int(sb.closed.sum())} / {int(sb.open.sum())}")
        fig = go.Figure(go.Bar(x=sb.variant, y=sb.total_pnl,
                               marker_color=["#2e8b57" if x >= 0 else "#c0392b" for x in sb.total_pnl],
                               text=[f"${x:+,.0f}" for x in sb.total_pnl], textposition="outside"))
        fig.update_layout(title="P&L by strategy variant", height=320, yaxis_title="$", margin=dict(t=40, b=10))
        st.plotly_chart(fig, width="stretch")
        st.dataframe(sb, width="stretch", hide_index=True)
        if sb.closed.max() < experiments.MIN_TRADES_FOR_VERDICT:
            st.info(f"Too early to judge: verdicts need {experiments.MIN_TRADES_FOR_VERDICT}+ closed trades "
                    f"per variant (most so far: {int(sb.closed.max())}).")
    closed_all = tr[tr.status == "closed"].sort_values("closed_at") if not tr.empty else tr
    if not closed_all.empty:
        curve = closed_all.assign(day=closed_all.closed_at.str[:10]).pivot_table(
            index="day", columns="variant", values="pnl", aggfunc="sum").fillna(0).cumsum()
        fig = go.Figure([go.Scatter(x=curve.index, y=curve[c], name=c, mode="lines+markers") for c in curve])
        fig.update_layout(title="Cumulative realized P&L by variant", height=340, yaxis_title="$",
                          margin=dict(t=40, b=10))
        fig.update_xaxes(type="category", title="close date")
        st.plotly_chart(fig, width="stretch")
        b = experiments._bucket(closed_all)
        c1, c2 = st.columns(2)
        for col, by, title in ((c1, "iv_bucket", "By IV rank at entry"), (c2, "trend", "By trend at entry"),
                               (c1, "strategy", "By strategy"), (c2, "exit_reason", "By exit reason")):
            g = experiments._group(b, by)
            if not g.empty:
                col.markdown(f"**{title}**")
                col.dataframe(g, width="stretch", hide_index=True)
    else:
        st.caption("Charts appear once trades start closing (typically 1-4 weeks after opening).")
    open_now = tr[tr.status == "open"] if not tr.empty else tr
    if not open_now.empty:
        st.markdown("**Open positions**")
        st.dataframe(open_now[["id", "variant", "opened_at", "ticker", "strategy", "contracts", "entry_price",
                               "last_mark", "max_profit", "max_loss", "pop"]], width="stretch", hide_index=True)
    st.markdown("**Reports**")
    rep_files = sorted((ROOT / "reports").glob("*/*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if rep_files:
        pick = st.selectbox("Daily reports, weekly reports and Hermes reviews (newest first)",
                            [str(p.relative_to(ROOT)) for p in rep_files])
        st.markdown((ROOT / pick).read_text())
    else:
        st.caption("No reports yet.")

# ---------------------------------------------------------------- scanner
with t_scan:
    st.subheader("Scan the watchlist")
    tick_in = st.text_input("Tickers", ", ".join(SETTINGS.watchlist))
    show_all = st.checkbox("Show rejected ideas (learn why)", value=True)
    if st.button("Run scan", type="primary"):
        tickers = [t.strip().upper() for t in tick_in.split(",") if t.strip()]
        bar = st.progress(0.0)
        ctx, ideas = scanner.scan(tickers, progress=lambda i, n, t: bar.progress((i + 1) / n, text=t))
        st.session_state["scan"] = (ctx, ideas)
    if "scan" in st.session_state:
        ctx, ideas = st.session_state["scan"]
        st.markdown("**Market context**")
        cdf = pd.DataFrame(ctx)
        cols = [c for c in ["ticker", "price", "trend", "rsi", "iv", "iv_rank", "iv_source", "forecast_vol",
                            "vol_premium", "earnings", "playbook", "error"] if c in cdf]
        st.dataframe(cdf[cols], width="stretch", hide_index=True)
        rows = [i.row() for i in ideas if show_all or i.passed]
        st.markdown(f"**Ideas** — {sum(i.passed for i in ideas)} pass all rules")
        if rows:
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        passing = [i for i in ideas if i.passed or show_all]
        if passing:
            labels = [f"{i.ticker} {i.strategy} ({'PASS' if i.passed else 'fail'}, score {i.score:.1f})"
                      for i in passing if i.position]
            pick = st.selectbox("Inspect / trade", labels)
            idea = [i for i in passing if i.position][labels.index(pick)]
            c1, c2 = st.columns([3, 2])
            c1.plotly_chart(payoff_chart(idea.position, pick), width="stretch")
            c2.markdown(f"**Why this strategy:** {playbook.WHY.get(idea.strategy, '')}")
            c2.json(idea.summary)
            if idea.reasons:
                c2.warning("Rule issues: " + "; ".join(idea.reasons))
            thesis = c2.text_area("Thesis (required): why this trade, what would make you wrong?")
            n = c2.number_input("Contracts", 1, 50, max(1, idea.sizing.get("contracts") or 1))
            if c2.button(f"Open on {broker.name}", disabled=not thesis):
                c2.write(manager.place(idea, broker, int(n), thesis))

# ---------------------------------------------------------------- strategy lab
with t_lab:
    st.subheader("Strategy Lab: build any strategy on a live chain")
    c1, c2, c3, c4 = st.columns(4)
    t = c1.text_input("Ticker", "SPY").upper()
    strat = c2.selectbox("Strategy", list(BUILDERS))
    try:
        exps = [e for e in data.expirations(t) if 7 <= data.dte(e) <= 120]
        default = data.pick_expiry(t) or exps[0]
        exp = c3.selectbox("Expiry", exps, index=exps.index(default) if default in exps else 0)
        delta = c4.slider("Short/primary delta", 0.05, 0.70, 0.25 if "Spread" in strat or "Condor" in strat else 0.30, 0.01)
        ch = data.chain(t, exp)
        pos = BUILDERS[strat](t, ch, delta)
        if pos:
            fv = data.forecast_vol(t)
            lr = data.return_distribution(t, data.dte(exp), fv)
            s = pos.summary(fv, lr)
            a, b = st.columns([3, 2])
            a.plotly_chart(payoff_chart(pos, f"{t} {strat} {exp}"), width="stretch")
            b.markdown(f"**{strat}** — {playbook.WHY.get(strat, '')}")
            b.metric("Net premium / share", f"{s['net_premium']:+.2f}", help="+ credit, - debit")
            m1, m2, m3 = b.columns(3)
            m1.metric("Max profit", "unlimited" if s["max_profit"] is None else f"${s['max_profit']:,.0f}")
            m2.metric("Max loss", "unlimited" if s["max_loss"] is None else f"${s['max_loss']:,.0f}")
            m3.metric("POP", f"{s['pop']:.0%}")
            e = s["edge"]
            m1.metric("Edge EV", f"${e['ev']:,.0f}", help="Expected P&L at expiry using the stock's real return history, scaled to our vol forecast, after slippage")
            m2.metric("Hist. win rate", f"{e['win_rate']:.0%}")
            m3.metric("Worst 5% avg", f"${e['cvar_5']:,.0f}")
            b.json({"legs": s["legs"], "breakevens": s["breakevens"], "greeks": s["greeks"],
                    "forecast_vol": round(fv, 3), "atm_iv": round(pos.atm_iv(), 3)})
        else:
            st.info("Couldn't build that strategy from this chain.")
        with st.expander("Option chain"):
            st.dataframe(ch, width="stretch", hide_index=True)
    except Exception as ex:
        st.error(str(ex))

# ---------------------------------------------------------------- positions
with t_pos:
    st.subheader("Open positions")
    c1, c2 = st.columns(2)
    def review_all(auto_close: bool):
        """Each experiment variant is reviewed with its OWN exit rules."""
        rows = []
        for m in manager.sync_orders(broker):
            st.write(m)
        arms = {"manual": {"settings": {}}}
        try:
            arms.update(experiments.load())
        except Exception as e:
            st.warning(f"experiments.toml: {e}")
        for name, v in arms.items():
            with use_settings({**v["settings"], "variant": name}):
                for r in manager.review(broker, auto_close=auto_close, variant=name):
                    rows.append({"variant": name, **r})
        return rows

    if c1.button("Sync orders + mark positions"):
        st.session_state["review"] = review_all(False)
    if c2.button("Close everything that hit an exit rule"):
        st.session_state["review"] = review_all(True)
    if st.session_state.get("review"):
        st.dataframe(pd.DataFrame(st.session_state["review"]), width="stretch", hide_index=True)
    open_df = journal.trades("open")
    if not open_df.empty:
        st.dataframe(open_df[["id", "opened_at", "ticker", "strategy", "contracts", "entry_price",
                              "last_mark", "max_profit", "max_loss", "pop", "thesis"]],
                     width="stretch", hide_index=True)
        tid = st.selectbox("Close trade id", open_df.id.tolist())
        if st.button("Close now"):
            st.write(manager.close_trade(int(tid), broker))

# ---------------------------------------------------------------- journal
with t_jour:
    st.subheader("Journal and performance")
    s = journal.stats()
    if s.get("trades"):
        cols = st.columns(6)
        for col, (k, label) in zip(cols, [("trades", "Trades"), ("win_rate", "Win rate"), ("total_pnl", "Total P&L"),
                                          ("expectancy", "Expectancy/trade"), ("profit_factor", "Profit factor"),
                                          ("max_drawdown", "Max drawdown")]):
            v = s.get(k)
            col.metric(label, f"{v:.0%}" if k == "win_rate" else f"{v:,.2f}" if isinstance(v, (int, float)) else str(v))
        closed = journal.trades("closed").sort_values("closed_at")
        st.line_chart(closed.set_index("closed_at").pnl.cumsum(), height=220)
        st.markdown("**By strategy**"); st.dataframe(journal.breakdown("strategy"), width="stretch")
        st.markdown("**By regime**"); st.dataframe(journal.breakdown("regime"), width="stretch")
    else:
        st.info("No closed trades yet. Paper trade, then come back here weekly.")
    all_t = journal.trades()
    if not all_t.empty:
        st.dataframe(all_t, width="stretch", hide_index=True)
        st.markdown("**Post-trade review** — grade the *process*, not the outcome.")
        tid = st.selectbox("Trade", all_t.id.tolist(), key="lesson_id")
        g = st.selectbox("Grade (did I follow my rules?)", ["A", "B", "C", "D", "F"])
        lesson = st.text_area("Lesson learned")
        if st.button("Save review"):
            journal.update(int(tid), grade=g, lesson=lesson)
            st.success("saved")

# ---------------------------------------------------------------- backtest
with t_bt:
    st.subheader("Backtest rules on history")
    st.caption("Simulated option prices: Black-Scholes with real VIX/VXN/GVZ implied vol for SPY/QQQ/GLD, "
               "realized-vol proxy otherwise. Compare rules against each other; don't treat P&L as exact.")
    c = st.columns(4)
    bt_t = c[0].text_input("Ticker ", "SPY").upper()
    bt_s = c[1].selectbox("Strategy ", ["Bull Put Spread", "Cash-Secured Put", "Iron Condor", "Bear Call Spread",
                                        "Bull Call Spread", "Bear Put Spread"])
    bt_start = c[2].text_input("Start", "2012-01-01")
    regime = c[3].checkbox("Playbook regime filter")
    c = st.columns(5)
    delta = c[0].slider("Short delta", 0.10, 0.40, 0.25, 0.01)
    tp = c[1].slider("Take profit (% of max)", 0.25, 1.0, 0.5, 0.05)
    exit_dte = c[2].slider("Exit at DTE", 0, 30, 21)
    dte_ = c[3].slider("Entry DTE", 14, 90, 45)
    min_ivr = c[4].slider("Min IV rank", 0, 80, 0)
    if st.button("Run backtest", type="primary"):
        r = bt_run(bt_t, BTConfig(strategy=bt_s, start=bt_start, short_delta=delta, take_profit=tp,
                                  exit_dte=exit_dte, dte=dte_, use_regime_filter=regime,
                                  min_iv_rank=min_ivr or None))
        st.caption(f"IV source: {r['iv_source']}")
        stt = r["stats"]
        cols = st.columns(7)
        for col, k in zip(cols, ["trades", "win_rate", "expectancy", "profit_factor", "cagr", "max_drawdown", "sharpe"]):
            col.metric(k, stt.get(k))
        st.write("Exits:", stt.get("exits"), " | Buy & hold CAGR:", stt.get("buy_hold_cagr"))
        st.line_chart(r["equity"], height=260)
        st.dataframe(r["trades"], width="stretch", hide_index=True)

# ---------------------------------------------------------------- playbook
with t_play:
    for f in ("PLAYBOOK.md", "RESEARCH_RESULTS.md"):
        p = ROOT / "docs" / f
        if p.exists():
            with st.expander(f, expanded=(f == "PLAYBOOK.md")):
                st.markdown(p.read_text())
