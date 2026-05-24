"""
cooldown_manager.py
───────────────────
Trade cooldown and overtrading protection system.

Automatically pauses new trade entries when ANY of the following conditions
is met:

  1. Consecutive losses  — too many global losses in a row (across all strategies)
  2. Trade frequency     — too many trades opened in a rolling time window
  3. Extreme volatility  — market ATR ratio spikes above a safe threshold

State is saved to trades/cooldown_state.json so it survives bot restarts.
All thresholds are defined in config.py (section 16).

Typical usage in paper_trading.py
──────────────────────────────────
  cooldown_state = cooldown_manager.load_state()

  # After computing ATR / regime:
  cooldown_manager.check_volatility_cooldown(cooldown_state, atr_ratio=...)

  # After a trade closes:
  cooldown_manager.record_trade_closed(cooldown_state, result="WIN")

  # Before opening a new trade:
  if cooldown_manager.is_in_cooldown(cooldown_state):
      # skip — bot is paused

  # After opening a new trade:
  cooldown_manager.record_trade_opened(cooldown_state, timestamp=timestamp)
  cooldown_manager.check_frequency_cooldown(cooldown_state)

  cooldown_manager.save_state(cooldown_state)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone, timedelta
from typing import Any

from config import (
    COOLDOWN_STATE_FILE,
    COOLDOWN_CONSECUTIVE_LOSSES,
    COOLDOWN_CONSECUTIVE_DURATION,
    COOLDOWN_MAX_TRADES_PER_WINDOW,
    COOLDOWN_FREQUENCY_WINDOW_MIN,
    COOLDOWN_FREQUENCY_DURATION,
    COOLDOWN_VOLATILITY_ATR_RATIO,
    COOLDOWN_VOLATILITY_BASE_MIN,
    COOLDOWN_WARN_TRADES,
    COOLDOWN_TELEGRAM_ALERTS,
    COOLDOWN_FAKEOUT_DURATION,
    COOLDOWN_FAKEOUT_ENABLE,
    COOLDOWN_SPREAD_RATIO_TRIGGER,
    COOLDOWN_SPREAD_DURATION,
    COOLDOWN_SPREAD_ENABLE,
    MAX_SPREAD_POINTS,
)


# ── State management ─────────────────────────────────────────────────────────

def _empty_state() -> dict[str, Any]:
    """Return a fresh cooldown state — used when no state file exists yet."""
    return {
        # ── Active cooldown ───────────────────────────────────────────────
        "active":             False,
        "reason":             None,   # Human-readable description of why
        "reason_type":        None,
        # "consecutive_losses" | "trade_frequency" | "extreme_volatility"
        # "fakeout_detected"   | "spread_anomaly"
        "activated_at":       None,   # UTC timestamp string
        "expires_at":         None,   # UTC timestamp string
        "duration_minutes":   0,

        # ── Trade frequency tracking ──────────────────────────────────────
        # Stores the UTC timestamp of every trade opened inside the current
        # rolling window. Old entries are pruned automatically.
        "trade_timestamps":   [],

        # ── Consecutive losses (global, across all strategies) ────────────
        "consecutive_losses": 0,

        # ── Volatility snapshot ───────────────────────────────────────────
        "current_atr_ratio":  None,

        # ── Spread snapshot ───────────────────────────────────────────────
        "current_spread_pts": None,

        # ── Fakeout tracking ──────────────────────────────────────────────
        "fakeout_count_today": 0,

        # ── Lifetime statistics ───────────────────────────────────────────
        "total_cooldowns":    0,
        "history":            [],     # Last 10 completed cooldown entries

        # ── Alert deduplication ───────────────────────────────────────────
        "warning_sent":       False,  # Overtrading warning already sent this window

        "last_updated":       None,
    }


def load_state() -> dict[str, Any]:
    """Load cooldown state from disk, returning a fresh state if none exists."""
    if not os.path.isfile(COOLDOWN_STATE_FILE):
        return _empty_state()
    try:
        with open(COOLDOWN_STATE_FILE) as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return _empty_state()

    # Back-fill any new keys added in later versions
    for key, val in _empty_state().items():
        state.setdefault(key, val)
    return state


def save_state(state: dict[str, Any]) -> None:
    """Persist cooldown state to disk."""
    state["last_updated"] = _now_str()
    os.makedirs(os.path.dirname(COOLDOWN_STATE_FILE) or ".", exist_ok=True)
    with open(COOLDOWN_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _now_str() -> str:
    """Current UTC time as a consistent timestamp string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _parse_dt(s: str | None) -> datetime | None:
    """Parse a stored UTC timestamp string back into a timezone-aware datetime."""
    if not s:
        return None
    try:
        # Strip the trailing " UTC" then parse
        return datetime.strptime(s.rstrip(" UTC"), "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _minutes_remaining(state: dict[str, Any]) -> float:
    """Minutes left on the active cooldown, or 0.0 if none / expired."""
    expires = _parse_dt(state.get("expires_at"))
    if expires is None:
        return 0.0
    delta = (expires - datetime.now(timezone.utc)).total_seconds() / 60.0
    return max(0.0, delta)


def _prune_frequency_window(state: dict[str, Any]) -> None:
    """Remove trade timestamps that are outside the rolling window."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=COOLDOWN_FREQUENCY_WINDOW_MIN)
    state["trade_timestamps"] = [
        ts for ts in state.get("trade_timestamps", [])
        if (_parse_dt(ts) or datetime.min.replace(tzinfo=timezone.utc)) > cutoff
    ]


def _trades_in_window(state: dict[str, Any]) -> int:
    """Number of trades opened inside the current rolling time window."""
    _prune_frequency_window(state)
    return len(state.get("trade_timestamps", []))


# ── Activation & expiry ───────────────────────────────────────────────────────

def _activate(
    state: dict[str, Any],
    reason_type: str,
    reason: str,
    duration_minutes: int,
) -> None:
    """
    Activate a cooldown.

    If a cooldown is already active, it is only replaced when the new
    duration is longer than the remaining time (stronger condition wins).
    """
    if state.get("active"):
        remaining = _minutes_remaining(state)
        if duration_minutes <= remaining:
            return  # existing cooldown is already longer

    now     = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=duration_minutes)

    state["active"]           = True
    state["reason"]           = reason
    state["reason_type"]      = reason_type
    state["activated_at"]     = now.strftime("%Y-%m-%d %H:%M:%S UTC")
    state["expires_at"]       = expires.strftime("%Y-%m-%d %H:%M:%S UTC")
    state["duration_minutes"] = duration_minutes
    state["total_cooldowns"]  = state.get("total_cooldowns", 0) + 1
    state["warning_sent"]     = False  # reset so warnings can fire next window


def _expire_if_due(state: dict[str, Any]) -> bool:
    """
    Deactivate the cooldown if its timer has passed.

    Returns True when a cooldown has just expired so the caller can send
    a "trading resumed" Telegram alert.
    """
    if not state.get("active"):
        return False
    if _minutes_remaining(state) > 0:
        return False

    # Archive to history before clearing
    history_entry = {
        "activated_at":     state.get("activated_at"),
        "reason_type":      state.get("reason_type"),
        "reason":           state.get("reason"),
        "duration_minutes": state.get("duration_minutes"),
        "expired_at":       _now_str(),
    }
    history = state.get("history", [])
    history.append(history_entry)
    state["history"] = history[-10:]   # keep only the last 10

    # Clear active state
    state["active"]           = False
    state["reason"]           = None
    state["reason_type"]      = None
    state["activated_at"]     = None
    state["expires_at"]       = None
    state["duration_minutes"] = 0

    return True


# ── Telegram alerts ───────────────────────────────────────────────────────────

def _send_alert(kind: str, state: dict[str, Any], extra: str = "") -> None:
    """
    Send a Telegram notification for a cooldown event.

    kind: "activated" | "expired" | "warning"
    Never raises — a Telegram failure should not crash the trading bot.
    """
    if not COOLDOWN_TELEGRAM_ALERTS:
        return
    try:
        from telegram_bot import send_message  # imported lazily to avoid circular deps

        if kind == "activated":
            rtype = state.get("reason_type", "")
            headers = {
                "consecutive_losses": "🛑 Trade Cooldown — Consecutive Losses",
                "trade_frequency":    "🛑 Trade Cooldown — Overtrading Detected",
                "extreme_volatility": "🛑 Trade Cooldown — Extreme Volatility",
            }
            header = headers.get(rtype, "🛑 Trade Cooldown Activated")
            dur    = state.get("duration_minutes", 0)
            body   = (
                f"📋 Reason:   {state.get('reason', '—')}\n"
                f"⏳ Duration: {dur} minutes\n"
                f"🔓 Resumes:  {state.get('expires_at', '—')}"
            )
            if extra:
                body += f"\n{extra}"
            send_message(f"{header}\n\n{body}\n\n⏰ {_now_str()}")

        elif kind == "expired":
            total = state.get("total_cooldowns", 0)
            send_message(
                f"✅ Trade Cooldown Ended — Bot Resuming\n\n"
                f"📊 Total cooldowns this session: {total}\n"
                f"🔓 New trades are now allowed.\n\n"
                f"⏰ {_now_str()}"
            )

        elif kind == "warning":
            trades = _trades_in_window(state)
            send_message(
                f"⚠️ Overtrading Warning — Approaching Limit\n\n"
                f"📊 Trades in last {COOLDOWN_FREQUENCY_WINDOW_MIN} min: "
                f"{trades}/{COOLDOWN_MAX_TRADES_PER_WINDOW}\n"
                f"🚨 One more trade will trigger a {COOLDOWN_FREQUENCY_DURATION}-minute cooldown.\n\n"
                f"⏰ {_now_str()}"
            )
    except Exception:
        pass  # Never let a Telegram error crash the trading bot


# ── Public API ────────────────────────────────────────────────────────────────

def is_in_cooldown(state: dict[str, Any]) -> bool:
    """
    Return True when trading is currently paused.

    Also handles expiry as a side-effect: if the timer has passed this call
    will deactivate the cooldown and send a "trading resumed" Telegram alert.

    Call this before attempting to open any new trade.
    """
    just_expired = _expire_if_due(state)
    if just_expired:
        _send_alert("expired", state)
    return bool(state.get("active", False))


def get_status(state: dict[str, Any]) -> dict[str, Any]:
    """
    Return a full dashboard-ready snapshot of the current cooldown state.

    Triggers expiry checking as a side-effect (same as is_in_cooldown).
    """
    is_in_cooldown(state)   # handle expiry

    mins_left   = _minutes_remaining(state) if state.get("active") else None
    trades_in_w = _trades_in_window(state)

    return {
        "active":                bool(state.get("active", False)),
        "reason":                state.get("reason"),
        "reason_type":           state.get("reason_type"),
        "activated_at":          state.get("activated_at"),
        "expires_at":            state.get("expires_at"),
        "duration_minutes":      state.get("duration_minutes", 0),
        "minutes_remaining":     round(mins_left, 1) if mins_left is not None else None,
        "trades_in_window":      trades_in_w,
        "window_duration_min":   COOLDOWN_FREQUENCY_WINDOW_MIN,
        "max_trades_per_window": COOLDOWN_MAX_TRADES_PER_WINDOW,
        "consecutive_losses":    state.get("consecutive_losses", 0),
        "current_atr_ratio":     state.get("current_atr_ratio"),
        "total_cooldowns":       state.get("total_cooldowns", 0),
        "history":               state.get("history", []),
        "last_updated":          state.get("last_updated"),
    }


def record_trade_opened(state: dict[str, Any], timestamp: str | None = None) -> None:
    """
    Call this immediately after a new trade is successfully opened.

    Appends the timestamp to the rolling frequency window and sends an
    overtrading warning when approaching the per-window limit.
    """
    ts         = timestamp or _now_str()
    timestamps = state.get("trade_timestamps", [])
    timestamps.append(ts)
    state["trade_timestamps"] = timestamps
    _prune_frequency_window(state)

    # Warn when one trade away from the frequency limit
    trades = _trades_in_window(state)
    if (
        trades >= COOLDOWN_WARN_TRADES
        and trades < COOLDOWN_MAX_TRADES_PER_WINDOW
        and not state.get("warning_sent", False)
    ):
        _send_alert("warning", state)
        state["warning_sent"] = True


def record_trade_closed(state: dict[str, Any], result: str) -> None:
    """
    Call this when a paper trade closes (WIN or LOSS).

    Updates the global consecutive-loss counter and triggers a cooldown
    when the threshold defined in config is crossed.

    `result` should be "WIN" or "LOSS" (paper_trading.py convention).
    """
    if result == "WIN":
        # A win resets the losing streak
        state["consecutive_losses"] = 0
        state["warning_sent"]       = False
    else:
        state["consecutive_losses"] = state.get("consecutive_losses", 0) + 1

    consec = state.get("consecutive_losses", 0)
    if consec >= COOLDOWN_CONSECUTIVE_LOSSES and not state.get("active"):
        reason = (
            f"{consec} consecutive loss{'es' if consec != 1 else ''} "
            f"(limit: {COOLDOWN_CONSECUTIVE_LOSSES})"
        )
        _activate(
            state,
            reason_type="consecutive_losses",
            reason=reason,
            duration_minutes=COOLDOWN_CONSECUTIVE_DURATION,
        )
        _send_alert("activated", state, extra=f"📉 Global consecutive losses: {consec}")


def check_frequency_cooldown(state: dict[str, Any]) -> None:
    """
    Check whether the trade-frequency limit has been breached and activate a
    cooldown if so.

    Call this AFTER record_trade_opened() when you want to gate the *next*
    potential trade (the one after the one just opened).
    """
    trades = _trades_in_window(state)
    if trades >= COOLDOWN_MAX_TRADES_PER_WINDOW and not state.get("active"):
        reason = (
            f"{trades} trades in the last {COOLDOWN_FREQUENCY_WINDOW_MIN} minutes "
            f"(limit: {COOLDOWN_MAX_TRADES_PER_WINDOW})"
        )
        _activate(
            state,
            reason_type="trade_frequency",
            reason=reason,
            duration_minutes=COOLDOWN_FREQUENCY_DURATION,
        )
        _send_alert(
            "activated", state,
            extra=f"📊 Trades in window: {trades}/{COOLDOWN_MAX_TRADES_PER_WINDOW}",
        )
        state["warning_sent"] = True  # suppress a redundant overtrading warning


def check_volatility_cooldown(
    state: dict[str, Any],
    atr_ratio: float,
) -> None:
    """
    Check whether the market is in extreme volatility and activate a cooldown.

    `atr_ratio` is the value produced by regime.py (1.0 = baseline ATR,
    2.0 = double, etc.). A ratio above COOLDOWN_VOLATILITY_ATR_RATIO triggers
    the cooldown. Duration scales linearly with severity so a particularly
    wild market gets a longer pause.

    Safe to call every cycle — it only activates when conditions are extreme.
    """
    state["current_atr_ratio"] = round(atr_ratio, 3)

    if atr_ratio < COOLDOWN_VOLATILITY_ATR_RATIO:
        return  # normal volatility — no action needed

    # Adaptive duration: scale with how far above the threshold we are
    ratio_excess  = atr_ratio / COOLDOWN_VOLATILITY_ATR_RATIO
    duration      = round(COOLDOWN_VOLATILITY_BASE_MIN * ratio_excess)
    duration      = max(COOLDOWN_VOLATILITY_BASE_MIN, min(duration, 240))  # cap at 4 hours

    if state.get("active"):
        # Only extend if the new duration is longer
        if duration <= _minutes_remaining(state):
            return

    reason = (
        f"ATR ratio {atr_ratio:.2f}× baseline exceeds {COOLDOWN_VOLATILITY_ATR_RATIO}× threshold "
        f"(extreme volatility)"
    )
    _activate(
        state,
        reason_type="extreme_volatility",
        reason=reason,
        duration_minutes=duration,
    )
    _send_alert(
        "activated", state,
        extra=(
            f"📊 ATR ratio: {atr_ratio:.2f}×  (threshold: {COOLDOWN_VOLATILITY_ATR_RATIO}×)\n"
            f"⏳ Adaptive pause: {duration} minutes"
        ),
    )


def check_fakeout_cooldown(
    state: dict[str, Any],
    fakeout_detected: bool,
) -> None:
    """
    Activate a cooldown when a fake breakout is detected.

    A "fake breakout" is identified by signal_filter.py when a breakout_momentum
    signal fails the FAKEOUT_PROTECT candle confirmation check. This function
    should be called when that filter blocks a trade with fakeout as the reason.

    Safe to call every cycle even when fakeout_detected=False — it only acts
    when a fakeout is explicitly confirmed.
    """
    if not COOLDOWN_FAKEOUT_ENABLE or not fakeout_detected:
        return

    # Increment today's fakeout counter
    state["fakeout_count_today"] = state.get("fakeout_count_today", 0) + 1
    count = state["fakeout_count_today"]

    if state.get("active") and state.get("reason_type") == "fakeout_detected":
        # A fakeout cooldown is already active — extend it slightly
        remaining = _minutes_remaining(state)
        if COOLDOWN_FAKEOUT_DURATION <= remaining:
            return  # Still have enough time

    reason = (
        f"Fake breakout confirmado — pausando señales breakout "
        f"({count} fakeout(s) hoy)"
    )
    _activate(
        state,
        reason_type="fakeout_detected",
        reason=reason,
        duration_minutes=COOLDOWN_FAKEOUT_DURATION,
    )
    if COOLDOWN_TELEGRAM_ALERTS:
        try:
            from telegram_bot import send_message
            send_message(
                f"🔴 Cooldown — Fake Breakout Detectado\n\n"
                f"📋 Razón:    {reason}\n"
                f"⏳ Duración: {COOLDOWN_FAKEOUT_DURATION} min\n"
                f"📊 Fakeouts hoy: {count}\n\n"
                f"⏰ {_now_str()}"
            )
        except Exception:
            pass


def check_spread_cooldown(
    state: dict[str, Any],
    spread_points: float | None,
) -> None:
    """
    Activate a cooldown when the broker spread is abnormally wide.

    Spread anomalies occur during news events, rollover, or low liquidity.
    Trading with a very wide spread significantly degrades trade quality because
    SL and TP distances are effectively reduced.

    Args:
        spread_points: Current spread in points. None = spread data not available.
    """
    if not COOLDOWN_SPREAD_ENABLE or spread_points is None:
        return

    state["current_spread_pts"] = round(spread_points, 1)

    # Only fire if there's a configured baseline to compare against
    baseline = MAX_SPREAD_POINTS
    if baseline <= 0:
        return  # Spread filter disabled in config

    ratio = spread_points / baseline
    if ratio < COOLDOWN_SPREAD_RATIO_TRIGGER:
        return  # Spread within acceptable bounds

    if state.get("active"):
        remaining = _minutes_remaining(state)
        if COOLDOWN_SPREAD_DURATION <= remaining:
            return  # Existing cooldown is longer

    reason = (
        f"Spread anormal: {spread_points:.1f} pts "
        f"({ratio:.1f}× baseline {baseline} pts)"
    )
    _activate(
        state,
        reason_type="spread_anomaly",
        reason=reason,
        duration_minutes=COOLDOWN_SPREAD_DURATION,
    )
    if COOLDOWN_TELEGRAM_ALERTS:
        try:
            from telegram_bot import send_message
            send_message(
                f"⚠️ Cooldown — Spread Anormal\n\n"
                f"📋 Razón:    {reason}\n"
                f"⏳ Duración: {COOLDOWN_SPREAD_DURATION} min\n\n"
                f"⏰ {_now_str()}"
            )
        except Exception:
            pass


def cooldown_telegram_line(state: dict[str, Any]) -> str:
    """
    Return a single-line status string for inclusion in Telegram cycle alerts.

    Examples:
      "🛑 Cooldown:  consecutive losses — 42 min remaining"
      "✅ Cooldown:  inactive"
    """
    if not state.get("active"):
        return "✅ Cooldown:  inactive"

    mins   = _minutes_remaining(state)
    rtype  = state.get("reason_type", "")
    labels = {
        "consecutive_losses": "consecutive losses",
        "trade_frequency":    "overtrading",
        "extreme_volatility": "extreme volatility",
        "fakeout_detected":   "fake breakout",
        "spread_anomaly":     "spread anomaly",
    }
    label = labels.get(rtype, rtype)
    return f"🛑 Cooldown:  {label} — {mins:.0f} min remaining"
