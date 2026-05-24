"""
analytics.py
────────────
Performance analytics engine for the XAUUSD bot.

Reads `trades/paper_trades.json` and returns a comprehensive performance
report covering every metric a serious trader cares about:

  • Win rate, total trades, wins/losses
  • Gross profit, gross loss, net P&L
  • Average winning trade, average losing trade
  • Profit factor      (gross profit / gross loss)
  • Expectancy         (expected $ per trade)
  • Maximum drawdown   ($ and % from peak equity)
  • Consecutive wins & losses (current streak + historical max)
  • Sharpe ratio        (annualised, using per-trade returns)
  • Average holding time (minutes)
  • Average Reward:Risk  (from SL/TP geometry)
  • Best trading session   (by net P&L)
  • Best trading hour      (by net P&L) — UTC hours
  • BUY vs SELL breakdown
  • By strategy breakdown
  • Equity curve           (cumulative P&L over time)
  • Weekly / monthly P&L breakdown
  • Recent trades          (last 10, ready for the dashboard)

Run:
    python analytics.py            # pretty-prints the report
    python analytics.py --json     # outputs raw JSON (used by the API server)
"""

import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from statistics import mean, stdev

from config import PAPER_TRADES_FILE


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _trade_pnl(trade: dict) -> float:
    """Return a trade's USD P&L. Returns 0.0 on any missing/invalid data."""
    raw = trade.get("pnl_usd")
    if raw is None:
        raw = trade.get("pnl")
    if raw is None:
        return 0.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _safe_mean(values: list) -> float:
    return round(mean(values), 2) if values else 0.0


def _parse_dt(ts: str) -> datetime | None:
    """Parse an 'opened_at' string like '2026-05-22 14:35 UTC'."""
    if not ts:
        return None
    try:
        return datetime.strptime(ts[:16], "%Y-%m-%d %H:%M")
    except Exception:
        return None


def _parse_hour(timestamp: str) -> int | None:
    dt = _parse_dt(timestamp)
    return dt.hour if dt else None


def _week_key(ts: str) -> str | None:
    """Return ISO week key like '2026-W21'."""
    dt = _parse_dt(ts)
    if not dt:
        return None
    iso = dt.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def _month_key(ts: str) -> str | None:
    """Return month key like '2026-05'."""
    dt = _parse_dt(ts)
    return dt.strftime("%Y-%m") if dt else None


def _holding_minutes(trade: dict) -> float | None:
    """Return holding duration in minutes between opened_at and closed_at."""
    opened = _parse_dt(trade.get("opened_at", ""))
    closed = _parse_dt(trade.get("closed_at", ""))
    if not opened or not closed:
        return None
    diff = (closed - opened).total_seconds() / 60.0
    return round(diff, 1) if diff >= 0 else None


def _computed_rr(trade: dict) -> float | None:
    """
    Reward:Risk ratio from the trade geometry.
    RR = |TP - entry| / |SL - entry|
    Returns None if any field is missing or SL == entry.
    """
    try:
        entry = float(trade.get("entry_price") or 0)
        sl    = float(trade.get("stop_loss")   or 0)
        tp    = float(trade.get("take_profit") or 0)
        sl_dist = abs(entry - sl)
        tp_dist = abs(entry - tp)
        if sl_dist == 0:
            return None
        return round(tp_dist / sl_dist, 2)
    except Exception:
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Data loading
# ──────────────────────────────────────────────────────────────────────────────

def load_closed_trades() -> list:
    if not os.path.isfile(PAPER_TRADES_FILE):
        return []
    try:
        with open(PAPER_TRADES_FILE) as f:
            state = json.load(f)
        closed = state.get("closed_trades", [])
        return closed if isinstance(closed, list) else []
    except (OSError, ValueError):
        return []


# ──────────────────────────────────────────────────────────────────────────────
# Core metric calculations
# ──────────────────────────────────────────────────────────────────────────────

def _drawdown(trades: list) -> dict:
    """Walk equity curve and find worst peak-to-trough drop."""
    equity      = 0.0
    peak        = 0.0
    max_dd_usd  = 0.0
    max_dd_pct  = 0.0

    for t in trades:
        equity += _trade_pnl(t)
        if equity > peak:
            peak = equity
        drop = equity - peak
        if drop < max_dd_usd:
            max_dd_usd = drop
            max_dd_pct = abs(drop) / peak * 100 if peak > 0 else 0.0

    return {
        "max_drawdown_usd": round(max_dd_usd, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "peak_equity":      round(peak, 2),
        "current_equity":   round(equity, 2),
    }


def _streaks(trades: list) -> dict:
    max_wins   = max_losses = 0
    cur_wins   = cur_losses = 0
    last_type  = "NONE"

    for t in trades:
        if t.get("result") == "WIN":
            cur_wins  += 1
            cur_losses = 0
            last_type  = "WIN"
            max_wins   = max(max_wins, cur_wins)
        elif t.get("result") == "LOSS":
            cur_losses += 1
            cur_wins    = 0
            last_type   = "LOSS"
            max_losses  = max(max_losses, cur_losses)

    current_streak = cur_wins if last_type == "WIN" else -cur_losses
    return {
        "current_streak":         current_streak,
        "current_streak_type":    last_type,
        "max_consecutive_wins":   max_wins,
        "max_consecutive_losses": max_losses,
    }


def _sharpe_ratio(trades: list) -> float | None:
    """
    Compute a basic annualised Sharpe ratio from per-trade USD returns.

    Assumes 252 trading days / year and ~5 trades per day as a rough proxy
    for the number of "observations" per year. Returns None if < 2 trades.
    """
    if len(trades) < 2:
        return None
    returns = [_trade_pnl(t) for t in trades]
    mu      = mean(returns)
    sigma   = stdev(returns)
    if sigma == 0:
        return None
    # Annualisation factor: sqrt(252 * avg_trades_per_day)
    # We don't know the exact trade frequency, so use sqrt(252) as conservative.
    sharpe = (mu / sigma) * (252 ** 0.5)
    return round(sharpe, 2)


def _equity_curve(trades: list) -> list:
    """
    Build equity curve data points for charting.

    Returns a list of {time, equity, trade_id, result} dicts
    sorted chronologically.  `equity` is cumulative P&L from trade 0.
    """
    curve   = []
    running = 0.0
    for t in trades:
        running += _trade_pnl(t)
        curve.append({
            "time":     t.get("closed_at") or t.get("opened_at") or "",
            "equity":   round(running, 2),
            "trade_id": t.get("id"),
            "result":   t.get("result"),
            "pnl":      round(_trade_pnl(t), 2),
        })
    return curve


def _group_by(trades: list, key_fn) -> list:
    """Group trades by key_fn and compute per-bucket stats, sorted by net_pnl."""
    buckets = defaultdict(list)
    for t in trades:
        key = key_fn(t)
        if key is None or key == "":
            continue
        buckets[key].append(t)

    rows = []
    for key, group in buckets.items():
        wins   = sum(1 for t in group if t.get("result") == "WIN")
        losses = sum(1 for t in group if t.get("result") == "LOSS")
        total  = wins + losses
        pnl    = sum(_trade_pnl(t) for t in group)
        rows.append({
            "key":      key,
            "trades":   total,
            "wins":     wins,
            "losses":   losses,
            "win_rate": round(wins / total * 100, 1) if total else 0.0,
            "net_pnl":  round(pnl, 2),
        })

    rows.sort(key=lambda r: r["net_pnl"], reverse=True)
    return rows


def _group_by_period(trades: list, key_fn) -> list:
    """Group trades by time period, sorted chronologically."""
    buckets = defaultdict(float)
    counts  = defaultdict(int)
    wins    = defaultdict(int)
    for t in trades:
        key = key_fn(t)
        if not key:
            continue
        buckets[key] += _trade_pnl(t)
        counts[key]  += 1
        if t.get("result") == "WIN":
            wins[key] += 1

    rows = []
    for key in sorted(buckets.keys()):
        total = counts[key]
        rows.append({
            "key":      key,
            "net_pnl":  round(buckets[key], 2),
            "trades":   total,
            "wins":     wins[key],
            "losses":   total - wins[key],
            "win_rate": round(wins[key] / total * 100, 1) if total else 0.0,
        })
    return rows


def _score_stats(trades: list) -> dict:
    scored = [t for t in trades if t.get("score") is not None]
    if not scored:
        return {
            "scored_trades":    0,
            "avg_score":        None,
            "avg_score_wins":   None,
            "avg_score_losses": None,
            "by_grade":         [],
        }

    all_scores  = [t["score"] for t in scored]
    win_scores  = [t["score"] for t in scored if t.get("result") == "WIN"]
    loss_scores = [t["score"] for t in scored if t.get("result") == "LOSS"]

    grade_counts: dict = defaultdict(int)
    for t in scored:
        grade_counts[t.get("score_grade", "Unknown")] += 1
    by_grade = [
        {"grade": g, "count": c}
        for g, c in sorted(grade_counts.items(), key=lambda x: -x[1])
    ]

    return {
        "scored_trades":    len(scored),
        "avg_score":        round(sum(all_scores)  / len(all_scores),  1),
        "avg_score_wins":   round(sum(win_scores)  / len(win_scores),  1) if win_scores  else None,
        "avg_score_losses": round(sum(loss_scores) / len(loss_scores), 1) if loss_scores else None,
        "by_grade":         by_grade,
    }


def _holding_time_stats(trades: list) -> dict:
    """Compute average, min, max holding time in minutes across closed trades."""
    times = [_holding_minutes(t) for t in trades]
    times = [t for t in times if t is not None]
    if not times:
        return {"avg_holding_minutes": None, "min_holding_minutes": None, "max_holding_minutes": None}
    return {
        "avg_holding_minutes": round(mean(times), 1),
        "min_holding_minutes": round(min(times),  1),
        "max_holding_minutes": round(max(times),  1),
    }


def _avg_rr(trades: list) -> float | None:
    """Average Reward:Risk ratio across all trades that have SL/TP data."""
    rrs = [_computed_rr(t) for t in trades]
    rrs = [r for r in rrs if r is not None]
    return round(mean(rrs), 2) if rrs else None


# ──────────────────────────────────────────────────────────────────────────────
# Main report assembly
# ──────────────────────────────────────────────────────────────────────────────

def compute_analytics(trades: list | None = None) -> dict:
    """
    Build the complete analytics report.

    Args:
        trades: List of closed trade dicts. If None, loads from disk.

    Returns:
        Dict with every metric ready for display in the web dashboard.
    """
    if trades is None:
        trades = load_closed_trades()

    total = len(trades)
    if total == 0:
        empty_holding = {"avg_holding_minutes": None, "min_holding_minutes": None, "max_holding_minutes": None}
        return {
            "total_trades": 0,
            "wins": 0, "losses": 0,
            "win_rate": 0.0,
            "gross_profit": 0.0, "gross_loss": 0.0, "net_pnl": 0.0,
            "avg_profit":  0.0, "avg_loss":   0.0,
            "profit_factor": 0.0, "expectancy": 0.0,
            "sharpe_ratio": None,
            "avg_rr": None,
            **empty_holding,
            "max_drawdown_usd": 0.0, "max_drawdown_pct": 0.0,
            "peak_equity": 0.0, "current_equity": 0.0,
            "current_streak": 0, "current_streak_type": "NONE",
            "max_consecutive_wins": 0, "max_consecutive_losses": 0,
            "best_session": None, "by_session": [],
            "best_regime": None, "by_regime": [],
            "best_hour":    None, "by_hour":    [],
            "by_signal":    [],
            "by_strategy":  [],
            "by_week":      [],
            "by_month":     [],
            "equity_curve": [],
            "recent_trades": [],
            "score_stats": _score_stats([]),
        }

    wins_list   = [_trade_pnl(t) for t in trades if t.get("result") == "WIN"]
    losses_list = [abs(_trade_pnl(t)) for t in trades if t.get("result") == "LOSS"]
    wins        = len(wins_list)
    losses      = len(losses_list)
    counted     = wins + losses

    gross_profit = round(sum(wins_list),   2)
    gross_loss   = round(sum(losses_list), 2)
    net_pnl      = round(gross_profit - gross_loss, 2)
    win_rate     = round(wins / counted * 100, 1) if counted else 0.0

    avg_profit   = _safe_mean(wins_list)
    avg_loss     = _safe_mean(losses_list)

    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)
    expectancy    = round((gross_profit - gross_loss) / counted, 2) if counted else 0.0

    dd      = _drawdown(trades)
    streaks = _streaks(trades)
    holding = _holding_time_stats(trades)

    by_session  = _group_by(trades, lambda t: t.get("session"))
    by_hour     = _group_by(trades, lambda t: _parse_hour(t.get("opened_at", "")))
    by_signal   = _group_by(trades, lambda t: t.get("signal"))
    by_regime   = _group_by(trades, lambda t: t.get("regime") or "Unknown")
    by_strategy = _group_by(trades, lambda t: t.get("strategy_label") or t.get("strategy") or "Unknown")
    by_week     = _group_by_period(trades, lambda t: _week_key(t.get("closed_at") or t.get("opened_at", "")))
    by_month    = _group_by_period(trades, lambda t: _month_key(t.get("closed_at") or t.get("opened_at", "")))

    best_session = by_session[0]["key"] if by_session else None
    best_regime  = by_regime[0]["key"]  if by_regime  else None
    best_hour    = (
        f"{by_hour[0]['key']:02d}:00 UTC" if by_hour and by_hour[0]["key"] is not None else None
    )

    # Recent trades — last 10, newest first, with trimmed fields
    recent_trades = []
    for t in reversed(trades[-10:]):
        recent_trades.append({
            "id":              t.get("id"),
            "signal":          t.get("signal"),
            "result":          t.get("result"),
            "entry_price":     t.get("entry_price"),
            "close_price":     t.get("close_price"),
            "pnl_usd":         round(_trade_pnl(t), 2),
            "session":         t.get("session"),
            "strategy":        t.get("strategy_label") or t.get("strategy"),
            "regime":          t.get("regime_label") or t.get("regime"),
            "score":           t.get("score"),
            "atr":             t.get("atr"),
            "holding_minutes": t.get("holding_time_minutes"),
            "computed_rr":     t.get("computed_rr") or _computed_rr(t),
            "opened_at":       t.get("opened_at"),
            "closed_at":       t.get("closed_at"),
        })

    return {
        "total_trades":           total,
        "wins":                   wins,
        "losses":                 losses,
        "win_rate":               win_rate,
        "gross_profit":           gross_profit,
        "gross_loss":             gross_loss,
        "net_pnl":                net_pnl,
        "avg_profit":             avg_profit,
        "avg_loss":               avg_loss,
        "profit_factor":          profit_factor,
        "expectancy":             expectancy,
        "sharpe_ratio":           _sharpe_ratio(trades),
        "avg_rr":                 _avg_rr(trades),
        **holding,
        **dd,
        **streaks,
        "best_session":           best_session,
        "by_session":             by_session,
        "best_hour":              best_hour,
        "by_hour":                by_hour,
        "by_signal":              by_signal,
        "best_regime":            best_regime,
        "by_regime":              by_regime,
        "by_strategy":            by_strategy,
        "by_week":                by_week,
        "by_month":               by_month,
        "equity_curve":           _equity_curve(trades),
        "recent_trades":          recent_trades,
        "score_stats":            _score_stats(trades),
    }


# ──────────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────────

def _pretty_print(report: dict) -> None:
    print("═" * 60)
    print("XAUUSD Bot — Performance Analytics")
    print("═" * 60)
    if report["total_trades"] == 0:
        print("No closed trades yet.")
        return

    print(f"Total trades:          {report['total_trades']}")
    print(f"Wins / Losses:         {report['wins']} / {report['losses']}")
    print(f"Win rate:              {report['win_rate']}%")
    print(f"Net P&L:               ${report['net_pnl']}")
    print(f"Gross profit / loss:   ${report['gross_profit']} / ${report['gross_loss']}")
    print(f"Average win / loss:    ${report['avg_profit']} / ${report['avg_loss']}")
    print(f"Profit factor:         {report['profit_factor']}")
    print(f"Expectancy / trade:    ${report['expectancy']}")
    print(f"Sharpe ratio:          {report['sharpe_ratio']}")
    print(f"Avg Reward:Risk:       {report['avg_rr']}")
    print(f"Avg holding time:      {report['avg_holding_minutes']} min")
    print(f"Max drawdown:          ${report['max_drawdown_usd']} ({report['max_drawdown_pct']}%)")
    print(f"Max wins / losses run: {report['max_consecutive_wins']} / {report['max_consecutive_losses']}")
    print(f"Current streak:        {report['current_streak']} ({report['current_streak_type']})")
    print(f"Best session:          {report['best_session']}")
    print(f"Best hour (UTC):       {report['best_hour']}")
    if report["by_strategy"]:
        print("\nBy strategy:")
        for r in report["by_strategy"]:
            print(f"  {r['key'][:20]:20}  trades={r['trades']:3}  win={r['win_rate']:5}%  pnl=${r['net_pnl']}")


if __name__ == "__main__":
    report = compute_analytics()
    if "--json" in sys.argv:
        print(json.dumps(report))
    else:
        _pretty_print(report)
