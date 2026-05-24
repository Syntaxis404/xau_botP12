"""
event_logger.py
───────────────
Structured runtime event logging for observability and debugging.

Events are written to:
  logs/events/YYYY-MM-DD.jsonl  — append-only daily event file
  trades/activity_log.json      — rolling ring-buffer (last 200) for dashboard

Event schema:
  ts          — ISO UTC timestamp
  ts_epoch    — unix timestamp float
  event_type  — category string (see EVENT_TYPES below)
  level       — "info" | "warning" | "error" | "success"
  title       — short one-line description
  detail      — longer detail (optional)
  data        — arbitrary JSON payload (optional)

EVENT_TYPES:
  startup, shutdown, restart
  cycle_start, cycle_end
  trade_opened, trade_closed
  signal_blocked, no_signal
  risk_blocked, cooldown_activated, cooldown_expired
  mt5_connected, mt5_disconnected, mt5_sync
  telegram_sent, telegram_failed
  strategy_selected, strategy_disabled, strategy_recovered
  adaptive_mode_change
  crash, recovery
  watchdog_heartbeat
  order_validation_failed
  shadow_analysis
  config_loaded
"""

import json
import os
from datetime import datetime, timezone

from config import LOGS_DIR, TRADES_DIR

EVENTS_DIR         = os.path.join(LOGS_DIR,   "events")
ACTIVITY_LOG_FILE  = os.path.join(TRADES_DIR, "activity_log.json")
MAX_ACTIVITY_ITEMS = 200   # ring-buffer size for dashboard


def _now() -> tuple[str, float]:
    dt = datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.timestamp()


def _daily_file() -> str:
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    os.makedirs(EVENTS_DIR, exist_ok=True)
    return os.path.join(EVENTS_DIR, f"{date}.jsonl")


def _load_activity_log() -> list:
    if os.path.isfile(ACTIVITY_LOG_FILE):
        try:
            with open(ACTIVITY_LOG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_activity_log(events: list) -> None:
    tmp = ACTIVITY_LOG_FILE + ".tmp"
    try:
        os.makedirs(TRADES_DIR, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(events, f, indent=2, default=str)
        os.replace(tmp, ACTIVITY_LOG_FILE)
    except Exception as e:
        print(f"[event_logger] activity_log write failed: {e}")


def log_event(
    event_type: str,
    title: str,
    detail: str = "",
    level: str = "info",
    data: dict | None = None,
) -> dict:
    """
    Log a runtime event to both the daily file and activity_log.json.

    Args:
        event_type: Category string (e.g. "startup", "trade_opened", "crash").
        title:      Short human-readable summary.
        detail:     Longer description (optional).
        level:      "info" | "warning" | "error" | "success"
        data:       Any additional structured data.

    Returns the event record dict.
    """
    ts, epoch = _now()

    record = {
        "ts":         ts,
        "ts_epoch":   epoch,
        "event_type": event_type,
        "level":      level,
        "title":      title,
        "detail":     detail or "",
        "data":       data or {},
    }

    # Write to daily event log
    try:
        with open(_daily_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str) + "\n")
    except Exception as e:
        print(f"[event_logger] daily write failed: {e}")

    # Update rolling activity_log.json for dashboard
    try:
        events = _load_activity_log()
        events.append(record)
        events = events[-MAX_ACTIVITY_ITEMS:]
        _save_activity_log(events)
    except Exception as e:
        print(f"[event_logger] activity_log update failed: {e}")

    return record


# ── Typed convenience helpers ─────────────────────────────────────────────────

def log_startup(version: str = "", config_summary: str = "") -> None:
    log_event("startup", "Bot started",
              detail=f"Version: {version}" if version else "Watchdog started",
              level="success",
              data={"config_summary": config_summary})


def log_shutdown(reason: str = "normal", uptime_str: str = "") -> None:
    log_event("shutdown", "Bot stopped",
              detail=reason,
              level="info",
              data={"uptime": uptime_str})


def log_restart(attempt: int = 0, reason: str = "") -> None:
    log_event("restart", f"Bot restarting (attempt #{attempt})",
              detail=reason,
              level="warning",
              data={"attempt": attempt})


def log_crash(error: str, context: str = "", traceback: str = "") -> None:
    log_event("crash", f"Crash: {error[:100]}",
              detail=context,
              level="error",
              data={"error": error, "context": context, "traceback": traceback[:1000]})


def log_recovery(after_failures: int = 0) -> None:
    log_event("recovery", f"Recovered after {after_failures} failure(s)",
              level="success",
              data={"failures_before": after_failures})


def log_cycle_start(cycle_num: int = 0, price: float | None = None) -> None:
    log_event("cycle_start", f"Cycle #{cycle_num} started",
              level="info",
              data={"cycle": cycle_num, "price": price})


def log_trade_opened(trade_id: int, signal: str, price: float,
                     sl: float, tp: float, lot: float, strategy: str = "") -> None:
    rr = None
    try:
        sl_d = abs(price - sl)
        tp_d = abs(price - tp)
        if sl_d > 0:
            rr = round(tp_d / sl_d, 2)
    except Exception:
        pass
    log_event("trade_opened",
              f"{'🟢 BUY' if signal=='BUY' else '🔴 SELL'} #{trade_id} @ {price}",
              detail=f"SL={sl}  TP={tp}  Lot={lot}  RR={rr}  Strategy={strategy}",
              level="success",
              data={"id": trade_id, "signal": signal, "price": price,
                    "sl": sl, "tp": tp, "lot": lot, "rr": rr, "strategy": strategy})


def log_trade_closed(trade_id: int, result: str, pnl_usd: float,
                     close_price: float, holding_min: float | None = None) -> None:
    level = "success" if result == "WIN" else "error"
    sign  = "+" if pnl_usd >= 0 else ""
    log_event("trade_closed",
              f"{'✅ WIN' if result=='WIN' else '❌ LOSS'} #{trade_id}  {sign}${pnl_usd}",
              detail=f"Close={close_price}  Hold={holding_min}min",
              level=level,
              data={"id": trade_id, "result": result, "pnl_usd": pnl_usd,
                    "close_price": close_price, "holding_min": holding_min})


def log_signal_blocked(signal: str, reasons: list, score: int = 0) -> None:
    log_event("signal_blocked",
              f"{signal} blocked by signal filter",
              detail="; ".join(reasons[:3]),
              level="warning",
              data={"signal": signal, "reasons": reasons, "score": score})


def log_risk_blocked(reason: str) -> None:
    log_event("risk_blocked", f"Risk protection active",
              detail=reason,
              level="warning",
              data={"reason": reason})


def log_cooldown_activated(reason: str, duration_min: float = 0,
                            expires_at: str = "") -> None:
    log_event("cooldown_activated",
              f"Cooldown activated: {reason[:60]}",
              detail=f"Duration: {duration_min:.0f}min  Expires: {expires_at}",
              level="warning",
              data={"reason": reason, "duration_min": duration_min,
                    "expires_at": expires_at})


def log_cooldown_expired() -> None:
    log_event("cooldown_expired", "Cooldown expired — trading resumed",
              level="success")


def log_mt5_event(event: str, detail: str = "", ok: bool = True) -> None:
    log_event("mt5_sync" if ok else "mt5_disconnected",
              f"MT5: {event}",
              detail=detail,
              level="info" if ok else "warning")


def log_telegram_event(ok: bool, detail: str = "") -> None:
    log_event("telegram_sent" if ok else "telegram_failed",
              "Telegram alert sent" if ok else "Telegram alert failed",
              detail=detail,
              level="info" if ok else "warning")


def log_strategy_event(event: str, strategy: str, detail: str = "") -> None:
    """Events: selected, disabled, recovered, warning."""
    type_map = {
        "selected":  ("strategy_selected",  "info"),
        "disabled":  ("strategy_disabled",  "warning"),
        "recovered": ("strategy_recovered", "success"),
        "warning":   ("strategy_warning",   "warning"),
    }
    ev_type, level = type_map.get(event, ("strategy_event", "info"))
    log_event(ev_type, f"Strategy {event}: {strategy}",
              detail=detail, level=level,
              data={"strategy": strategy, "event": event})


def log_adaptive_mode_change(old_mode: str, new_mode: str, reason: str = "") -> None:
    log_event("adaptive_mode_change",
              f"Adaptive mode: {old_mode} → {new_mode}",
              detail=reason,
              level="warning" if new_mode in ("MINIMAL", "SAFE") else "info",
              data={"old": old_mode, "new": new_mode, "reason": reason})


def log_order_validation_failed(signal: str, reasons: list) -> None:
    log_event("order_validation_failed",
              f"Order rejected: {signal}",
              detail="; ".join(reasons[:3]),
              level="warning",
              data={"signal": signal, "reasons": reasons})


def get_recent_events(n: int = 50) -> list:
    """Return the n most recent events from today's log."""
    try:
        filepath = _daily_file()
        if not os.path.isfile(filepath):
            return _load_activity_log()[-n:]
        with open(filepath, encoding="utf-8") as f:
            lines = f.readlines()
        results = []
        for line in reversed(lines[-300:]):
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
        return _load_activity_log()[-n:]
