"""
runtime_state.py
────────────────
Persistent runtime state for the watchdog monitoring loop.

Tracks uptime, restart count, recovery events, health checks,
startup phases, and crash diagnostics.
State is stored in trades/runtime_state.json so it survives process
restarts and lets the dashboard show live health information.
"""

import json
import os
from datetime import datetime, timezone

from config import TRADES_DIR

RUNTIME_STATE_FILE = os.path.join(TRADES_DIR, "runtime_state.json")
MAX_EVENTS = 50    # max recovery events to keep in memory
MAX_HEALTH = 100   # max health check entries to keep


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


def _defaults() -> dict:
    return {
        "status":               "starting",
        "startup_phase":        "STARTING",
        "startup_error":        None,
        "startup_traceback":    None,
        "startup_log":          [],
        "start_time":           None,
        "start_timestamp":      None,
        "stop_timestamp":       None,
        "restart_count":        0,
        "total_crashes":        0,
        "last_crash_at":        None,
        "last_crash_reason":    None,
        "consecutive_failures": 0,
        "last_healthy_at":      None,
        "last_cycle_at":        None,
        "paused_at":            None,
        "recovery_events":      [],
        "health_checks":        [],
    }


# ── Load / Save ───────────────────────────────────────────────────────────────

def load_runtime_state() -> dict:
    """Load runtime state from disk, back-filling any missing keys."""
    state = _defaults()
    if os.path.isfile(RUNTIME_STATE_FILE):
        try:
            with open(RUNTIME_STATE_FILE) as f:
                saved = json.load(f)
            for k, v in state.items():
                saved.setdefault(k, v)
            return saved
        except Exception:
            pass
    return state


def save_runtime_state(state: dict) -> None:
    """
    Persist runtime state to disk using an atomic write.

    Writes to a .tmp file first, then os.replace() to swap atomically.
    This prevents the Node.js API from reading a partially written file
    during long json.dump() calls.
    """
    tmp = RUNTIME_STATE_FILE + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp, RUNTIME_STATE_FILE)
    except Exception:
        try:
            with open(RUNTIME_STATE_FILE, "w") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass
        try:
            os.unlink(tmp)
        except Exception:
            pass


# ── State mutation helpers ────────────────────────────────────────────────────

def record_startup(state: dict) -> None:
    """Mark a new startup — increments restart counter and resets failures."""
    now = _now()
    state["status"]               = "running"
    state["startup_phase"]        = "RUNNING"
    state["startup_error"]        = None
    state["startup_traceback"]    = None
    state["start_time"]           = now
    state["start_timestamp"]      = _now_ts()
    state["restart_count"]       += 1
    state["consecutive_failures"] = 0
    state["last_healthy_at"]      = now
    state["paused_at"]            = None
    _add_event(state, "startup",
               f"Bot started (run #{state['restart_count']})")


def record_startup_phase(state: dict, phase: str, detail: str = "") -> None:
    """Record a startup phase transition (e.g. STARTING → CONNECTING → RUNNING)."""
    state["startup_phase"] = phase
    log = state.setdefault("startup_log", [])
    log.append({
        "time":   _now(),
        "phase":  phase,
        "detail": detail,
    })
    state["startup_log"] = log[-50:]


def record_startup_error(state: dict, phase: str, error: str, tb: str = "") -> None:
    """Record a startup failure with full traceback."""
    state["status"]            = "crashed"
    state["startup_phase"]     = "CRASHED"
    state["startup_error"]     = f"[{phase}] {error}"
    state["startup_traceback"] = tb[:4000] if tb else None
    state["last_crash_at"]     = _now()
    state["last_crash_reason"] = f"Startup crash in {phase}: {error[:200]}"
    state["total_crashes"]     = state.get("total_crashes", 0) + 1
    _add_event(state, "crash", f"Startup crash in {phase}: {error[:120]}")


def record_crash(state: dict, error: str) -> None:
    """Record a cycle crash — increments crash counters and stores reason."""
    state["status"]               = "recovering"
    state["total_crashes"]       += 1
    state["last_crash_at"]        = _now()
    state["last_crash_reason"]    = error[:300]
    state["consecutive_failures"] += 1
    _add_event(state, "crash", f"Crash #{state['total_crashes']}: {error[:150]}")


def record_recovery(state: dict, note: str = "") -> None:
    """Mark a successful recovery after one or more failures."""
    state["status"]               = "running"
    state["consecutive_failures"] = 0
    state["last_healthy_at"]      = _now()
    _add_event(state, "recovery", note or "Recovered from failure")


def record_health_check(state: dict, ok: bool, note: str = "") -> None:
    """Append a health check result (keeps last MAX_HEALTH entries)."""
    state["health_checks"].append({
        "time":   _now(),
        "status": "ok" if ok else "fail",
        "note":   note,
    })
    state["health_checks"] = state["health_checks"][-MAX_HEALTH:]
    if ok:
        state["last_healthy_at"] = _now()


def record_last_cycle(state: dict) -> None:
    """Record the timestamp of the last successfully completed trading cycle."""
    state["last_cycle_at"] = _now()


def record_paused(state: dict) -> None:
    """Mark the bot as paused by the dashboard."""
    state["status"]    = "paused"
    state["paused_at"] = _now()
    _add_event(state, "paused", "Bot paused via dashboard control")


def record_resumed(state: dict) -> None:
    """Mark the bot as resumed from a dashboard pause."""
    state["status"]          = "running"
    state["paused_at"]       = None
    state["last_healthy_at"] = _now()
    _add_event(state, "resumed", "Bot resumed via dashboard control")


def record_shutdown(state: dict) -> None:
    """Mark a clean shutdown."""
    state["status"]               = "stopped"
    state["stop_timestamp"]       = _now_ts()
    state["consecutive_failures"] = 0
    _add_event(state, "shutdown", "Bot stopped cleanly")


# ── Computed helpers ──────────────────────────────────────────────────────────

def get_uptime_seconds(state: dict) -> float:
    """Seconds since the current process started (0 if unknown)."""
    ts = state.get("start_timestamp")
    if ts is None:
        return 0.0
    return max(0.0, _now_ts() - ts)


def format_uptime(state: dict) -> str:
    """Return uptime as a human-readable string like '2h 34m' or '1d 3h 5m'."""
    secs = int(get_uptime_seconds(state))
    days, rem = divmod(secs, 86400)
    hrs,  rem = divmod(rem, 3600)
    mins, sec = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hrs}h {mins}m"
    if hrs > 0:
        return f"{hrs}h {mins}m"
    return f"{mins}m {sec}s"


def get_health_summary(state: dict) -> dict:
    """
    Return a concise health summary for the dashboard.

    Calculates success rate from the last 20 health checks.
    """
    recent = state["health_checks"][-20:]
    total  = len(recent)
    ok     = sum(1 for h in recent if h["status"] == "ok")
    rate   = round(ok / total * 100, 1) if total else 100.0

    status   = state.get("status", "unknown")
    failures = state.get("consecutive_failures", 0)

    if status == "stopped":
        health = "stopped"
    elif status == "crashed":
        health = "crashed"
    elif status == "paused":
        health = "paused"
    elif failures >= 5:
        health = "critical"
    elif failures >= 2:
        health = "degraded"
    elif status == "recovering":
        health = "recovering"
    else:
        health = "healthy"

    return {
        "health":               health,
        "status":               status,
        "startup_phase":        state.get("startup_phase"),
        "startup_error":        state.get("startup_error"),
        "startup_traceback":    state.get("startup_traceback"),
        "uptime":               format_uptime(state),
        "uptime_seconds":       get_uptime_seconds(state),
        "restart_count":        state.get("restart_count", 0),
        "total_crashes":        state.get("total_crashes", 0),
        "consecutive_failures": failures,
        "success_rate_pct":     rate,
        "last_healthy_at":      state.get("last_healthy_at"),
        "last_crash_at":        state.get("last_crash_at"),
        "last_crash_reason":    state.get("last_crash_reason"),
        "last_cycle_at":        state.get("last_cycle_at"),
        "paused_at":            state.get("paused_at"),
        "recent_events":        state.get("recovery_events", [])[-10:],
    }


# ── Internal helpers ──────────────────────────────────────────────────────────

def _add_event(state: dict, event_type: str, message: str) -> None:
    state["recovery_events"].append({
        "timestamp": _now(),
        "type":      event_type.upper(),
        "message":   message,
    })
    state["recovery_events"] = state["recovery_events"][-MAX_EVENTS:]
