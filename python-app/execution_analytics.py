"""
execution_analytics.py
───────────────────────
Execution Analytics — measures:
  - Latency (time from signal to execution)
  - Slippage (entry price vs expected price)
  - Spread impact (cost of bid-ask spread)
  - Execution quality score

State file: trades/execution_analytics.json
Run:        python3 execution_analytics.py [--json]
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from statistics import mean, stdev
from collections import defaultdict

TRADES_DIR  = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE  = os.path.join(TRADES_DIR, "execution_analytics.json")
PAPER_FILE  = os.path.join(TRADES_DIR, "paper_trades.json")
MT5_STATE   = os.path.join(TRADES_DIR, "mt5_state.json")
MT5_STATUS  = os.path.join(TRADES_DIR, "mt5_status.json")
EXEC_STATE  = os.path.join(TRADES_DIR, "execution_state.json")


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


def _is_win(t: dict) -> bool:
    return (t.get("outcome") or t.get("result", "")).lower() == "win"


def _pnl(t: dict) -> float:
    try:
        return float(t.get("pnl_usd") or t.get("total_pnl_usd") or 0)
    except Exception:
        return 0.0


def _holding_minutes(t: dict) -> float | None:
    hm = t.get("holding_minutes")
    if hm is not None:
        try:
            return float(hm)
        except Exception:
            pass
    # Compute from timestamps
    ot = t.get("open_time") or t.get("opened_at") or ""
    ct = t.get("close_time") or t.get("closed_at") or ""
    if not ot or not ct:
        return None
    try:
        def parse(s: str) -> datetime:
            if "T" in s:
                return datetime.fromisoformat(s.replace("Z", "+00:00"))
            return datetime.strptime(s, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
        return (parse(ct) - parse(ot)).total_seconds() / 60
    except Exception:
        return None


def compute_execution_analytics() -> dict:
    now     = datetime.now(timezone.utc)
    paper   = _read_json(PAPER_FILE)
    mt5     = _read_json(MT5_STATUS)
    exec_s  = _read_json(EXEC_STATE)

    closed  = paper.get("closed_trades", [])
    open_tr = paper.get("open_trades",   [])
    all_tr  = closed + open_tr

    # ── Latency analysis ──────────────────────────────────────────────────────
    # Proxy for latency: time from open to first price movement
    # We use holding_minutes as a proxy since real latency needs MT5 timestamps
    holding_times = [_holding_minutes(t) for t in closed if _holding_minutes(t) is not None]
    avg_holding   = round(mean(holding_times), 1)    if holding_times else None
    min_holding   = round(min(holding_times), 1)     if holding_times else None
    max_holding   = round(max(holding_times), 1)     if holding_times else None
    std_holding   = round(stdev(holding_times), 1)   if len(holding_times) >= 2 else None

    # ── Slippage analysis ─────────────────────────────────────────────────────
    # Slippage = |entry_price - close_price| vs expected move (ATR-based)
    slippage_data: list[float] = []
    for t in closed:
        entry  = t.get("entry_price") or t.get("open_price")
        close  = t.get("close_price") or t.get("exit_price")
        atr    = t.get("atr")
        if entry and close and atr:
            try:
                slip_pts = abs(float(entry) - float(close))
                slip_pct = slip_pts / float(atr) * 100
                slippage_data.append(slip_pct)
            except Exception:
                pass

    avg_slippage = round(mean(slippage_data), 2) if slippage_data else None
    slippage_quality = _slippage_label(avg_slippage)

    # ── Spread impact ─────────────────────────────────────────────────────────
    # From MT5 status or risk_advanced.json
    current_spread  = mt5.get("symbol_info", {}).get("spread") if mt5 else None
    last_spread_adv = _read_json(os.path.join(TRADES_DIR, "risk_advanced.json")).get("last_spread")
    spread_pts      = current_spread or last_spread_adv

    spread_history: list[float] = []
    for t in closed:
        sp = t.get("spread") or t.get("spread_pts")
        if sp:
            try:
                spread_history.append(float(sp))
            except Exception:
                pass

    avg_spread_pts    = round(mean(spread_history), 1) if spread_history else (
        float(spread_pts) if spread_pts else None
    )
    spread_cost_pct   = round(avg_spread_pts / 30000 * 100, 4) if avg_spread_pts else None
    spread_quality    = _spread_label(avg_spread_pts)

    # ── Execution decisions ───────────────────────────────────────────────────
    decisions    = exec_s.get("recent_decisions", [])
    n_decisions  = len(decisions)
    n_approved   = sum(1 for d in decisions if d.get("approved"))
    n_blocked    = n_decisions - n_approved
    block_rate   = round(n_blocked / n_decisions * 100, 1) if n_decisions else None

    # Blocked-by reason breakdown
    block_reasons: dict[str, int] = defaultdict(int)
    for d in decisions:
        if not d.get("approved"):
            reason = d.get("reason") or "unknown"
            block_reasons[reason] += 1

    # ── Execution quality score ───────────────────────────────────────────────
    quality_score = 100
    if avg_slippage and avg_slippage > 150:    quality_score -= 20
    elif avg_slippage and avg_slippage > 80:   quality_score -= 10
    if avg_spread_pts and avg_spread_pts > 40: quality_score -= 15
    elif avg_spread_pts and avg_spread_pts > 25: quality_score -= 7
    if block_rate and block_rate > 70:         quality_score -= 20
    elif block_rate and block_rate > 50:       quality_score -= 10
    quality_score = max(0, quality_score)
    quality_label = (
        "Excellent" if quality_score >= 85 else
        "Good"      if quality_score >= 70 else
        "Fair"      if quality_score >= 50 else
        "Poor"
    )

    # ── P&L by holding time bucket ────────────────────────────────────────────
    holding_buckets: dict[str, dict] = {
        "<30m":    {"trades": 0, "wins": 0, "pnl": 0.0},
        "30-120m": {"trades": 0, "wins": 0, "pnl": 0.0},
        "2-8h":    {"trades": 0, "wins": 0, "pnl": 0.0},
        ">8h":     {"trades": 0, "wins": 0, "pnl": 0.0},
    }
    for t in closed:
        hm = _holding_minutes(t)
        if hm is None:
            continue
        if hm < 30:         bucket = "<30m"
        elif hm < 120:      bucket = "30-120m"
        elif hm < 480:      bucket = "2-8h"
        else:               bucket = ">8h"
        holding_buckets[bucket]["trades"] += 1
        holding_buckets[bucket]["wins"]   += 1 if _is_win(t) else 0
        holding_buckets[bucket]["pnl"]    += _pnl(t)

    holding_analysis = [
        {
            "bucket":   bkt,
            "trades":   stats["trades"],
            "wins":     stats["wins"],
            "win_rate": round(stats["wins"] / stats["trades"] * 100, 1) if stats["trades"] else None,
            "pnl_usd":  round(stats["pnl"], 2),
        }
        for bkt, stats in holding_buckets.items()
    ]

    result = {
        "updated_at":      now.isoformat(),
        "quality_score":   quality_score,
        "quality_label":   quality_label,
        "total_trades":    len(closed),

        "latency": {
            "avg_holding_min": avg_holding,
            "min_holding_min": min_holding,
            "max_holding_min": max_holding,
            "std_holding_min": std_holding,
            "note": "Holding time used as execution latency proxy (MT5 timestamp precision required for exact latency)",
        },

        "slippage": {
            "avg_pct_of_atr": avg_slippage,
            "quality":        slippage_quality,
            "data_points":    len(slippage_data),
        },

        "spread": {
            "current_pts":   spread_pts,
            "avg_pts":       avg_spread_pts,
            "cost_pct":      spread_cost_pct,
            "quality":       spread_quality,
        },

        "execution_decisions": {
            "total":      n_decisions,
            "approved":   n_approved,
            "blocked":    n_blocked,
            "block_rate": block_rate,
            "block_reasons": dict(block_reasons),
        },

        "holding_analysis": holding_analysis,
    }

    _write_json(STATE_FILE, result)
    return result


def _slippage_label(avg: float | None) -> str:
    if avg is None:   return "No data"
    if avg < 50:      return "Excellent"
    if avg < 100:     return "Good"
    if avg < 150:     return "Acceptable"
    return "High — review entry precision"


def _spread_label(pts: float | None) -> str:
    if pts is None:   return "No data"
    if pts <= 15:     return "Tight — excellent"
    if pts <= 30:     return "Normal"
    if pts <= 50:     return "Wide — acceptable"
    return "Very wide — impacting profitability"


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_execution_analytics()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Execution quality: {data['quality_label']} ({data['quality_score']}/100)")
        print(f"Avg holding:       {data['latency']['avg_holding_min']} min")
        print(f"Slippage:          {data['slippage']['avg_pct_of_atr']}% of ATR — {data['slippage']['quality']}")
        print(f"Spread:            {data['spread']['avg_pts']} pts — {data['spread']['quality']}")
        print(f"Block rate:        {data['execution_decisions']['block_rate']}%")
