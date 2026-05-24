"""
execution_control.py
────────────────────
Trade execution gating system for the XAUUSD bot.

Uses the trade quality score (0-100) together with current market conditions
and recent performance history to decide whether a potential trade setup should
be approved or blocked before it reaches the paper trading engine.

Priority tiers (based on the quality score):
  High Priority   — score >= SCORE_HIGH_THRESHOLD (70+)  ideal conditions
  Medium Priority — score >= SCORE_MEDIUM_THRESHOLD (40-69)  acceptable
  Low Priority    — score < SCORE_MEDIUM_THRESHOLD (< 40)  avoid trading

Blocking rules (evaluated in order, first match wins):
  1. Low Quality setup           → always blocked (configurable)
  2. High volatility             → need score >= EXEC_HIGH_VOL_MIN_SCORE
  3. Ranging / sideways market   → need score >= EXEC_RANGING_MIN_SCORE
  4. Active losing streak        → need score >= EXEC_LOSS_STREAK_MIN_SCORE

State file: trades/execution_state.json
  Persists today's approved/blocked counts, priority tallies, and the most
  recent EXEC_MAX_RECENT_DECISIONS decisions for the live dashboard.

Usage:
    from execution_control import (
        evaluate_execution, load_exec_state, record_decision, exec_telegram_line
    )

    decision = evaluate_execution(
        signal="BUY", score=55, grade="Medium Quality",
        volatility="High", regime="Ranging", consecutive_losses=1,
    )
    if decision["approved"]:
        open_new_trade(...)
    else:
        send_message(f"🚫 Blocked: {decision['reason']}")

    record_decision(decision)   # updates + saves execution_state.json
"""

import json
import os
from datetime import datetime, timezone

from config import (
    SCORE_HIGH_THRESHOLD,
    SCORE_MEDIUM_THRESHOLD,
    EXEC_BLOCK_LOW_QUALITY,
    EXEC_HIGH_VOL_MIN_SCORE,
    EXEC_RANGING_MIN_SCORE,
    EXEC_LOSS_STREAK_TRIGGER,
    EXEC_LOSS_STREAK_MIN_SCORE,
    EXEC_MAX_RECENT_DECISIONS,
    EXEC_STATE_FILE,
)


# ── Priority labels ────────────────────────────────────────────────────────────

PRIORITY_HIGH   = "High"
PRIORITY_MEDIUM = "Medium"
PRIORITY_LOW    = "Low"


def _classify_priority(score: int) -> str:
    """Map a quality score to a trade priority tier."""
    if score >= SCORE_HIGH_THRESHOLD:
        return PRIORITY_HIGH
    if score >= SCORE_MEDIUM_THRESHOLD:
        return PRIORITY_MEDIUM
    return PRIORITY_LOW


# ── Evaluation ────────────────────────────────────────────────────────────────

def evaluate_execution(
    signal: str,
    score: int,
    grade: str,
    volatility: str,
    regime: str,
    consecutive_losses: int,
) -> dict:
    """
    Decide whether a trade setup should be approved or blocked.

    Parameters
    ----------
    signal             : "BUY", "SELL", or "NO TRADE"
    score              : quality score 0-100
    grade              : "High Quality", "Medium Quality", or "Low Quality"
    volatility         : "High", "Normal", or "Low"  (from detect_regime)
    regime             : "Trending Up", "Trending Down", or "Ranging"
    consecutive_losses : current losing streak count (from risk_state)

    Returns a dict with keys:
        approved  bool         True = open the trade
        priority  str          "High" | "Medium" | "Low"
        reason    str | None   block reason; None when approved
        signal    str          echoed back for convenience
        score     int
        grade     str
        timestamp str
    """
    priority = _classify_priority(score)

    # NO TRADE signals are never blocked — nothing to execute
    if signal == "NO TRADE":
        return _make_result(True, priority, None, signal, score, grade)

    # ── Rule 1: Low Priority always blocked ─────────────────────────────────
    if EXEC_BLOCK_LOW_QUALITY and priority == PRIORITY_LOW:
        return _make_result(
            False, priority,
            f"Low Priority setup blocked (score {score}/100, minimum {SCORE_MEDIUM_THRESHOLD})",
            signal, score, grade,
        )

    # ── Rule 2: High volatility requires a stronger setup ───────────────────
    if volatility == "High" and score < EXEC_HIGH_VOL_MIN_SCORE:
        return _make_result(
            False, priority,
            (
                f"Score {score}/100 too low during high volatility "
                f"(minimum {EXEC_HIGH_VOL_MIN_SCORE} required)"
            ),
            signal, score, grade,
        )

    # ── Rule 3: Ranging market needs a cleaner setup ────────────────────────
    if regime == "Ranging" and score < EXEC_RANGING_MIN_SCORE:
        return _make_result(
            False, priority,
            (
                f"Score {score}/100 too low for ranging market "
                f"(minimum {EXEC_RANGING_MIN_SCORE} required)"
            ),
            signal, score, grade,
        )

    # ── Rule 4: Raise the bar after a losing streak ──────────────────────────
    if consecutive_losses >= EXEC_LOSS_STREAK_TRIGGER and score < EXEC_LOSS_STREAK_MIN_SCORE:
        return _make_result(
            False, priority,
            (
                f"Score {score}/100 below streak threshold "
                f"(minimum {EXEC_LOSS_STREAK_MIN_SCORE} after "
                f"{consecutive_losses} consecutive losses)"
            ),
            signal, score, grade,
        )

    # All checks passed — approved
    return _make_result(True, priority, None, signal, score, grade)


def _make_result(
    approved: bool,
    priority: str,
    reason: str | None,
    signal: str,
    score: int,
    grade: str,
) -> dict:
    """Build a standardised evaluation result dict."""
    return {
        "approved":  approved,
        "priority":  priority,
        "reason":    reason,
        "signal":    signal,
        "score":     score,
        "grade":     grade,
        "timestamp": _now_utc(),
    }


# ── State persistence ──────────────────────────────────────────────────────────

def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _fresh_state() -> dict:
    """Return an empty execution state for a new day."""
    return {
        "date":             _today_utc(),
        "status":           "active",
        "today_approved":   0,
        "today_blocked":    0,
        "total_approved":   0,
        "total_blocked":    0,
        "by_priority":      {PRIORITY_HIGH: 0, PRIORITY_MEDIUM: 0, PRIORITY_LOW: 0},
        "by_block_reason":  {},
        "recent_decisions": [],
        "last_updated":     "",
    }


def load_exec_state() -> dict:
    """
    Load execution state from disk.
    Resets daily counters automatically when the UTC date rolls over.
    """
    if not os.path.isfile(EXEC_STATE_FILE):
        return _fresh_state()

    with open(EXEC_STATE_FILE) as f:
        state = json.load(f)

    # New day — reset today's counters but carry totals forward
    if state.get("date") != _today_utc():
        fresh = _fresh_state()
        fresh["total_approved"]   = state.get("total_approved",   0)
        fresh["total_blocked"]    = state.get("total_blocked",    0)
        fresh["by_priority"]      = state.get("by_priority",      {PRIORITY_HIGH: 0, PRIORITY_MEDIUM: 0, PRIORITY_LOW: 0})
        fresh["by_block_reason"]  = state.get("by_block_reason",  {})
        fresh["recent_decisions"] = state.get("recent_decisions", [])
        return fresh

    return state


def save_exec_state(state: dict) -> None:
    """Write execution state to disk."""
    with open(EXEC_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def record_decision(decision: dict) -> None:
    """
    Persist an evaluation decision into execution_state.json.

    Only BUY / SELL signals are counted — NO TRADE cycles are skipped
    because there was nothing to approve or block.
    """
    if decision["signal"] == "NO TRADE":
        return

    state = load_exec_state()

    # Update approved / blocked totals
    if decision["approved"]:
        state["today_approved"] += 1
        state["total_approved"] += 1
        state["status"] = "active"
    else:
        state["today_blocked"] += 1
        state["total_blocked"]  += 1
        # Update block-reason histogram
        key = _reason_key(decision.get("reason") or "Unknown")
        state["by_block_reason"][key] = state["by_block_reason"].get(key, 0) + 1
        # Set a friendly status string
        state["status"] = _infer_status(decision.get("reason", ""))

    # Update priority tally (all evaluated BUY/SELL signals)
    p = decision["priority"]
    by_p = state.setdefault("by_priority", {PRIORITY_HIGH: 0, PRIORITY_MEDIUM: 0, PRIORITY_LOW: 0})
    by_p[p] = by_p.get(p, 0) + 1

    # Append to ring buffer
    state["recent_decisions"].append({
        "timestamp": decision["timestamp"],
        "signal":    decision["signal"],
        "score":     decision["score"],
        "priority":  decision["priority"],
        "approved":  decision["approved"],
        "reason":    decision["reason"],
    })
    state["recent_decisions"] = state["recent_decisions"][-EXEC_MAX_RECENT_DECISIONS:]

    state["last_updated"] = decision["timestamp"]
    save_exec_state(state)


def _reason_key(reason: str) -> str:
    """Shorten a block reason string to a compact histogram key."""
    r = reason.lower()
    if "low priority" in r:
        return "Low Priority"
    if "volatility" in r:
        return "High Volatility"
    if "ranging" in r:
        return "Ranging Market"
    if "streak" in r or "consecutive" in r:
        return "Losing Streak"
    return reason[:50]


def _infer_status(reason: str) -> str:
    """Map a block reason to a machine-readable status string."""
    r = reason.lower()
    if "volatility" in r:
        return "paused_volatility"
    if "ranging" in r:
        return "paused_regime"
    if "streak" in r or "consecutive" in r:
        return "paused_streak"
    if "low priority" in r:
        return "paused_quality"
    return "paused"


# ── Telegram formatting ────────────────────────────────────────────────────────

def exec_telegram_line(decision: dict) -> str:
    """
    Return a compact single-line string for inclusion in Telegram alerts.

    Examples:
        🟢 Priority: High  ✅ Execution Approved
        🟡 Priority: Medium  🚫 Blocked — Score 52/100 too low for ranging market
    """
    p = decision["priority"]
    icon = "🟢" if p == PRIORITY_HIGH else ("🟡" if p == PRIORITY_MEDIUM else "🔴")

    if decision["approved"]:
        return f"{icon} Priority: {p}  ✅ Execution Approved"
    return f"{icon} Priority: {p}  🚫 Blocked — {decision['reason']}"


# ── Quick self-test ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Execution Control Self-Test ===\n")

    cases = [
        dict(signal="BUY",  score=80, grade="High Quality",   volatility="Normal",  regime="Trending Up",   consecutive_losses=0),
        dict(signal="SELL", score=55, grade="Medium Quality",  volatility="High",    regime="Trending Down", consecutive_losses=0),
        dict(signal="BUY",  score=45, grade="Medium Quality",  volatility="Normal",  regime="Ranging",       consecutive_losses=0),
        dict(signal="SELL", score=60, grade="Medium Quality",  volatility="Normal",  regime="Trending Down", consecutive_losses=3),
        dict(signal="BUY",  score=30, grade="Low Quality",    volatility="Normal",  regime="Ranging",       consecutive_losses=0),
        dict(signal="NO TRADE", score=20, grade="Low Quality", volatility="High",   regime="Ranging",       consecutive_losses=5),
    ]

    for c in cases:
        d = evaluate_execution(**c)
        line = exec_telegram_line(d)
        status = "✅ APPROVED" if d["approved"] else "🚫 BLOCKED"
        print(f"Signal={c['signal']:8s}  Score={c['score']:3d}  {status}")
        print(f"  {line}")
        print()
