"""
trade_logger.py
───────────────
Structured per-cycle JSON logging for forward-testing observability and AI calibration.

Every trading cycle writes a rich JSON record to three sinks:

  logs/cycles/YYYY-MM-DD.jsonl      — append-only daily file, one JSON per line
  trades/last_cycle.json            — always the latest snapshot (dashboard live feed)
  analytics/shadow_decisions.jsonl  — only cycles where signal was evaluated
                                       (AI training dataset — every BUY/SELL/NO TRADE)

Schema fields (all nullable unless noted):
  ts, ts_epoch, cycle_id, action*     — when and what happened
  symbol, price, spread_pts           — market identity
  atr, rsi_5m, ema50_1h, ema200_1h,
  ema50_15m, ema200_15m,
  trend_1h, trend_15m                 — indicators
  session, session_active, news_blocked, news_event — context
  regime, volatility, regime_label,
  atr_ratio, trend_strength, consistency — market state
  strategy, strategy_display, strategy_reason — strategy selection
  signal, signal_allowed, signal_score,
  signal_block_reasons                — signal quality
  setup_score, setup_grade,
  setup_components                    — trade quality
  exec_approved, exec_priority,
  exec_reason                         — execution gate
  adaptive_mode, lot_multiplier,
  sl_multiplier, tp_multiplier,
  adaptive_dangerous                  — adaptive engine
  order_valid, order_rejection_reasons — order validation
  sl, tp, sl_pts, tp_pts, rr_ratio,
  lot_size, risk_usd                  — trade geometry
  risk_allowed, risk_reason,
  daily_pnl, trades_today,
  consecutive_losses, cooldown_active,
  cooldown_reason, balance            — risk state
  decision*, rejection_reason         — final outcome

* required fields
"""

import json
import os
from datetime import datetime, timezone

from config import TRADES_DIR, LOGS_DIR, ANALYTICS_DIR, LAST_CYCLE_FILE

CYCLES_DIR             = os.path.join(LOGS_DIR,      "cycles")
SHADOW_DECISIONS_FILE  = os.path.join(ANALYTICS_DIR, "shadow_decisions.jsonl")


def _now() -> tuple[str, float]:
    """Return (ISO-UTC string, unix epoch float)."""
    dt = datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.timestamp()


def _daily_file() -> str:
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    os.makedirs(CYCLES_DIR, exist_ok=True)
    return os.path.join(CYCLES_DIR, f"{date}.jsonl")


def _append(filepath: str, record: dict) -> None:
    try:
        with open(filepath, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    except Exception as e:
        print(f"[trade_logger] append failed ({filepath}): {e}")


def _write_last_cycle(record: dict) -> None:
    """Atomic write to last_cycle.json (dashboard live feed)."""
    tmp = LAST_CYCLE_FILE + ".tmp"
    try:
        os.makedirs(TRADES_DIR, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=2, default=str)
        os.replace(tmp, LAST_CYCLE_FILE)
    except Exception as e:
        print(f"[trade_logger] last_cycle write failed: {e}")


def log_cycle(
    *,
    action: str,
    # Market snapshot
    price: float | None = None,
    spread_pts: float | None = None,
    atr: float | None = None,
    rsi_5m: float | None = None,
    ema50_1h: float | None = None,
    ema200_1h: float | None = None,
    ema50_15m: float | None = None,
    ema200_15m: float | None = None,
    trend_1h: str | None = None,
    trend_15m: str | None = None,
    # Session / news
    session: str | None = None,
    session_active: bool | None = None,
    news_blocked: bool = False,
    news_event: str | None = None,
    minutes_to_news: float | None = None,
    # Regime
    regime: str | None = None,
    volatility: str | None = None,
    regime_label: str | None = None,
    atr_ratio: float | None = None,
    trend_strength: float | None = None,
    consistency: float | None = None,
    # Strategy
    strategy: str | None = None,
    strategy_display: str | None = None,
    strategy_reason: str | None = None,
    # Signal
    signal: str | None = None,
    signal_allowed: bool | None = None,
    signal_score: int | None = None,
    signal_block_reasons: list | None = None,
    # Trade quality score
    setup_score: int | None = None,
    setup_grade: str | None = None,
    setup_components: dict | None = None,
    # Execution gate
    exec_approved: bool | None = None,
    exec_priority: str | None = None,
    exec_reason: str | None = None,
    # Adaptive engine
    adaptive_mode: str | None = None,
    lot_multiplier: float | None = None,
    sl_multiplier: float | None = None,
    tp_multiplier: float | None = None,
    adaptive_dangerous: bool = False,
    # Order validation
    order_valid: bool | None = None,
    order_rejection_reasons: list | None = None,
    # Trade geometry (filled only when TRADE_OPENED)
    sl: float | None = None,
    tp: float | None = None,
    sl_pts: float | None = None,
    tp_pts: float | None = None,
    rr_ratio: float | None = None,
    lot_size: float | None = None,
    risk_usd: float | None = None,
    # Risk engine state
    risk_allowed: bool | None = None,
    risk_reason: str | None = None,
    daily_pnl: float | None = None,
    trades_today: int | None = None,
    consecutive_losses: int | None = None,
    cooldown_active: bool = False,
    cooldown_reason: str | None = None,
    balance: float | None = None,
    # Final outcome
    decision: str | None = None,
    rejection_reason: str | None = None,
    # Optional: raw regime_info dict for convenience
    regime_info: dict | None = None,
) -> dict:
    """
    Build and persist a cycle log record.

    Call this once at the end of every paper_trading cycle.
    Returns the record dict so callers can inspect or extend it.
    """
    ts, epoch = _now()
    cycle_id  = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Expand regime_info shortcut
    if regime_info and isinstance(regime_info, dict):
        regime        = regime        or regime_info.get("regime")
        volatility    = volatility    or regime_info.get("volatility")
        regime_label  = regime_label  or regime_info.get("label")
        atr_ratio     = atr_ratio     or regime_info.get("atr_ratio")
        trend_strength = trend_strength or regime_info.get("trend_strength")
        consistency   = consistency   or regime_info.get("consistency")

    record: dict = {
        # Identity
        "ts":            ts,
        "ts_epoch":      epoch,
        "cycle_id":      cycle_id,
        "action":        action,
        "symbol":        "XAUUSD",
        # Market
        "price":         price,
        "spread_pts":    spread_pts,
        "atr":           atr,
        "rsi_5m":        rsi_5m,
        "ema50_1h":      ema50_1h,
        "ema200_1h":     ema200_1h,
        "ema50_15m":     ema50_15m,
        "ema200_15m":    ema200_15m,
        "trend_1h":      trend_1h,
        "trend_15m":     trend_15m,
        # Context
        "session":       session,
        "session_active": session_active,
        "news_blocked":  news_blocked,
        "news_event":    news_event,
        "minutes_to_news": minutes_to_news,
        # Regime
        "regime":        regime,
        "volatility":    volatility,
        "regime_label":  regime_label,
        "atr_ratio":     atr_ratio,
        "trend_strength": trend_strength,
        "consistency":   consistency,
        # Strategy
        "strategy":         strategy,
        "strategy_display": strategy_display,
        "strategy_reason":  strategy_reason,
        # Signal
        "signal":              signal,
        "signal_allowed":      signal_allowed,
        "signal_score":        signal_score,
        "signal_block_reasons": signal_block_reasons or [],
        # Quality
        "setup_score":      setup_score,
        "setup_grade":      setup_grade,
        "setup_components": setup_components,
        # Execution gate
        "exec_approved":  exec_approved,
        "exec_priority":  exec_priority,
        "exec_reason":    exec_reason,
        # Adaptive engine
        "adaptive_mode":      adaptive_mode,
        "lot_multiplier":     lot_multiplier,
        "sl_multiplier":      sl_multiplier,
        "tp_multiplier":      tp_multiplier,
        "adaptive_dangerous": adaptive_dangerous,
        # Order validation
        "order_valid":              order_valid,
        "order_rejection_reasons":  order_rejection_reasons or [],
        # Trade geometry
        "sl":       sl,
        "tp":       tp,
        "sl_pts":   sl_pts,
        "tp_pts":   tp_pts,
        "rr_ratio": rr_ratio,
        "lot_size": lot_size,
        "risk_usd": risk_usd,
        # Risk state
        "risk_allowed":       risk_allowed,
        "risk_reason":        risk_reason,
        "daily_pnl":          daily_pnl,
        "trades_today":       trades_today,
        "consecutive_losses": consecutive_losses,
        "cooldown_active":    cooldown_active,
        "cooldown_reason":    cooldown_reason,
        "balance":            balance,
        # Outcome
        "decision":         decision or action,
        "rejection_reason": rejection_reason,
    }

    # Always write to daily log + last_cycle
    _append(_daily_file(), record)
    _write_last_cycle(record)

    # Write to shadow dataset for any cycle that reached signal evaluation
    _shadow_actions = {
        "TRADE_OPENED", "SKIPPED_EXECUTION", "SKIPPED_SIGNAL_FILTER",
        "SKIPPED_DUPLICATE", "SKIPPED_NO_SIGNAL", "SKIPPED_ADAPTIVE",
        "SHADOW_ANALYSIS",
    }
    if action in _shadow_actions and signal not in (None, ""):
        os.makedirs(ANALYTICS_DIR, exist_ok=True)
        _append(SHADOW_DECISIONS_FILE, record)

    return record


def get_recent_cycles(n: int = 50) -> list[dict]:
    """Return the n most recent cycle records from today's log (newest first)."""
    try:
        filepath = _daily_file()
        if not os.path.isfile(filepath):
            return []
        with open(filepath, encoding="utf-8") as f:
            lines = f.readlines()
        results = []
        for line in reversed(lines[-200:]):
            line = line.strip()
            if not line:
                continue
            try:
                results.append(json.loads(line))
            except Exception:
                pass
            if len(results) >= n:
                break
        return results
    except Exception:
        return []


def get_last_cycle() -> dict | None:
    """Return the most recent cycle record, or None if not available."""
    try:
        if os.path.isfile(LAST_CYCLE_FILE):
            with open(LAST_CYCLE_FILE, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return None


def get_last_decision_summary() -> dict:
    """
    Return a compact summary of the latest cycle decision — for the dashboard header.
    """
    cycle = get_last_cycle()
    if not cycle:
        return {"available": False}

    return {
        "available":        True,
        "ts":               cycle.get("ts"),
        "action":           cycle.get("action"),
        "signal":           cycle.get("signal"),
        "decision":         cycle.get("decision"),
        "rejection_reason": cycle.get("rejection_reason"),
        "setup_score":      cycle.get("setup_score"),
        "setup_grade":      cycle.get("setup_grade"),
        "signal_score":     cycle.get("signal_score"),
        "signal_block_reasons": cycle.get("signal_block_reasons", []),
        "regime":           cycle.get("regime"),
        "volatility":       cycle.get("volatility"),
        "regime_label":     cycle.get("regime_label"),
        "strategy":         cycle.get("strategy_display") or cycle.get("strategy"),
        "price":            cycle.get("price"),
        "spread_pts":       cycle.get("spread_pts"),
        "atr":              cycle.get("atr"),
        "rsi_5m":           cycle.get("rsi_5m"),
        "session":          cycle.get("session"),
        "adaptive_mode":    cycle.get("adaptive_mode"),
        "exec_reason":      cycle.get("exec_reason"),
    }
