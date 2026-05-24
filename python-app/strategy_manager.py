"""
strategy_manager.py
───────────────────
The brain that picks which strategy to trade with right now.

What it does
────────────
  1. SELECT — given the current market regime + volatility, score every
     registered strategy (`strategies.ALL_STRATEGIES`) and pick the best
     fit. Strategies disabled by the user or by the auto-disable safety
     net are skipped.
  2. EVALUATE — call that strategy's `evaluate()` to get a BUY / SELL /
     NO TRADE decision.
  3. LEARN — every time a trade closes, paper_trading.py calls
     `record_trade_result()` here. We track per-strategy stats and, if a
     strategy falls below any health threshold, auto-disable it.
  4. HEALTH — each strategy is scored 0–100 on four dimensions:
       • Win rate           (up to 35 pts)
       • Profit factor      (up to 30 pts)
       • Consecutive losses (up to 20 pts — penalty)
       • Drawdown           (up to 15 pts — penalty)
     This composite score drives adaptive weighting in strategy selection
     and triggers Telegram alerts when performance degrades.

State is saved to `trades/strategy_stats.json` so stats survive bot restarts.
All thresholds live in config.py (section 15).
"""

from __future__ import annotations

import json
import os
from collections import deque
from datetime import datetime, timezone
from typing import Any

from config import (
    STRATEGY_STATS_FILE,
    STRATEGIES_ENABLED,
    STRATEGY_RECENT_WINDOW,
    STRATEGY_AUTO_DISABLE_MIN,
    STRATEGY_AUTO_DISABLE_WINRATE,
    STRATEGY_AUTO_DISABLE_COOLDOWN,
    STRATEGY_MAX_CONSECUTIVE_LOSSES,
    STRATEGY_MIN_PROFIT_FACTOR,
    STRATEGY_MAX_DRAWDOWN_PCT,
    STRATEGY_WARNING_WINRATE,
    STRATEGY_WARNING_CONSECUTIVE,
    STRATEGY_TELEGRAM_ALERTS,
    PAPER_STARTING_BALANCE,
)
from strategies import ALL_STRATEGIES, Strategy, StrategyContext, get_strategy


# ── State management ──────────────────────────────────────────────────────────

def _empty_strategy_record() -> dict[str, Any]:
    """Default per-strategy record stored inside strategy_stats.json."""
    return {
        # Core performance counters
        "total_trades":           0,
        "wins":                   0,
        "losses":                 0,
        "total_pnl_usd":          0.0,

        # Gross profit and loss (used to compute profit factor)
        "gross_profit_usd":       0.0,   # sum of all winning trade P&Ls
        "gross_loss_usd":         0.0,   # absolute sum of all losing trade P&Ls

        # Drawdown tracking (per-strategy equity curve)
        "peak_pnl_usd":           0.0,   # highest total_pnl_usd ever seen
        "max_drawdown_usd":       0.0,   # largest dip from the peak (USD)

        # Streak tracking
        "consecutive_losses":     0,     # how many losses in a row right now
        "recent_results":         [],    # "W" / "L" per trade, capped at STRATEGY_RECENT_WINDOW

        # Auto-disable state
        "auto_disabled":          False,
        "auto_disabled_reason":   None,
        "auto_disable_remaining": 0,     # trades until strategy is re-enabled
        "disable_reasons":        [],    # list of active threshold violations

        # Health score (updated after each trade)
        "health_score":           None,  # 0-100 composite, None until first trade
        "health_status":          "Healthy",  # "Healthy" | "Warning" | "Weak" | "Critical" | "Disabled"
        "weight":                 1.0,   # adaptive weight used in strategy selection scoring

        # Alert deduplication — avoid spamming the same warning repeatedly
        "warning_sent":           False,

        # Metadata
        "last_traded_at":         None,
    }


def init_state() -> dict[str, Any]:
    """Build a fresh state dict with one record per registered strategy."""
    return {
        "strategies":            {s.name: _empty_strategy_record() for s in ALL_STRATEGIES},
        "global_trade_counter":  0,
        "active_strategy":       None,
        "last_selection_reason": None,
        "last_selected_at":      None,
        "last_updated":          None,
    }


def load_state() -> dict[str, Any]:
    """Load state from disk, merging in any new keys for existing strategies."""
    if not os.path.isfile(STRATEGY_STATS_FILE):
        return init_state()
    try:
        with open(STRATEGY_STATS_FILE) as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return init_state()

    # Ensure every registered strategy has a complete record.
    # This handles newly added strategies and newly added record fields gracefully.
    state.setdefault("strategies", {})
    for s in ALL_STRATEGIES:
        existing = state["strategies"].get(s.name, {})
        default  = _empty_strategy_record()
        for key, val in default.items():
            existing.setdefault(key, val)
        state["strategies"][s.name] = existing

    state.setdefault("global_trade_counter",  0)
    state.setdefault("active_strategy",       None)
    state.setdefault("last_selection_reason", None)
    state.setdefault("last_selected_at",      None)
    state.setdefault("last_updated",          None)
    return state


def save_state(state: dict[str, Any]) -> None:
    """
    Persist the state dict to disk.

    Each strategy record is enriched with static metadata (display_name,
    description, user_enabled, effectively_enabled, computed win rates,
    profit factor, drawdown %) so the dashboard API can read a single file
    without importing any Python modules.
    """
    state["last_updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    for s in ALL_STRATEGIES:
        rec = state["strategies"].setdefault(s.name, _empty_strategy_record())
        rec["display_name"]        = s.display_name
        rec["description"]         = s.description
        rec["user_enabled"]        = STRATEGIES_ENABLED.get(s.name, True)
        rec["effectively_enabled"] = _is_enabled(s.name, rec)
        rec["win_rate"]            = _all_time_win_rate(rec)
        rec["recent_win_rate"]     = _recent_win_rate(rec)
        rec["profit_factor"]       = _profit_factor(rec)
        rec["drawdown_pct"]        = _drawdown_pct(rec)
    os.makedirs(os.path.dirname(STRATEGY_STATS_FILE) or ".", exist_ok=True)
    with open(STRATEGY_STATS_FILE, "w") as f:
        json.dump(state, f, indent=2)


# ── Performance metric helpers ─────────────────────────────────────────────────

def _recent_win_rate(record: dict[str, Any]) -> float | None:
    """Win rate over the recent window (0–100), or None if not enough samples."""
    recents = record.get("recent_results") or []
    if len(recents) < STRATEGY_AUTO_DISABLE_MIN:
        return None
    wins = sum(1 for r in recents if r == "W")
    return round(wins / len(recents) * 100.0, 1)


def _all_time_win_rate(record: dict[str, Any]) -> float | None:
    """All-time win rate (0–100), or None if no trades yet."""
    total = record.get("total_trades", 0)
    if total <= 0:
        return None
    return round(record["wins"] / total * 100.0, 1)


def _profit_factor(record: dict[str, Any]) -> float | None:
    """
    Gross profit ÷ gross loss (higher = better).
    Returns None when there are no losing trades yet (not enough data).
    """
    gp = record.get("gross_profit_usd", 0.0)
    gl = record.get("gross_loss_usd",   0.0)
    if gl <= 0:
        return None   # no losses recorded — cannot compute yet
    return round(gp / gl, 3)


def _drawdown_pct(record: dict[str, Any]) -> float:
    """
    Max drawdown as a percentage of the paper trading starting balance.
    Using the starting balance as the denominator gives a consistent scale
    across all strategies regardless of their individual P&L curves.
    """
    dd = record.get("max_drawdown_usd", 0.0)
    return round(dd / max(PAPER_STARTING_BALANCE, 1.0) * 100.0, 2)


def _is_enabled(strategy_name: str, record: dict[str, Any]) -> bool:
    """True when the strategy is both user-enabled and not auto-disabled."""
    if not STRATEGIES_ENABLED.get(strategy_name, True):
        return False
    if record.get("auto_disabled"):
        return False
    return True


# ── Health scoring ─────────────────────────────────────────────────────────────

def _compute_health(record: dict[str, Any]) -> tuple[int | None, str, list[str]]:
    """
    Compute a composite health score (0–100) for a strategy.

    Score breakdown (100 pts total):
      • Win rate           (0–35 pts) — recent win rate vs a 100% scale
      • Profit factor      (0–30 pts) — PF of 2.0+ earns full marks
      • Consecutive losses (0–20 pts) — each consecutive loss costs 7 pts
      • Drawdown           (0–15 pts) — proportional to STRATEGY_MAX_DRAWDOWN_PCT

    Returns:
        score           — integer 0-100, or None before the first trade
        status          — "Healthy" | "Warning" | "Weak" | "Critical" | "Disabled"
        disable_reasons — list of threshold violations that triggered auto-disable
    """
    if record.get("total_trades", 0) == 0:
        return None, "Healthy", []

    recent_wr = _recent_win_rate(record)
    pf        = _profit_factor(record)
    consec    = record.get("consecutive_losses", 0)
    dd_pct    = _drawdown_pct(record)

    # ── Win rate component (0–35 pts) ────────────────────────────────────────
    # No recent data yet → 17 pts (neutral, halfway).
    if recent_wr is None:
        wr_pts = 17
    else:
        wr_pts = round((recent_wr / 100.0) * 35)

    # ── Profit factor component (0–30 pts) ───────────────────────────────────
    # PF of 2.0+ = full marks; PF of 0 = 0 pts; not computed yet → 15 pts.
    if pf is None:
        pf_pts = 15
    else:
        pf_pts = round(min(pf / 2.0, 1.0) * 30)

    # ── Consecutive losses penalty (0–20 pts) ─────────────────────────────────
    # Each consecutive loss costs 7 pts, floored at 0.
    cl_pts = max(0, 20 - consec * 7)

    # ── Drawdown penalty (0–15 pts) ──────────────────────────────────────────
    # At STRATEGY_MAX_DRAWDOWN_PCT → 0 pts; at 0% → 15 pts.
    dd_pts = max(0, round(15 - (dd_pct / max(STRATEGY_MAX_DRAWDOWN_PCT, 1.0)) * 15))

    score = max(0, min(100, wr_pts + pf_pts + cl_pts + dd_pts))

    # ── Check which thresholds are violated ───────────────────────────────────
    disable_reasons: list[str] = []
    total = record.get("total_trades", 0)

    if recent_wr is not None and recent_wr < STRATEGY_AUTO_DISABLE_WINRATE:
        disable_reasons.append(
            f"Win rate {recent_wr}% < {STRATEGY_AUTO_DISABLE_WINRATE}% threshold"
        )

    if consec >= STRATEGY_MAX_CONSECUTIVE_LOSSES:
        disable_reasons.append(
            f"{consec} consecutive losses ≥ {STRATEGY_MAX_CONSECUTIVE_LOSSES} limit"
        )

    if pf is not None and pf < STRATEGY_MIN_PROFIT_FACTOR and total >= STRATEGY_AUTO_DISABLE_MIN:
        disable_reasons.append(
            f"Profit factor {pf:.2f} < {STRATEGY_MIN_PROFIT_FACTOR} threshold"
        )

    if dd_pct >= STRATEGY_MAX_DRAWDOWN_PCT:
        disable_reasons.append(
            f"Drawdown {dd_pct:.1f}% ≥ {STRATEGY_MAX_DRAWDOWN_PCT}% limit"
        )

    # ── Map score to status ────────────────────────────────────────────────────
    if record.get("auto_disabled"):
        status = "Disabled"
    elif score >= 75:
        status = "Healthy"
    elif score >= 55:
        status = "Warning"
    elif score >= 35:
        status = "Weak"
    else:
        status = "Critical"

    return score, status, disable_reasons


# ── Telegram alerts ────────────────────────────────────────────────────────────

def _send_strategy_alert(kind: str, display_name: str, details: str) -> None:
    """
    Send a Telegram message for a strategy health event.

    `kind` is one of: "disabled" | "warning" | "recovery" | "reenabled_weak"
    Does nothing when STRATEGY_TELEGRAM_ALERTS is False.
    """
    if not STRATEGY_TELEGRAM_ALERTS:
        return
    try:
        from telegram_bot import send_message   # local import avoids circular imports
        if kind == "disabled":
            header = f"🚫 Strategy Auto-Disabled: {display_name}"
        elif kind == "warning":
            header = f"⚠️ Strategy Performance Warning: {display_name}"
        elif kind == "recovery":
            header = f"✅ Strategy Recovery Activated: {display_name}"
        elif kind == "reenabled_weak":
            header = f"🔄 Strategy Re-Enabled (Still Weak): {display_name}"
        else:
            return
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        send_message(f"{header}\n\n{details}\n\n⏰ {timestamp}")
    except Exception:
        pass   # never crash the bot because of a Telegram failure


def _maybe_send_alerts(
    display_name: str,
    record: dict[str, Any],
    was_disabled: bool,
    old_status: str,
    disable_reasons: list[str],
) -> None:
    """
    Decide whether to send a Telegram alert based on state transitions.
    Avoids sending duplicate notifications for the same issue.
    """
    now_disabled = record.get("auto_disabled", False)
    now_status   = record.get("health_status", "Healthy")

    # ── Newly disabled ────────────────────────────────────────────────────────
    if not was_disabled and now_disabled:
        score        = record.get("health_score") or 0
        reasons_text = "\n".join(f"  • {r}" for r in disable_reasons)
        details = (
            f"📊 Health Score: {score}/100\n"
            f"📋 Reasons:\n{reasons_text}\n"
            f"⏳ Cooldown: {record.get('auto_disable_remaining', 0)} trades before re-enable"
        )
        _send_strategy_alert("disabled", display_name, details)
        record["warning_sent"] = True   # suppress follow-on warning (already sent stronger alert)
        return

    # ── Performance warning (degrading but not yet disabled) ─────────────────
    # Only send once per degradation episode.
    if (not now_disabled
            and now_status in ("Warning", "Weak", "Critical")
            and old_status in ("Healthy", "Warning")
            and not record.get("warning_sent", False)):
        score     = record.get("health_score") or 0
        recent_wr = _recent_win_rate(record)
        pf        = _profit_factor(record)
        consec    = record.get("consecutive_losses", 0)
        dd_pct    = _drawdown_pct(record)
        details = (
            f"📊 Health Score:       {score}/100  ({now_status})\n"
            f"📈 Recent win rate:    {f'{recent_wr}%' if recent_wr is not None else '—'}\n"
            f"⚙️ Profit factor:      {f'{pf:.2f}' if pf is not None else '—'}\n"
            f"🔴 Consecutive losses: {consec}\n"
            f"📉 Drawdown:           {dd_pct:.1f}%\n\n"
            f"Strategy may be auto-disabled if performance continues to decline."
        )
        _send_strategy_alert("warning", display_name, details)
        record["warning_sent"] = True

    # ── Reset warning flag when strategy fully recovers ───────────────────────
    elif not now_disabled and now_status == "Healthy" and record.get("warning_sent", False):
        record["warning_sent"] = False


def _send_recovery_alert(display_name: str, record: dict[str, Any], recovered: bool) -> None:
    """Alert sent when a strategy's cooldown expires and it is re-enabled."""
    score     = record.get("health_score") or 0
    recent_wr = _recent_win_rate(record)
    pf        = _profit_factor(record)
    details = (
        f"📊 Health Score:    {score}/100\n"
        f"📈 Recent win rate: {f'{recent_wr}%' if recent_wr is not None else '—'}\n"
        f"⚙️ Profit factor:   {f'{pf:.2f}' if pf is not None else '—'}\n"
        f"📝 Status:          {record.get('health_status', 'Unknown')}"
    )
    kind = "recovery" if recovered else "reenabled_weak"
    _send_strategy_alert(kind, display_name, details)


# ── Selection ──────────────────────────────────────────────────────────────────

def select_strategy(
    state: dict[str, Any],
    regime: str,
    volatility: str,
) -> dict[str, Any]:
    """
    Pick the best strategy for the current market context.

    Scoring formula:
        final_score = regime_fit × (0.6 + 0.4 × winrate_multiplier) × health_weight

      - regime_fit         — each strategy's `regime_fit()` (0..1)
      - winrate_multiplier — recent win rate / 50, capped to [0, 2]
                             (50% win rate → neutral 1.0, 100% → 2.0)
      - health_weight      — 0.5 + 0.5 × (health_score / 100)
                             ranges from 0.5 (very unhealthy) to 1.0 (perfect)
                             Strategies with no health data default to 1.0.

    Returns a dict with the selected strategy and per-candidate scoring.
    Returns None for "strategy" if every strategy is disabled.
    """
    candidates = []
    for s in ALL_STRATEGIES:
        rec    = state["strategies"][s.name]
        fit    = s.regime_fit(regime, volatility)
        recent = _recent_win_rate(rec)
        wr_mul = (recent / 50.0) if recent is not None else 1.0
        wr_mul = max(0.0, min(2.0, wr_mul))

        # Adaptive health weight: full weight when healthy, 50% when score = 0.
        h_score = rec.get("health_score")
        health_weight = 1.0 if h_score is None else (0.5 + 0.5 * (h_score / 100.0))

        final = fit * (0.6 + 0.4 * wr_mul) * health_weight
        candidates.append({
            "strategy":       s,
            "name":           s.name,
            "display_name":   s.display_name,
            "enabled":        _is_enabled(s.name, rec),
            "regime_fit":     round(fit, 3),
            "recent_winrate": recent,
            "health_score":   h_score,
            "health_status":  rec.get("health_status", "Healthy"),
            "final_score":    round(final, 3),
        })

    # ── Cooldown ticks down once per selection cycle ───────────────────────────
    # This guarantees a disabled strategy eventually returns even if no trades
    # open (otherwise a single disabled strategy can deadlock indefinitely).
    for name, rec in state["strategies"].items():
        s_obj = get_strategy(name)
        if s_obj is None:
            continue
        if rec.get("auto_disabled") and rec.get("auto_disable_remaining", 0) > 0:
            rec["auto_disable_remaining"] -= 1
            if rec["auto_disable_remaining"] <= 0:
                # Cooldown expired — re-enable and send recovery alert.
                rec["auto_disabled"]        = False
                rec["auto_disabled_reason"] = None
                rec["disable_reasons"]      = []
                # Recompute health so the dashboard shows accurate status.
                score, status, _ = _compute_health(rec)
                rec["health_score"]  = score
                rec["health_status"] = status
                rec["weight"]        = 0.5 + 0.5 * ((score or 50) / 100.0)
                rec["warning_sent"]  = False  # allow warnings to fire again
                recovered = (score is not None and score >= 55)
                _send_recovery_alert(s_obj.display_name, rec, recovered)

    enabled = [c for c in candidates if _is_enabled(c["name"], state["strategies"][c["name"]])]

    if not enabled:
        state["active_strategy"]       = None
        state["last_selection_reason"] = "All strategies are disabled — no strategy available."
        state["last_selected_at"]      = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        state["regime"]                = regime
        state["volatility"]            = volatility
        state["regime_label"]          = f"{regime} · {volatility} volatility"
        return {
            "strategy":     None,
            "name":         None,
            "display_name": None,
            "reason":       state["last_selection_reason"],
            "regime":       regime,
            "volatility":   volatility,
            "candidates":   candidates,
        }

    enabled.sort(key=lambda c: c["final_score"], reverse=True)
    best:  dict[str, Any] = enabled[0]
    strat: Strategy        = best["strategy"]

    reason_bits = [strat.explain_fit(regime, volatility)]
    if best["recent_winrate"] is not None:
        reason_bits.append(f"Recent win rate: {best['recent_winrate']}%.")
    if best["health_score"] is not None:
        reason_bits.append(f"Health: {best['health_score']}/100.")
    reason = " ".join(reason_bits)

    state["active_strategy"]       = strat.name
    state["last_selection_reason"] = reason
    state["last_selected_at"]      = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    state["regime"]                = regime
    state["volatility"]            = volatility
    state["regime_label"]          = f"{regime} · {volatility} volatility"

    return {
        "strategy":     strat,
        "name":         strat.name,
        "display_name": strat.display_name,
        "reason":       reason,
        "regime":       regime,
        "volatility":   volatility,
        "candidates":   candidates,
    }


# ── Recording trade outcomes ────────────────────────────────────────────────────

def record_trade_opened(state: dict[str, Any], strategy_name: str) -> None:
    """Bump the global trade counter."""
    state["global_trade_counter"] = state.get("global_trade_counter", 0) + 1


def record_trade_result(
    state: dict[str, Any],
    strategy_name: str,
    result: str,       # "W" or "L"
    pnl_usd: float,
) -> None:
    """
    Update per-strategy stats after a trade closes.

    This is the entry point for the full performance protection system.
    It updates all health metrics and auto-disables the strategy if any
    threshold is violated.
    """
    rec = state["strategies"].get(strategy_name)
    if rec is None:
        return   # trade tagged with an unknown strategy name — skip

    # ── Core counters ──────────────────────────────────────────────────────────
    rec["total_trades"]  += 1
    rec["total_pnl_usd"]  = round(rec.get("total_pnl_usd", 0.0) + float(pnl_usd), 2)

    if result == "W":
        rec["wins"] += 1
        rec["gross_profit_usd"] = round(
            rec.get("gross_profit_usd", 0.0) + max(0.0, float(pnl_usd)), 2
        )
    else:
        rec["losses"] += 1
        rec["gross_loss_usd"] = round(
            rec.get("gross_loss_usd", 0.0) + abs(float(pnl_usd)), 2
        )

    # ── Recent results ring buffer ─────────────────────────────────────────────
    recents = deque(rec.get("recent_results", []), maxlen=STRATEGY_RECENT_WINDOW)
    recents.append("W" if result == "W" else "L")
    rec["recent_results"] = list(recents)
    rec["last_traded_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # ── Consecutive losses streak ─────────────────────────────────────────────
    consec = 0
    for r_char in reversed(rec["recent_results"]):
        if r_char == "L":
            consec += 1
        else:
            break
    rec["consecutive_losses"] = consec

    # ── Per-strategy drawdown tracking ────────────────────────────────────────
    current_pnl = rec["total_pnl_usd"]
    if current_pnl > rec.get("peak_pnl_usd", 0.0):
        rec["peak_pnl_usd"] = current_pnl
    drawdown = max(0.0, rec.get("peak_pnl_usd", 0.0) - current_pnl)
    rec["max_drawdown_usd"] = max(rec.get("max_drawdown_usd", 0.0), round(drawdown, 2))

    # ── Health scoring ─────────────────────────────────────────────────────────
    was_disabled = bool(rec.get("auto_disabled", False))
    old_status   = rec.get("health_status", "Healthy")

    score, status, disable_reasons = _compute_health(rec)
    rec["health_score"] = score
    rec["weight"]       = 0.5 + 0.5 * ((score or 50) / 100.0)

    # ── Auto-disable check ────────────────────────────────────────────────────
    if not was_disabled and disable_reasons:
        # One or more thresholds crossed → bench this strategy.
        rec["auto_disabled"]          = True
        rec["health_status"]          = "Disabled"
        rec["disable_reasons"]        = disable_reasons
        rec["auto_disabled_reason"]   = "; ".join(disable_reasons)
        rec["auto_disable_remaining"] = STRATEGY_AUTO_DISABLE_COOLDOWN
    else:
        rec["health_status"]   = status
        rec["disable_reasons"] = disable_reasons if was_disabled else []

    # ── Determine display name for alerts ─────────────────────────────────────
    s_obj        = get_strategy(strategy_name)
    display_name = s_obj.display_name if s_obj else strategy_name

    _maybe_send_alerts(
        display_name=display_name,
        record=rec,
        was_disabled=was_disabled,
        old_status=old_status,
        disable_reasons=disable_reasons,
    )


# ── Snapshot for dashboard / API ──────────────────────────────────────────────

def build_summary(state: dict[str, Any]) -> dict[str, Any]:
    """Build a JSON-friendly snapshot of every strategy's stats + active selection."""
    strategies_out = []
    for s in ALL_STRATEGIES:
        rec = state["strategies"][s.name]
        strategies_out.append({
            "name":                   s.name,
            "display_name":           s.display_name,
            "description":            s.description,
            "user_enabled":           STRATEGIES_ENABLED.get(s.name, True),
            "auto_disabled":          rec.get("auto_disabled", False),
            "auto_disabled_reason":   rec.get("auto_disabled_reason"),
            "auto_disable_remaining": rec.get("auto_disable_remaining", 0),
            "effectively_enabled":    _is_enabled(s.name, rec),
            "total_trades":           rec.get("total_trades", 0),
            "wins":                   rec.get("wins", 0),
            "losses":                 rec.get("losses", 0),
            "win_rate":               _all_time_win_rate(rec),
            "recent_win_rate":        _recent_win_rate(rec),
            "recent_results":         rec.get("recent_results", []),
            "total_pnl_usd":          rec.get("total_pnl_usd", 0.0),
            # Health fields
            "gross_profit_usd":       rec.get("gross_profit_usd", 0.0),
            "gross_loss_usd":         rec.get("gross_loss_usd", 0.0),
            "max_drawdown_usd":       rec.get("max_drawdown_usd", 0.0),
            "drawdown_pct":           _drawdown_pct(rec),
            "consecutive_losses":     rec.get("consecutive_losses", 0),
            "profit_factor":          _profit_factor(rec),
            "health_score":           rec.get("health_score"),
            "health_status":          rec.get("health_status", "Healthy"),
            "weight":                 rec.get("weight", 1.0),
            "disable_reasons":        rec.get("disable_reasons", []),
            "last_traded_at":         rec.get("last_traded_at"),
        })

    return {
        "active_strategy":       state.get("active_strategy"),
        "last_selection_reason": state.get("last_selection_reason"),
        "last_selected_at":      state.get("last_selected_at"),
        "global_trade_counter":  state.get("global_trade_counter", 0),
        "strategies":            strategies_out,
        "last_updated":          state.get("last_updated"),
    }


# ── Telegram summary block ─────────────────────────────────────────────────────

def strategy_telegram_block(selection: dict[str, Any], state: dict[str, Any]) -> str:
    """
    Return a short multi-line block for Telegram alerts showing which
    strategy was chosen and its current performance status.
    """
    if not selection or not selection.get("strategy"):
        return "🧠 Strategy: ⚠️ none active (all disabled)"

    name   = selection["display_name"]
    rec    = state["strategies"][selection["name"]]
    recent = _recent_win_rate(rec)
    all_wr = _all_time_win_rate(rec)
    score  = rec.get("health_score")

    if recent is not None:
        if recent >= 60:
            perf = f"🟢 hot — recent {recent}% win rate"
        elif recent >= 40:
            perf = f"🟡 steady — recent {recent}% win rate"
        else:
            perf = f"🔴 cold — recent {recent}% win rate"
    elif all_wr is not None:
        perf = f"📊 {rec['total_trades']} trades, {all_wr}% lifetime win rate"
    else:
        perf = "🆕 no trades yet — still learning"

    health_line = ""
    if score is not None:
        emoji = "💚" if score >= 75 else "💛" if score >= 55 else "🔴"
        health_line = f"\n{emoji} Health:       {score}/100"

    return (
        f"🧠 Strategy:    {name}\n"
        f"💡 Why:         {selection['reason']}\n"
        f"📊 Performance: {perf}"
        f"{health_line}"
    )
