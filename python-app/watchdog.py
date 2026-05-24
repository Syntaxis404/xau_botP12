"""
watchdog.py
───────────
Persistent monitoring loop for the XAUUSD bot — with safe-boot diagnostics.

Safe boot sequence:
  STARTING      → process launched, stdlib only
  CONNECTING    → loading modules one-by-one (each step logged)
  RUNNING       → all systems up, entering trading loop
  CRASHED       → unrecoverable startup failure (full traceback saved)

Each phase transition is written to trades/runtime_state.json immediately
using stdlib-only code so the dashboard always sees current state even when
a module import crashes.

Full Python tracebacks are saved to:
  logs/runtime_crash.log   (plain text, readable in dashboard)
  logs/crash_log.jsonl     (JSONL, parseable by get_recent_crashes())

Dashboard control commands (written via the API to trades/bot_control.json):
  running        — normal operation (default)
  paused         — skip trading cycles, keep loop alive
  stop           — clean shutdown
  emergency_stop — exit immediately
"""

# ── Stdlib-only bootstrap (must be first — no project imports here) ────────────
import sys
import os
import json
import time
import signal
import traceback
from datetime import datetime, timezone

# Ensure python-app/ is on the path
_BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if _BOT_DIR not in sys.path:
    sys.path.insert(0, _BOT_DIR)

_TRADES_DIR          = os.path.join(_BOT_DIR, "trades")
_LOGS_DIR            = os.path.join(_BOT_DIR, "logs")
_RUNTIME_STATE_FILE  = os.path.join(_TRADES_DIR, "runtime_state.json")
_RUNTIME_CRASH_LOG   = os.path.join(_LOGS_DIR, "runtime_crash.log")
_CRASH_LOG_JSONL     = os.path.join(_LOGS_DIR, "crash_log.jsonl")

os.makedirs(_TRADES_DIR, exist_ok=True)
os.makedirs(_LOGS_DIR,   exist_ok=True)


def _now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _write_phase_raw(phase: str, detail: str = "") -> None:
    """
    Write startup phase to runtime_state.json using stdlib only.
    Safe to call before ANY project module is imported.
    """
    try:
        # Read existing state if present
        state: dict = {}
        try:
            with open(_RUNTIME_STATE_FILE) as _f:
                state = json.load(_f)
        except Exception:
            pass

        state["startup_phase"] = phase
        state.setdefault("startup_log", [])
        state["startup_log"].append({
            "time":   _now_str(),
            "phase":  phase,
            "detail": detail,
        })
        state["startup_log"] = state["startup_log"][-50:]

        # status should reflect phase
        if phase == "RUNNING":
            state["status"] = "running"
        elif phase == "CRASHED":
            state["status"] = "crashed"
        elif phase in ("STARTING", "CONNECTING"):
            state.setdefault("status", "starting")
            if state.get("status") not in ("crashed", "running"):
                state["status"] = "starting"

        _tmp = _RUNTIME_STATE_FILE + ".tmp"
        with open(_tmp, "w") as _f:
            json.dump(state, _f, indent=2)
        os.replace(_tmp, _RUNTIME_STATE_FILE)
    except Exception as _e:
        print(f"[WATCHDOG] _write_phase_raw failed: {_e}")


def _write_crash_raw(phase: str, exc: Exception, tb: str) -> None:
    """
    Write crash details to runtime_state.json and logs/runtime_crash.log.
    Uses stdlib only — safe to call when project modules are unavailable.
    """
    now = _now_str()
    err_type = type(exc).__name__
    err_msg  = str(exc) or err_type

    print(f"\n{'='*60}")
    print(f"[WATCHDOG] STARTUP CRASH in phase: {phase}")
    print(f"[WATCHDOG] {err_type}: {err_msg}")
    print(f"[WATCHDOG] Full traceback:")
    print(tb)
    print(f"{'='*60}\n")

    # ── 1. Write to runtime_state.json ────────────────────────────────────────
    try:
        state: dict = {}
        try:
            with open(_RUNTIME_STATE_FILE) as _f:
                state = json.load(_f)
        except Exception:
            pass

        state["status"]         = "crashed"
        state["startup_phase"]  = "CRASHED"
        state["startup_error"]  = f"[{phase}] {err_type}: {err_msg}"
        state["startup_traceback"] = tb[:4000]
        state["last_crash_at"]  = now
        state["last_crash_reason"] = f"Startup crash in {phase}: {err_msg[:200]}"
        state["total_crashes"]  = state.get("total_crashes", 0) + 1

        _log = state.setdefault("startup_log", [])
        _log.append({"time": now, "phase": "CRASHED", "detail": f"{err_type}: {err_msg}"})
        state["startup_log"] = _log[-50:]

        _evs = state.setdefault("recovery_events", [])
        _evs.append({
            "timestamp": now,
            "type":      "CRASH",
            "message":   f"Startup crash in {phase}: {err_msg[:120]}",
        })
        state["recovery_events"] = _evs[-50:]

        _tmp = _RUNTIME_STATE_FILE + ".tmp"
        with open(_tmp, "w") as _f:
            json.dump(state, _f, indent=2)
        os.replace(_tmp, _RUNTIME_STATE_FILE)
    except Exception as _e2:
        print(f"[WATCHDOG] Failed to write crash to runtime_state: {_e2}")

    # ── 2. Write to logs/runtime_crash.log (plain text) ───────────────────────
    try:
        with open(_RUNTIME_CRASH_LOG, "a") as _f:
            _f.write(f"\n{'='*60}\n")
            _f.write(f"CRASH  {now}\n")
            _f.write(f"Phase: {phase}\n")
            _f.write(f"Error: {err_type}: {err_msg}\n")
            _f.write(f"{'─'*60}\n")
            _f.write(tb)
            _f.write(f"{'='*60}\n")
    except Exception as _e3:
        print(f"[WATCHDOG] Failed to write runtime_crash.log: {_e3}")

    # ── 3. Append to crash_log.jsonl ──────────────────────────────────────────
    try:
        entry = json.dumps({
            "time":      now,
            "context":   f"startup/{phase}",
            "error":     err_type,
            "message":   err_msg[:500],
            "traceback": tb,
        })
        with open(_CRASH_LOG_JSONL, "a") as _f:
            _f.write(entry + "\n")
    except Exception:
        pass


# ── Configuration ──────────────────────────────────────────────────────────────

CYCLE_SECONDS      = int(os.getenv("CYCLE_SECONDS", "300"))
RETRY_DELAY        = int(os.getenv("RETRY_DELAY",   "30"))
PAUSE_POLL_SECONDS = 30
MAX_RETRIES_WARN   = 5
CRITICAL_THRESHOLD = 10

# ── Shutdown flag ──────────────────────────────────────────────────────────────

_shutdown = False


def _handle_signal(signum, frame):
    global _shutdown
    _shutdown = True
    print(f"[WATCHDOG] Signal {signum} received — initiating clean shutdown...")


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT,  _handle_signal)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _sleep_interruptible(seconds: float) -> None:
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(1.0, seconds - elapsed))
        elapsed += 1.0


def _sleep_with_control_check(seconds: float, get_cmd_fn) -> None:
    global _shutdown
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(5.0, seconds - elapsed))
        elapsed += 5.0
        if not _shutdown:
            try:
                cmd = get_cmd_fn()
            except Exception:
                cmd = "running"
            if cmd != "running":
                break


# ── Cycle runner ───────────────────────────────────────────────────────────────

def _run_cycle(runtime: dict, monitor, paper_trading_mod, log_crash_fn,
               save_runtime_fn, record_crash_fn, record_health_fn,
               record_last_cycle_fn, record_recovery_fn, get_recent_crashes_fn,
               send_message_fn, format_uptime_fn) -> bool:
    if monitor and monitor.is_safe_mode():
        state = monitor.get_state()
        reason = state.get("safe_mode_reason", "unknown")
        print(f"[WATCHDOG] ⚡ SAFE MODE ACTIVE — skipping cycle. Reason: {reason}")
        record_health_fn(runtime, ok=False, note=f"Skipped (SAFE MODE): {reason[:100]}")
        return False

    try:
        paper_trading_mod.main()

        was_failing = runtime.get("consecutive_failures", 0) > 0
        record_health_fn(runtime, ok=True, note="cycle OK")
        record_last_cycle_fn(runtime)
        if monitor:
            monitor.record_cycle_ok()

        if was_failing:
            record_recovery_fn(runtime, "Cycle completed successfully after failures")
            try:
                send_message_fn(
                    f"✅ BOT RECOVERED\n\n"
                    f"⏰ Time:   {_now_str()}\n"
                    f"🔄 Run #:  {runtime['restart_count']}\n"
                    f"📊 Total crashes: {runtime['total_crashes']}\n\n"
                    f"The bot has resumed normal operation."
                )
            except Exception:
                pass
        return True

    except Exception as e:
        err_str = str(e) or type(e).__name__
        tb_str  = traceback.format_exc()
        print(f"[WATCHDOG] Cycle error: {err_str}\n{tb_str}")

        # Save full traceback to runtime_crash.log
        try:
            with open(_RUNTIME_CRASH_LOG, "a") as _f:
                _f.write(f"\n{'='*60}\n")
                _f.write(f"CYCLE CRASH  {_now_str()}\n")
                _f.write(f"Error: {type(e).__name__}: {err_str}\n")
                _f.write(f"{'─'*60}\n")
                _f.write(tb_str)
                _f.write(f"{'='*60}\n")
        except Exception:
            pass

        log_crash_fn(e, context="paper_trading_cycle")
        record_crash_fn(runtime, err_str)
        record_health_fn(runtime, ok=False, note=err_str[:120])
        save_runtime_fn(runtime)
        if monitor:
            monitor.record_cycle_fail(err_str)

        failures = runtime.get("consecutive_failures", 0)

        if failures == 1:
            try:
                send_message_fn(
                    f"⚠️ BOT CYCLE FAILED — Retrying\n\n"
                    f"⏰ Time:   {_now_str()}\n"
                    f"❌ Error:  {err_str[:250]}\n"
                    f"🔁 Retry in {RETRY_DELAY}s\n\n"
                    f"⏱ Uptime: {format_uptime_fn(runtime)}"
                )
            except Exception:
                pass
        elif failures == MAX_RETRIES_WARN:
            try:
                recent = get_recent_crashes_fn(3)
                errors = "\n".join(f"  • {c['error']}: {c['message'][:80]}" for c in recent)
                send_message_fn(
                    f"🚨 BOT REPEATED FAILURES ({failures} in a row)\n\n"
                    f"⏰ Time:   {_now_str()}\n"
                    f"📊 Recent errors:\n{errors}\n\n"
                    f"📈 Total crashes: {runtime['total_crashes']}\n"
                    f"⏱ Uptime: {format_uptime_fn(runtime)}\n\n"
                    f"The bot is still running and retrying automatically."
                )
            except Exception:
                pass

        return False


# ── Main entry point ───────────────────────────────────────────────────────────

def main():
    global _shutdown

    print(f"[WATCHDOG] XAUUSD bot watchdog starting at {_now_str()}")
    _write_phase_raw("STARTING", "Watchdog process launched")

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 1: Environment repair (optional — stdlib only)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 1/8: Loading env_repair")
    print("[WATCHDOG] [1/8] Loading env_repair...")
    try:
        from env_repair import repair_environment
        repair_environment()
        print("[WATCHDOG] [1/8] env_repair OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        print(f"[WATCHDOG] [1/8] env_repair warning (non-fatal): {_e}")
        # env_repair is optional — continue

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 2: Core runtime state module (REQUIRED — crash if missing)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 2/8: Loading runtime_state")
    print("[WATCHDOG] [2/8] Loading runtime_state...")
    try:
        from runtime_state import (
            load_runtime_state, save_runtime_state,
            record_startup, record_crash, record_recovery,
            record_health_check, record_shutdown, record_paused,
            record_resumed, record_last_cycle, record_startup_phase,
            record_startup_error, format_uptime, get_health_summary,
        )
        print("[WATCHDOG] [2/8] runtime_state OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("runtime_state", _e, _tb)
        sys.exit(1)

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 3: Config (REQUIRED)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 3/8: Loading config")
    print("[WATCHDOG] [3/8] Loading config...")
    try:
        import config  # noqa: F401 — validates all settings
        print("[WATCHDOG] [3/8] config OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("config", _e, _tb)
        sys.exit(1)

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 4: Crash logger (optional but important)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 4/8: Loading crash_logger")
    print("[WATCHDOG] [4/8] Loading crash_logger...")
    log_crash_fn        = None
    get_recent_crashes_fn = None
    try:
        from crash_logger import log_crash, get_recent_crashes
        log_crash_fn          = log_crash
        get_recent_crashes_fn = get_recent_crashes
        print("[WATCHDOG] [4/8] crash_logger OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("crash_logger", _e, _tb)
        # Non-fatal: define stubs
        def log_crash_fn(e, context=""): pass
        def get_recent_crashes_fn(n=5): return []
        print(f"[WATCHDOG] [4/8] crash_logger unavailable (stub): {_e}")

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 5: Telegram (optional — bot works without it)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 5/8: Loading telegram_bot")
    print("[WATCHDOG] [5/8] Loading telegram_bot...")
    send_message_fn = None
    try:
        from telegram_bot import send_message
        send_message_fn = send_message
        print("[WATCHDOG] [5/8] telegram_bot OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("telegram_bot", _e, _tb)
        def send_message_fn(msg): return {"ok": False, "error": "telegram unavailable"}
        print(f"[WATCHDOG] [5/8] telegram_bot unavailable (stub): {_e}")

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 6: Bot control + diagnostics (optional)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 6/8: Loading bot_control + diagnostics")
    print("[WATCHDOG] [6/8] Loading bot_control + diagnostics...")
    load_control_fn  = None
    get_command_fn   = None
    run_diag_fn      = None
    write_health_fn  = None
    try:
        from bot_control import load_control, get_command
        load_control_fn = load_control
        get_command_fn  = get_command
        print("[WATCHDOG] [6/8] bot_control OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("bot_control", _e, _tb)
        def load_control_fn(): return {"command": "running"}
        def get_command_fn(): return "running"
        print(f"[WATCHDOG] [6/8] bot_control unavailable (stub): {_e}")

    try:
        from diagnostics import run_startup_diagnostics
        run_diag_fn = run_startup_diagnostics
    except Exception as _e:
        print(f"[WATCHDOG] [6/8] diagnostics unavailable: {_e}")

    try:
        from config_health import write_health
        write_health_fn = write_health
    except Exception as _e:
        print(f"[WATCHDOG] [6/8] config_health unavailable: {_e}")

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 7: Stability monitor (optional)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 7/8: Loading StabilityMonitor")
    print("[WATCHDOG] [7/8] Loading StabilityMonitor...")
    monitor = None
    try:
        from stability_monitor import StabilityMonitor
        monitor = StabilityMonitor()
        monitor.mark_watchdog_alive()
        monitor.update_heartbeat(force=True)
        print("[WATCHDOG] [7/8] StabilityMonitor OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("StabilityMonitor", _e, _tb)
        print(f"[WATCHDOG] [7/8] StabilityMonitor unavailable (stub): {_e}")

    # ──────────────────────────────────────────────────────────────────────────
    # PHASE 8: Paper trading + MT5 (REQUIRED for trading cycles)
    # ──────────────────────────────────────────────────────────────────────────
    _write_phase_raw("CONNECTING", "Step 8/8: Loading paper_trading + mt5_connector")
    print("[WATCHDOG] [8/8] Loading paper_trading + mt5_connector...")
    paper_trading_mod = None
    mt5_connector_mod = None

    try:
        import paper_trading
        paper_trading_mod = paper_trading
        print("[WATCHDOG] [8/8] paper_trading OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("paper_trading", _e, _tb)
        # FATAL — without paper_trading we cannot run cycles
        # Write full crash and exit cleanly (no silent sys.exit)
        print(f"[WATCHDOG] [8/8] FATAL: paper_trading failed to import: {_e}")
        print("[WATCHDOG] Cannot start without paper_trading. Exiting.")
        raise RuntimeError(f"paper_trading import failed: {_e}") from _e

    try:
        import mt5_connector
        mt5_connector_mod = mt5_connector
        print("[WATCHDOG] [8/8] mt5_connector OK")
    except Exception as _e:
        _tb = traceback.format_exc()
        _write_crash_raw("mt5_connector", _e, _tb)
        print(f"[WATCHDOG] [8/8] mt5_connector unavailable (simulation mode): {_e}")

    # ──────────────────────────────────────────────────────────────────────────
    # All modules loaded — now initialize state
    # ──────────────────────────────────────────────────────────────────────────

    # Run startup diagnostics
    diag = None
    if run_diag_fn:
        try:
            diag = run_diag_fn()
            print("[WATCHDOG] Startup diagnostics complete")
        except Exception as _e:
            print(f"[WATCHDOG] Diagnostics error (non-fatal): {_e}")

    # Config health
    if write_health_fn:
        try:
            write_health_fn()
            print("[WATCHDOG] Config health written")
        except Exception as _e:
            print(f"[WATCHDOG] Config health error (non-fatal): {_e}")

    # Load / create runtime state
    runtime = load_runtime_state()
    record_startup(runtime)
    save_runtime_state(runtime)

    # ─── Mark RUNNING ─────────────────────────────────────────────────────────
    _write_phase_raw("RUNNING", "All modules loaded — entering trading loop")
    print(f"[WATCHDOG] ✅ All subsystems online — entering main loop")

    # Send startup Telegram alert
    try:
        prev_runs    = runtime["restart_count"]
        prev_crashes = runtime["total_crashes"]
        history = (
            f"🆕 First run — no prior crash history.\n" if prev_runs <= 1
            else f"🔄 Run #{prev_runs}  •  💥 Lifetime crashes: {prev_crashes}\n"
        )
        send_message_fn(
            f"🤖 XAUUSD BOT ONLINE\n"
            f"{'─'*28}\n"
            f"⏰ Started:   {_now_str()}\n"
            f"💰 Mode:      Paper Trading\n"
            f"🔁 Cycle:     Every {CYCLE_SECONDS // 60} min\n"
            f"🛡 Stability: Monitor {'active' if monitor else 'unavailable'}\n"
            f"{'─'*28}\n"
            f"{history}"
            f"✅ Monitoring active — dashboard is live.\n"
        )
        if monitor:
            monitor.record_telegram_ok()
    except Exception as _e:
        print(f"[WATCHDOG] Startup alert failed (non-fatal): {_e}")
        if monitor:
            try:
                monitor.record_telegram_fail(str(_e))
            except Exception:
                pass

    print(f"[WATCHDOG] Loop started — cycle every {CYCLE_SECONDS}s, retry after {RETRY_DELAY}s")

    _last_cmd = "running"

    # ──────────────────────────────────────────────────────────────────────────
    # MAIN LOOP
    # ──────────────────────────────────────────────────────────────────────────
    while not _shutdown:
        # 1. Mark watchdog alive
        if monitor:
            try:
                monitor.mark_watchdog_alive()
            except Exception:
                pass

        # 2. Check safe-mode auto-clear
        if monitor:
            try:
                cleared = monitor.maybe_auto_clear_safe_mode()
                if cleared:
                    print(f"[WATCHDOG] Safe mode auto-cleared at {_now_str()}")
                    try:
                        send_message_fn(
                            f"✅ SAFE MODE AUTO-CLEARED\n\n"
                            f"⏰ Time: {_now_str()}\n"
                            f"The bot has resumed normal operation."
                        )
                    except Exception:
                        pass
            except Exception as _e:
                print(f"[WATCHDOG] Safe mode check error: {_e}")

        # 3. Update heartbeat
        if monitor:
            try:
                monitor.update_heartbeat()
            except Exception as _e:
                print(f"[WATCHDOG] Heartbeat error: {_e}")

        # 4. Read control command
        try:
            ctrl = load_control_fn()
            cmd  = ctrl.get("command", "running")
        except Exception:
            cmd = "running"

        # 5. React to command transitions
        if cmd != _last_cmd:
            _on_command_change(_last_cmd, cmd, runtime,
                               save_runtime_state, send_message_fn,
                               record_paused, record_resumed, record_shutdown,
                               format_uptime)
            _last_cmd = cmd
            save_runtime_state(runtime)

        # 6. Stop / emergency stop
        if cmd in ("stop", "emergency_stop") or _shutdown:
            _shutdown = True
            break

        # 7. Paused
        if cmd == "paused":
            print(f"[WATCHDOG] Paused — holding at {_now_str()}")
            _sleep_with_control_check(PAUSE_POLL_SECONDS, get_command_fn)
            continue

        # 8. Running — execute one trading cycle
        cycle_start = time.time()
        success = _run_cycle(
            runtime, monitor, paper_trading_mod,
            log_crash_fn, save_runtime_state,
            record_crash, record_health_check,
            record_last_cycle, record_recovery,
            get_recent_crashes_fn, send_message_fn, format_uptime,
        )

        save_runtime_state(runtime)

        # 9. Wait until next cycle (or retry delay on failure)
        cycle_elapsed = time.time() - cycle_start
        wait = max(0.0, (CYCLE_SECONDS if success else RETRY_DELAY) - cycle_elapsed)
        if wait > 0:
            _sleep_with_control_check(wait, get_command_fn)

    # ─── Clean shutdown ────────────────────────────────────────────────────────
    record_shutdown(runtime)
    save_runtime_state(runtime)
    print(f"[WATCHDOG] Clean shutdown at {_now_str()}")

    try:
        send_message_fn(
            f"🛑 XAUUSD BOT STOPPED\n\n"
            f"⏰ Time:   {_now_str()}\n"
            f"⏱ Uptime: {format_uptime(runtime)}\n"
            f"💬 By:     Dashboard control\n\n"
            f"The bot shut down cleanly.\n"
            f"Restart it from the dashboard when ready."
        )
    except Exception:
        pass


def _on_command_change(old_cmd, new_cmd, runtime,
                       save_runtime_fn, send_message_fn,
                       record_paused_fn, record_resumed_fn, record_shutdown_fn,
                       format_uptime_fn):
    if new_cmd == "paused":
        record_paused_fn(runtime)
        print(f"[WATCHDOG] Bot PAUSED at {_now_str()}")
        try:
            send_message_fn(
                f"⏸ XAUUSD BOT PAUSED\n\n"
                f"⏰ Time:   {_now_str()}\n"
                f"⏱ Uptime: {format_uptime_fn(runtime)}\n"
                f"Trading cycles suspended."
            )
        except Exception:
            pass
    elif new_cmd == "running" and old_cmd == "paused":
        record_resumed_fn(runtime)
        print(f"[WATCHDOG] Bot RESUMED at {_now_str()}")
        try:
            send_message_fn(
                f"▶️ XAUUSD BOT RESUMED\n\n"
                f"⏰ Time:   {_now_str()}\n"
                f"⏱ Uptime: {format_uptime_fn(runtime)}\n"
                f"Trading cycles resumed."
            )
        except Exception:
            pass
    elif new_cmd in ("stop", "emergency_stop"):
        label = "EMERGENCY STOP" if new_cmd == "emergency_stop" else "STOP"
        icon  = "🆘" if new_cmd == "emergency_stop" else "🛑"
        print(f"[WATCHDOG] {label} requested at {_now_str()}")
        record_shutdown_fn(runtime)
        save_runtime_fn(runtime)
        try:
            send_message_fn(
                f"{icon} XAUUSD BOT {label}\n\n"
                f"⏰ Time:   {_now_str()}\n"
                f"⏱ Uptime: {format_uptime_fn(runtime)}\n"
                f"Bot stopped via dashboard."
            )
        except Exception:
            pass


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as _top_err:
        _top_tb = traceback.format_exc()
        _write_crash_raw("top_level", _top_err, _top_tb)
        print(f"[WATCHDOG] FATAL top-level exception: {_top_err}")
        sys.exit(1)
