"""
advanced_risk.py
────────────────
Advanced risk management layer for the XAUUSD bot.

Features
────────
  1. Daily Loss Limit   — absolute USD cap; activates SAFE MODE when breached
  2. Consecutive Loss Cooldown — timed pause after N losses, auto-resumes
  3. Spread Filter      — blocks new trades when spread > configured limit
  4. Session Protection — blocks trading on weekends, rollover, low-liquidity

Config priority (highest → lowest):
  trades/risk_config.json  ←  written by the dashboard settings panel
  config.py defaults       ←  hardcoded fallbacks

State file: trades/risk_advanced.json
  Updated every time evaluate() is called (once per bot cycle).

Integration point:
  risk_engine.check_protection() calls evaluate() automatically,
  so no changes to paper_trading.py are needed.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone, timedelta
from typing import Optional

from config import (
    TRADES_DIR,
    RISK_ADVANCED_FILE,
    RISK_CONFIG_FILE,
    DAILY_LOSS_LIMIT_USD,
    CONSECUTIVE_LOSS_COOLDOWN_MINUTES,
    MAX_SPREAD_POINTS,
    SESSION_PROTECT_ENABLE,
    ROLLOVER_PROTECT_ENABLE,
    ROLLOVER_HOUR_UTC,
    ROLLOVER_WINDOW_MINUTES,
    MAX_DAILY_DRAWDOWN_PCT,
    MAX_CONSECUTIVE_LOSSES,
    LONDON_OPEN, LONDON_CLOSE,
    NY_OPEN, NY_CLOSE,
)

MT5_BRIDGE_FILE = os.path.join(TRADES_DIR, "mt5_bridge.json")


# ── Config loading (dashboard-editable at runtime) ────────────────────────────

def load_risk_config() -> dict:
    """
    Return the effective risk config.
    dashboard writes → trades/risk_config.json  (highest priority)
    fallback          → config.py constants
    """
    defaults = {
        "daily_loss_limit_usd":            DAILY_LOSS_LIMIT_USD,
        "consecutive_loss_cooldown_minutes": CONSECUTIVE_LOSS_COOLDOWN_MINUTES,
        "max_spread_points":               MAX_SPREAD_POINTS,
        "session_protect_enable":          SESSION_PROTECT_ENABLE,
        "rollover_protect_enable":         ROLLOVER_PROTECT_ENABLE,
        "rollover_hour_utc":               ROLLOVER_HOUR_UTC,
        "rollover_window_minutes":         ROLLOVER_WINDOW_MINUTES,
        "max_consecutive_losses":          MAX_CONSECUTIVE_LOSSES,
        "max_daily_drawdown_pct":          MAX_DAILY_DRAWDOWN_PCT,
    }
    if os.path.isfile(RISK_CONFIG_FILE):
        try:
            with open(RISK_CONFIG_FILE) as f:
                saved = json.load(f)
            defaults.update({k: v for k, v in saved.items() if k in defaults})
        except Exception:
            pass
    return defaults


def save_risk_config(cfg: dict) -> None:
    """Persist dashboard-submitted risk config overrides."""
    existing = load_risk_config()
    existing.update(cfg)
    with open(RISK_CONFIG_FILE, "w") as f:
        json.dump(existing, f, indent=2)


# ── State helpers ─────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_advanced_state() -> dict:
    if os.path.isfile(RISK_ADVANCED_FILE):
        try:
            with open(RISK_ADVANCED_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_advanced_state(state: dict) -> None:
    try:
        with open(RISK_ADVANCED_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


# ── Spread detection (from MT5 bridge data) ───────────────────────────────────

def get_current_spread() -> Optional[float]:
    """
    Try to read the current XAUUSD spread from the MT5 bridge file.
    Returns None when MT5 is in simulation mode or bridge data is stale.
    The bridge file is written by the Windows bot via POST /api/mt5/bridge.
    """
    if not os.path.isfile(MT5_BRIDGE_FILE):
        return None
    try:
        with open(MT5_BRIDGE_FILE) as f:
            bridge = json.load(f)

        pushed_at = bridge.get("pushed_at") or bridge.get("checked_at")
        if pushed_at:
            dt = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
            age_s = (datetime.now(timezone.utc) - dt).total_seconds()
            if age_s > 300:
                return None

        symbol_info = bridge.get("symbol_info") or {}
        spread = symbol_info.get("spread")
        if spread is not None:
            return float(spread)
    except Exception:
        pass
    return None


# ── Session / rollover detection ──────────────────────────────────────────────

def _is_weekend(now: datetime) -> bool:
    """True from Friday 22:00 UTC to Sunday 22:00 UTC (market closed)."""
    wd = now.weekday()  # Mon=0 … Sun=6
    h  = now.hour
    if wd == 4 and h >= ROLLOVER_HOUR_UTC:   # Friday after rollover
        return True
    if wd == 5:                               # All Saturday
        return True
    if wd == 6 and h < ROLLOVER_HOUR_UTC:    # Sunday before open
        return True
    return False


def _is_rollover(now: datetime, cfg: dict) -> bool:
    """True during the daily rollover window (default: ±15 min at 22:00 UTC)."""
    rollover_h = int(cfg.get("rollover_hour_utc", ROLLOVER_HOUR_UTC))
    window_m   = int(cfg.get("rollover_window_minutes", ROLLOVER_WINDOW_MINUTES))
    rollover_start = now.replace(hour=rollover_h, minute=0, second=0, microsecond=0)
    diff_m = (now - rollover_start).total_seconds() / 60
    return -window_m <= diff_m <= window_m


def _current_session(now: datetime) -> str:
    """Return a human-readable session name for the current UTC time."""
    h = now.hour
    in_london = LONDON_OPEN <= h < LONDON_CLOSE
    in_ny     = NY_OPEN     <= h < NY_CLOSE
    if in_london and in_ny:
        return "London + New York"
    if in_london:
        return "London"
    if in_ny:
        return "New York"
    return "Closed"


def check_session(cfg: dict) -> tuple[bool, str, str]:
    """
    Evaluate session conditions.

    Returns:
        (blocked: bool, reason: str, session_name: str)
    """
    now = datetime.now(timezone.utc)

    if _is_weekend(now):
        return True, "Market closed (weekend)", "Closed"

    if cfg.get("rollover_protect_enable", ROLLOVER_PROTECT_ENABLE):
        if _is_rollover(now, cfg):
            return True, "Daily rollover window — spreads elevated", "Rollover"

    session = _current_session(now)

    if cfg.get("session_protect_enable", SESSION_PROTECT_ENABLE):
        if session == "Closed":
            return True, "Outside London & New York sessions — low liquidity", "Closed"

    return False, "", session


# ── Consecutive-loss cooldown ─────────────────────────────────────────────────

def _cooldown_active(state: dict) -> tuple[bool, Optional[str]]:
    """
    Return (still_active, expires_at_iso).
    If the cooldown timer hasn't expired yet, block trading.
    """
    until_str = state.get("consecutive_loss_cooldown_until")
    if not until_str:
        return False, None
    try:
        until_dt = datetime.fromisoformat(until_str.replace("Z", "+00:00"))
        if datetime.now(timezone.utc) < until_dt:
            return True, until_str
    except Exception:
        pass
    return False, None


# ── Safe Mode ─────────────────────────────────────────────────────────────────

def _check_safe_mode(daily_pnl: float, balance: float, cfg: dict) -> tuple[bool, str]:
    """
    Activate SAFE MODE if daily loss exceeds the configured limit.
    Checks absolute USD limit first; falls back to percentage limit.
    Returns (safe_mode_active, reason).
    """
    daily_loss = -daily_pnl    # positive = money lost today

    limit_usd = float(cfg.get("daily_loss_limit_usd", DAILY_LOSS_LIMIT_USD))
    if limit_usd > 0 and daily_loss >= limit_usd:
        return True, (
            f"Daily loss limit reached: -${daily_loss:.2f} / -${limit_usd:.2f}"
        )

    # Fallback to percentage-based limit
    limit_pct = float(cfg.get("max_daily_drawdown_pct", MAX_DAILY_DRAWDOWN_PCT))
    if balance > 0:
        limit_from_pct = balance * limit_pct
        if daily_loss >= limit_from_pct:
            return True, (
                f"Daily drawdown limit reached: "
                f"-${daily_loss:.2f} ({daily_loss/balance*100:.1f}% of balance)"
            )

    return False, ""


# ── Main evaluate function ────────────────────────────────────────────────────

def evaluate(
    daily_pnl: float,
    consecutive_losses: int,
    balance: float,
    spread_points: Optional[float] = None,
) -> tuple[bool, str]:
    """
    Run all advanced protection checks and write to risk_advanced.json.

    Args:
        daily_pnl:          Today's net P&L in USD (negative = losing day).
        consecutive_losses: Current losing streak count.
        balance:            Account starting balance for today.
        spread_points:      Current spread override (uses bridge data if None).

    Returns:
        (trading_allowed: bool, block_reason: str)
        block_reason is empty string when allowed.
    """
    cfg   = load_risk_config()
    state = load_advanced_state()
    now   = datetime.now(timezone.utc)

    # ── 1. Spread check ───────────────────────────────────────────────────────
    if spread_points is None:
        spread_points = get_current_spread()

    max_spread = float(cfg.get("max_spread_points", MAX_SPREAD_POINTS))
    spread_blocked = False
    if max_spread > 0 and spread_points is not None:
        if spread_points > max_spread:
            spread_blocked = True

    # ── 2. Session check ──────────────────────────────────────────────────────
    session_blocked, session_reason, session_name = check_session(cfg)
    is_rollover_now = (session_name == "Rollover")

    # ── 3. Safe Mode (daily loss limit) ───────────────────────────────────────
    safe_mode_active, safe_mode_reason = _check_safe_mode(daily_pnl, balance, cfg)

    # Preserve previous safe mode activation timestamp if still active
    if safe_mode_active:
        if not state.get("safe_mode"):
            state["safe_mode_activated_at"] = now.isoformat(timespec="seconds")
    else:
        state["safe_mode_activated_at"] = None

    # ── 4. Consecutive-loss cooldown ──────────────────────────────────────────
    max_losses = int(cfg.get("max_consecutive_losses", MAX_CONSECUTIVE_LOSSES))
    cooldown_mins = int(cfg.get("consecutive_loss_cooldown_minutes",
                                 CONSECUTIVE_LOSS_COOLDOWN_MINUTES))

    cooldown_still_active, cooldown_until = _cooldown_active(state)

    if not cooldown_still_active and consecutive_losses >= max_losses and cooldown_mins > 0:
        expires = now + timedelta(minutes=cooldown_mins)
        cooldown_until = expires.isoformat(timespec="seconds")
        state["consecutive_loss_cooldown_until"] = cooldown_until
        cooldown_still_active = True
    elif cooldown_still_active:
        pass
    else:
        state["consecutive_loss_cooldown_until"] = None

    # ── 5. Determine overall block reason ─────────────────────────────────────
    block_reason: str = ""
    trading_allowed = True

    if safe_mode_active:
        block_reason   = safe_mode_reason
        trading_allowed = False
    elif session_blocked:
        block_reason   = session_reason
        trading_allowed = False
    elif cooldown_still_active:
        remaining_mins = ""
        if cooldown_until:
            try:
                until_dt = datetime.fromisoformat(cooldown_until)
                rem = int((until_dt - now).total_seconds() / 60)
                remaining_mins = f" ({rem}m remaining)"
            except Exception:
                pass
        block_reason   = (
            f"Consecutive loss cooldown{remaining_mins} — "
            f"{consecutive_losses} losses in a row"
        )
        trading_allowed = False
    elif spread_blocked:
        block_reason   = (
            f"Spread too high: {spread_points:.0f} pts "
            f"(limit: {max_spread:.0f} pts)"
        )
        trading_allowed = False

    # ── 6. Build and save state ───────────────────────────────────────────────
    daily_loss = -daily_pnl
    limit_usd  = float(cfg.get("daily_loss_limit_usd", DAILY_LOSS_LIMIT_USD))
    limit_pct  = float(cfg.get("max_daily_drawdown_pct", MAX_DAILY_DRAWDOWN_PCT))

    new_state = {
        "trading_allowed":               trading_allowed,
        "safe_mode":                     safe_mode_active,
        "safe_mode_reason":              safe_mode_reason if safe_mode_active else None,
        "safe_mode_activated_at":        state.get("safe_mode_activated_at"),
        "daily_loss_usd":                round(max(0.0, daily_loss), 2),
        "daily_loss_limit_usd":          limit_usd,
        "daily_loss_limit_pct":          round(limit_pct * 100, 2),
        "daily_pnl":                     round(daily_pnl, 2),
        "consecutive_loss_streak":       consecutive_losses,
        "max_consecutive_losses":        max_losses,
        "consecutive_loss_cooldown_until":  state.get("consecutive_loss_cooldown_until"),
        "consecutive_loss_cooldown_active": cooldown_still_active,
        "last_spread":                   round(spread_points, 1) if spread_points is not None else None,
        "max_spread_points":             max_spread,
        "spread_blocked":                spread_blocked,
        "session_name":                  session_name,
        "session_blocked":               session_blocked,
        "session_block_reason":          session_reason if session_blocked else None,
        "is_rollover":                   is_rollover_now,
        "block_reason":                  block_reason if not trading_allowed else None,
        "updated_at":                    now.isoformat(timespec="seconds"),
    }
    save_advanced_state(new_state)

    return trading_allowed, block_reason


# ── Telegram summary block ────────────────────────────────────────────────────

def format_telegram_block(state: dict) -> str:
    """Return a multi-line summary for Telegram alerts."""
    lines = ["── Advanced Risk ──"]

    safe = state.get("safe_mode", False)
    lines.append(f"🛡 Safe Mode:   {'🔴 ACTIVE' if safe else '🟢 Off'}")
    if safe:
        lines.append(f"   ↳ {state.get('safe_mode_reason', '')}")

    session = state.get("session_name", "Unknown")
    sess_ok = not state.get("session_blocked", False)
    lines.append(f"🕐 Session:     {session} ({'✅' if sess_ok else '⛔'})")

    spread = state.get("last_spread")
    max_sp = state.get("max_spread_points", 0)
    if spread is not None and max_sp > 0:
        sp_ok = not state.get("spread_blocked", False)
        lines.append(f"📊 Spread:      {spread:.0f} pts / {max_sp:.0f} max ({'✅' if sp_ok else '⛔'})")

    streak = state.get("consecutive_loss_streak", 0)
    cooldown = state.get("consecutive_loss_cooldown_active", False)
    if cooldown:
        lines.append(f"⏳ Cooldown:    Active — {streak} consecutive losses")
    elif streak > 0:
        lines.append(f"🔥 Loss Streak: {streak}")

    if not state.get("trading_allowed", True):
        lines.append(f"⛔ BLOCKED:     {state.get('block_reason', 'Unknown reason')}")

    return "\n".join(lines)


if __name__ == "__main__":
    from pprint import pprint
    allowed, reason = evaluate(daily_pnl=-100.0, consecutive_losses=2, balance=10000.0)
    pprint(load_advanced_state())
    print(f"\nAllowed: {allowed}  |  Reason: {reason!r}")
