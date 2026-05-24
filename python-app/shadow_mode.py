"""
shadow_mode.py
──────────────
Shadow analysis mode — records hypothetical trades even when not executing.

Purpose:
  Every time the bot evaluates a signal (whether it trades or not), record a
  "shadow trade" with the hypothetical entry, SL, and TP. Then, on future cycles,
  check whether those hypothetical trades would have hit TP or SL. This builds a
  rich dataset of "what would have happened" for AI calibration.

Data flow:
  1. log_shadow_decision(...)  — called every time a signal is evaluated (BUY/SELL/NO TRADE)
  2. update_shadow_outcomes(current_price)  — called every cycle to close virtual positions
  3. get_shadow_stats()  — returns aggregated performance of shadow decisions

Output files:
  analytics/shadow_decisions.jsonl  — all shadow decisions (append-only)
  analytics/shadow_active.json      — currently open shadow trades
  analytics/shadow_stats.json       — aggregated win/loss/accuracy stats

The dataset is the primary input for the AI calibration module (calibration.py).
"""

import json
import os
from datetime import datetime, timezone
from typing import Any

from config import ANALYTICS_DIR

SHADOW_DECISIONS_FILE = os.path.join(ANALYTICS_DIR, "shadow_decisions.jsonl")
SHADOW_ACTIVE_FILE    = os.path.join(ANALYTICS_DIR, "shadow_active.json")
SHADOW_STATS_FILE     = os.path.join(ANALYTICS_DIR, "shadow_stats.json")

_MAX_ACTIVE_TRADES = 20  # don't accumulate more than this many open shadow trades


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch() -> float:
    return datetime.now(timezone.utc).timestamp()


def _ensure_analytics_dir() -> None:
    os.makedirs(ANALYTICS_DIR, exist_ok=True)


def _load_active() -> list:
    try:
        if os.path.isfile(SHADOW_ACTIVE_FILE):
            with open(SHADOW_ACTIVE_FILE, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return []


def _save_active(trades: list) -> None:
    _ensure_analytics_dir()
    tmp = SHADOW_ACTIVE_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(trades, f, indent=2, default=str)
        os.replace(tmp, SHADOW_ACTIVE_FILE)
    except Exception as e:
        print(f"[shadow_mode] save_active failed: {e}")


def _load_stats() -> dict:
    defaults = {
        "total":        0,
        "buy_signals":  0,
        "sell_signals": 0,
        "no_trade":     0,
        "virtual_tp":   0,
        "virtual_sl":   0,
        "virtual_open": 0,
        "virtual_win_rate": None,
        "exec_blocked": 0,
        "exec_blocked_tp": 0,
        "exec_blocked_sl": 0,
        "missed_wins":  0,
        "missed_losses": 0,
        "last_updated": None,
    }
    try:
        if os.path.isfile(SHADOW_STATS_FILE):
            with open(SHADOW_STATS_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            for k, v in defaults.items():
                saved.setdefault(k, v)
            return saved
    except Exception:
        pass
    return defaults


def _save_stats(stats: dict) -> None:
    _ensure_analytics_dir()
    tmp = SHADOW_STATS_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2, default=str)
        os.replace(tmp, SHADOW_STATS_FILE)
    except Exception as e:
        print(f"[shadow_mode] save_stats failed: {e}")


def log_shadow_decision(
    *,
    signal: str,
    price: float,
    sl: float | None = None,
    tp: float | None = None,
    setup_score: int | None = None,
    signal_score: int | None = None,
    exec_approved: bool | None = None,
    exec_reason: str | None = None,
    strategy: str | None = None,
    regime: str | None = None,
    volatility: str | None = None,
    session: str | None = None,
    atr: float | None = None,
    rsi_5m: float | None = None,
    spread_pts: float | None = None,
    adaptive_mode: str | None = None,
    was_traded: bool = False,
    rejection_reason: str | None = None,
    cycle_id: str | None = None,
) -> dict | None:
    """
    Record a shadow decision for AI calibration.

    For BUY/SELL signals with valid SL/TP, a virtual trade is opened and
    tracked in shadow_active.json until TP or SL is hit.

    Returns the shadow record, or None if no decision was recorded.
    """
    _ensure_analytics_dir()

    ts    = _now()
    epoch = _epoch()
    cid   = cycle_id or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    stats = _load_stats()
    stats["total"] += 1
    stats["last_updated"] = ts

    if signal == "BUY":
        stats["buy_signals"] += 1
    elif signal == "SELL":
        stats["sell_signals"] += 1
    else:
        stats["no_trade"] += 1

    if not exec_approved and signal in ("BUY", "SELL"):
        stats["exec_blocked"] += 1

    record: dict[str, Any] = {
        "ts":              ts,
        "ts_epoch":        epoch,
        "cycle_id":        cid,
        "signal":          signal,
        "price":           price,
        "sl":              sl,
        "tp":              tp,
        "setup_score":     setup_score,
        "signal_score":    signal_score,
        "exec_approved":   exec_approved,
        "exec_reason":     exec_reason,
        "strategy":        strategy,
        "regime":          regime,
        "volatility":      volatility,
        "session":         session,
        "atr":             atr,
        "rsi_5m":          rsi_5m,
        "spread_pts":      spread_pts,
        "adaptive_mode":   adaptive_mode,
        "was_traded":      was_traded,
        "rejection_reason": rejection_reason,
        # Virtual outcome (filled in by update_shadow_outcomes)
        "virtual_result":  None,
        "virtual_close_price": None,
        "virtual_closed_at":   None,
        "virtual_pnl_pts":     None,
    }

    # Append to decisions log
    try:
        with open(SHADOW_DECISIONS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    except Exception as e:
        print(f"[shadow_mode] append decisions failed: {e}")

    # Open a virtual trade if signal is BUY/SELL and we have SL/TP
    if signal in ("BUY", "SELL") and sl and tp and sl > 0 and tp > 0:
        active = _load_active()
        # Limit open virtual trades
        if len(active) < _MAX_ACTIVE_TRADES:
            virtual_trade: dict[str, Any] = {
                "cycle_id":    cid,
                "ts":          ts,
                "signal":      signal,
                "entry_price": price,
                "sl":          sl,
                "tp":          tp,
                "setup_score": setup_score,
                "exec_approved": exec_approved,
                "strategy":    strategy,
                "regime":      regime,
                "volatility":  volatility,
                "was_traded":  was_traded,
            }
            active.append(virtual_trade)
            _save_active(active)

    _save_stats(stats)
    return record


def update_shadow_outcomes(current_price: float) -> list[dict]:
    """
    Check all open virtual trades against current_price.

    Closes any that have hit TP or SL. Returns list of newly closed trades.
    Should be called at the start of every cycle.
    """
    _ensure_analytics_dir()
    active   = _load_active()
    stats    = _load_stats()
    closed   = []
    still_open = []

    for trade in active:
        signal  = trade.get("signal")
        entry   = float(trade.get("entry_price", 0))
        sl      = float(trade.get("sl", 0))
        tp      = float(trade.get("tp", 0))

        hit_tp = hit_sl = False
        if signal == "BUY":
            hit_tp = current_price >= tp
            hit_sl = current_price <= sl
        elif signal == "SELL":
            hit_tp = current_price <= tp
            hit_sl = current_price >= sl

        if hit_tp or hit_sl:
            close_px = tp if hit_tp else sl
            pnl_pts  = round(
                (close_px - entry) if signal == "BUY" else (entry - close_px), 2
            )
            result   = "TP" if hit_tp else "SL"

            trade["virtual_result"]      = result
            trade["virtual_close_price"] = close_px
            trade["virtual_closed_at"]   = _now()
            trade["virtual_pnl_pts"]     = pnl_pts
            closed.append(trade)

            if result == "TP":
                stats["virtual_tp"] += 1
                if not trade.get("was_traded"):
                    stats["missed_wins"] += 1
                if not trade.get("exec_approved"):
                    stats["exec_blocked_tp"] += 1
            else:
                stats["virtual_sl"] += 1
                if not trade.get("was_traded"):
                    stats["missed_losses"] += 1
                if not trade.get("exec_approved"):
                    stats["exec_blocked_sl"] += 1
        else:
            still_open.append(trade)

    if closed:
        stats["virtual_open"] = len(still_open)
        total_decided = stats["virtual_tp"] + stats["virtual_sl"]
        stats["virtual_win_rate"] = (
            round(stats["virtual_tp"] / total_decided * 100, 1)
            if total_decided > 0 else None
        )
        stats["last_updated"] = _now()
        _save_active(still_open)
        _save_stats(stats)

        # Append closed trades back to decisions file (with outcome)
        for t in closed:
            try:
                with open(SHADOW_DECISIONS_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps({**t, "_type": "outcome"}, default=str) + "\n")
            except Exception:
                pass

    return closed


def get_shadow_stats() -> dict:
    """Return aggregated shadow analysis statistics."""
    stats = _load_stats()
    active = _load_active()
    stats["virtual_open"] = len(active)
    return stats


def get_active_shadow_trades() -> list:
    """Return currently open virtual trades."""
    return _load_active()
