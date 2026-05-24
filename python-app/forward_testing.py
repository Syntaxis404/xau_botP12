"""
forward_testing.py
──────────────────
Forward Testing Mode — continuous analysis on demo/live data.

Records real market behavior, bot stability metrics, and computes
a rolling performance snapshot that feeds the advanced dashboard.

State file: trades/forward_testing.json
Run:        python3 forward_testing.py [--json]
"""

import json
import os
import csv
import sys
from datetime import datetime, timezone, timedelta
from typing import Any

TRADES_DIR  = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE  = os.path.join(TRADES_DIR, "forward_testing.json")
TRADES_CSV  = os.path.join(TRADES_DIR, "trades_log.csv")
RUNTIME_FILE = os.path.join(TRADES_DIR, "runtime_state.json")
PAPER_FILE  = os.path.join(TRADES_DIR, "paper_trades.json")


def _read_json(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def _write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def _load_closed_trades() -> list[dict]:
    paper = _read_json(PAPER_FILE)
    return paper.get("closed_trades", [])


def _load_csv_signals(days: int = 7) -> list[dict]:
    """Load recent signal rows from trades_log.csv."""
    rows: list[dict] = []
    if not os.path.isfile(TRADES_CSV):
        return rows
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    try:
        with open(TRADES_CSV, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    ts_str = row.get("timestamp", "")
                    ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
                    if ts >= cutoff:
                        rows.append(row)
                except Exception:
                    rows.append(row)
    except Exception:
        pass
    return rows


def compute_forward_testing() -> dict:
    """Compute forward testing metrics from live execution data."""
    now = datetime.now(timezone.utc)
    runtime  = _read_json(RUNTIME_FILE)
    closed   = _load_closed_trades()
    signals  = _load_csv_signals(days=7)

    # ── Stability metrics ─────────────────────────────────────────────────────
    status        = runtime.get("status", "unknown")
    uptime_secs   = runtime.get("uptime_seconds", 0) or 0
    restarts      = runtime.get("restart_count", 0) or 0
    crashes       = runtime.get("total_crashes", 0) or 0
    consec_fail   = runtime.get("consecutive_failures", 0) or 0
    loop_alive    = runtime.get("loop_alive", False)

    stability_score = 100
    if crashes > 0:       stability_score -= min(30, crashes * 10)
    if restarts > 2:      stability_score -= min(20, (restarts - 2) * 5)
    if consec_fail > 0:   stability_score -= min(20, consec_fail * 10)
    if not loop_alive:    stability_score -= 15
    stability_score = max(0, stability_score)

    stability_label = (
        "Excellent" if stability_score >= 85 else
        "Good"      if stability_score >= 70 else
        "Fair"      if stability_score >= 50 else
        "Poor"
    )

    # ── Signal distribution (last 7 days from CSV) ────────────────────────────
    buy_count = sell_count = no_trade_count = 0
    for row in signals:
        sig = row.get("signal", "")
        if sig == "BUY":       buy_count      += 1
        elif sig == "SELL":    sell_count     += 1
        else:                  no_trade_count += 1

    total_signals = buy_count + sell_count + no_trade_count
    signal_rate   = round(total_signals / 7, 1) if signals else 0.0  # signals/day

    # ── Trade execution metrics (from paper trades) ───────────────────────────
    recent_cutoff = now - timedelta(days=7)
    recent_trades: list[dict] = []
    for t in closed:
        ct = t.get("close_time") or t.get("closed_at") or ""
        try:
            if "T" in ct:
                td = datetime.fromisoformat(ct.replace("Z", "+00:00"))
            else:
                td = datetime.strptime(ct, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
            if td >= recent_cutoff:
                recent_trades.append(t)
        except Exception:
            recent_trades.append(t)

    total_recent  = len(recent_trades)
    wins_recent   = sum(1 for t in recent_trades if (t.get("outcome") or t.get("result", "")) == "win")
    losses_recent = total_recent - wins_recent
    win_rate_7d   = round(wins_recent / total_recent * 100, 1) if total_recent else None

    pnl_7d = sum(
        float(t.get("pnl_usd") or t.get("total_pnl_usd") or 0)
        for t in recent_trades
    )

    # ── Market behavior tracking ──────────────────────────────────────────────
    regimes: dict[str, int] = {}
    sessions: dict[str, int] = {}
    for row in signals:
        # regime not directly in CSV, track session
        sess = row.get("session", "unknown")
        sessions[sess] = sessions.get(sess, 0) + 1

    # ── Testing phase classification ──────────────────────────────────────────
    phase: str
    if total_recent == 0:
        phase = "Initializing"
    elif total_recent < 10:
        phase = "Early Data Collection"
    elif total_recent < 30:
        phase = "Calibration Phase"
    elif total_recent < 100:
        phase = "Active Forward Testing"
    else:
        phase = "Mature Dataset"

    # ── Data quality score ────────────────────────────────────────────────────
    data_quality = min(100, int(total_recent / 100 * 70) + min(30, total_signals // 5))

    result = {
        "mode":              "forward_testing",
        "phase":             phase,
        "status":            status,
        "updated_at":        now.isoformat(),
        "uptime_seconds":    uptime_secs,
        "loop_alive":        loop_alive,

        "stability": {
            "score":               stability_score,
            "label":               stability_label,
            "restart_count":       restarts,
            "crash_count":         crashes,
            "consecutive_failures": consec_fail,
        },

        "signals_7d": {
            "total":        total_signals,
            "buy":          buy_count,
            "sell":         sell_count,
            "no_trade":     no_trade_count,
            "per_day":      signal_rate,
            "sessions":     sessions,
        },

        "execution_7d": {
            "total_trades":  total_recent,
            "wins":          wins_recent,
            "losses":        losses_recent,
            "win_rate":      win_rate_7d,
            "pnl_usd":       round(pnl_7d, 2),
        },

        "data_quality": data_quality,

        "totals": {
            "all_closed_trades": len(closed),
            "all_signals_7d":    total_signals,
        },
    }

    _write_json(STATE_FILE, result)
    return result


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_forward_testing()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Phase:           {data['phase']}")
        print(f"Status:          {data['status']}")
        print(f"Stability:       {data['stability']['label']} ({data['stability']['score']}/100)")
        print(f"Signals 7d:      {data['signals_7d']['total']} ({data['signals_7d']['per_day']}/day)")
        print(f"Trades 7d:       {data['execution_7d']['total_trades']} | WR {data['execution_7d']['win_rate']}%")
        print(f"P&L 7d:          ${data['execution_7d']['pnl_usd']:+.2f}")
        print(f"Data quality:    {data['data_quality']}/100")
