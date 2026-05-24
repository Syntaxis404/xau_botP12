"""
watchdog.py
───────────
Persistent monitoring loop for the XAUUSD bot.

This is the main entry point for long-running deployment.
It wraps paper_trading.main() in a recovery loop that handles:

  - Automatic restart on crash
  - Safe shutdown on SIGTERM / SIGINT
  - MT5 auto-reconnection with backoff and retry counting
  - Startup and post-crash state recovery
  - Runtime stability monitoring (StabilityMonitor)
  - Heartbeat generation (trades/heartbeat.json)
  - Emergency Safe Mode for critical failures
  - Bridge recovery detection
  - Telegram alerts for key lifecycle events

Dashboard control commands (written via the API to trades/bot_control.json):
  running        — normal operation (default)
  paused         — skip trading cycles, keep loop alive
  emergency_stop — exit immediately

Run this for long-running deployments:

    python watchdog.py

The loop fires every CYCLE_SECONDS (default: 5 minutes).
After a crash it retries after RETRY_DELAY seconds.

Environment variables (optional):
    CYCLE_SECONDS  — seconds between cycles (default: 300)
    RETRY_DELAY    — seconds to wait before retrying after a crash (default: 30)
"""

# ── Environment bootstrap (must be first — stdlib only) ────────────────────────
import sys as _sys_boot, os as _os_boot
_sys_boot.path.insert(0, _os_boot.path.dirname(_os_boot.path.abspath(__file__)))
try:
    from env_repair import repair_environment as _repair_env
    _repair_env()
    del _repair_env
except Exception as _bootstrap_err:
    print(f"[ENV] Bootstrap warning: {_bootstrap_err}")
finally:
    del _sys_boot, _os_boot
# ──────────────────────────────────────────────────────────────────────────────

import os
import signal
import time
import traceback
from datetime import datetime, timezone

from runtime_state import (
    load_runtime_state,
    save_runtime_state,
    record_startup,
    record_crash,
    record_recovery,
    record_health_check,
    record_shutdown,
    record_paused,
    record_resumed,
    record_last_cycle,
    format_uptime,
    get_health_summary,
)
from crash_logger import log_crash, get_recent_crashes
from telegram_bot import send_message
from bot_control import load_control, get_command
from diagnostics import run_startup_diagnostics
from stability_monitor import StabilityMonitor
import paper_trading
import mt5_connector

# ── Configuration ─────────────────────────────────────────────────────────────

CYCLE_SECONDS      = int(os.getenv("CYCLE_SECONDS", "300"))   # 5 minutes
RETRY_DELAY        = int(os.getenv("RETRY_DELAY",   "30"))    # 30 seconds
PAUSE_POLL_SECONDS = 30   # how often to re-check control state while paused
MAX_RETRIES_WARN   = 5    # consecutive failures before escalation warning
CRITICAL_THRESHOLD = 10   # consecutive failures before critical alert

# ── Shutdown flag ─────────────────────────────────────────────────────────────

_shutdown = False


def _handle_signal(signum, frame):
    global _shutdown
    _shutdown = True
    print(f"[WATCHDOG] Signal {signum} received — initiating clean shutdown...")


signal.signal(signal.SIGTERM, _handle_signal)
signal.signal(signal.SIGINT,  _handle_signal)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _sleep_interruptible(seconds: float) -> None:
    """Sleep in 1-second increments so SIGTERM is handled quickly."""
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(1.0, seconds - elapsed))
        elapsed += 1.0


def _sleep_with_control_check(seconds: float) -> None:
    """
    Sleep but check the control file every 5 seconds.

    Breaks early if:
      - SIGTERM / SIGINT received (_shutdown flag)
      - Control command changes away from "running"
    """
    global _shutdown
    elapsed = 0.0
    while elapsed < seconds and not _shutdown:
        time.sleep(min(5.0, seconds - elapsed))
        elapsed += 5.0
        if not _shutdown:
            try:
                cmd = get_command()
            except Exception:
                cmd = "running"
            if cmd != "running":
                break


# ── Control command transitions ───────────────────────────────────────────────

def _on_command_change(old_cmd: str, new_cmd: str, runtime: dict) -> None:
    if new_cmd == "paused":
        record_paused(runtime)
        print(f"[WATCHDOG] Bot PAUSED at {_now()} (dashboard control)")
        try:
            send_message(
                f"⏸ XAUUSD BOT PAUSED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"Trading cycles are suspended.\n"
                f"Use the dashboard to resume."
            )
        except Exception as e:
            print(f"[WATCHDOG] Pause alert failed: {e}")

    elif new_cmd == "running" and old_cmd == "paused":
        record_resumed(runtime)
        print(f"[WATCHDOG] Bot RESUMED at {_now()} (dashboard control)")
        try:
            send_message(
                f"▶️ XAUUSD BOT RESUMED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"Trading cycles have resumed normally."
            )
        except Exception as e:
            print(f"[WATCHDOG] Resume alert failed: {e}")

    elif new_cmd == "stop":
        print(f"[WATCHDOG] STOP requested at {_now()} (dashboard control)")
        record_shutdown(runtime)
        save_runtime_state(runtime)
        try:
            send_message(
                f"🛑 XAUUSD BOT STOPPED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"The bot shut down cleanly.\n"
                f"Restart it from the dashboard when ready."
            )
        except Exception as e:
            print(f"[WATCHDOG] Stop alert failed: {e}")

    elif new_cmd == "emergency_stop":
        print(f"[WATCHDOG] EMERGENCY STOP at {_now()} (dashboard control)")
        record_shutdown(runtime)
        save_runtime_state(runtime)
        try:
            send_message(
                f"🆘 EMERGENCY STOP ACTIVATED\n\n"
                f"⏰ Time:   {_now()}\n"
                f"⏱ Uptime: {format_uptime(runtime)}\n"
                f"💬 By:     Dashboard control\n\n"
                f"⚠️ All trading has been halted immediately.\n"
                f"Restart the bot from the dashboard when ready."
            )
        except Exception as e:
            print(f"[WATCHDOG] Emergency stop alert failed: {e}")


# ── MT5 Auto-Reconnect (enhanced) ─────────────────────────────────────────────

def _try_mt5_reconnect(runtime: dict, monitor: StabilityMonitor) -> None:
    """
    Attempt to reconnect to the MT5 terminal with backoff.

    Enhanced version: tracks attempts via StabilityMonitor, applies
    exponential backoff, sends Telegram alerts on success/failure,
    and activates Safe Mode if max retries are exceeded.
    In simulation mode this is a harmless no-op.
    """
    try:
        conn = mt5_connector.connect()
        mode = conn.get("mode", "simulation")

        if mode == "simulation":
            monitor.record_mt5_ok("Simulation mode — no real connection needed")
            return

        attempt_num = monitor.get_mt5_reconnect_attempts() + 1

        # Backoff delay before this attempt
        from stability_monitor import MT5_RECONNECT_BACKOFF_S
        backoff_idx = min(attempt_num - 1, len(MT5_RECONNECT_BACKOFF_S) - 1)
        backoff = MT5_RECONNECT_BACKOFF_S[backoff_idx]
        if attempt_num > 1:
            print(f"[WATCHDOG] MT5 reconnect attempt #{attempt_num} — "
                  f"waiting {backoff}s backoff...")
            _sleep_interruptible(backoff)

        if _shutdown:
            return

        # Re-attempt connection
        conn = mt5_connector.connect()

        if conn["success"]:
            account = conn.get("account", {})
            detail = (f"server={account.get('server','?')} "
                      f"account=#{account.get('login','?')}")
            monitor.record_mt5_reconnect_attempt(success=True, detail=detail)
            monitor.reset_mt5_reconnect_attempts()
            record_health_check(runtime, ok=True, note="MT5 reconnected OK")
            try:
                send_message(
                    f"🔌 MT5 RECONNECTED\n\n"
                    f"⏰ Time:       {_now()}\n"
                    f"🖥 Server:     {account.get('server', '?')}\n"
                    f"💳 Account:    #{account.get('login', '?')}\n"
                    f"🔁 Attempt:    #{attempt_num}\n"
                    f"✅ Connection restored."
                )
            except Exception:
                pass
        else:
            err_msg = conn.get("message", "unknown error")
            monitor.record_mt5_reconnect_attempt(success=False, detail=err_msg)
            record_health_check(runtime, ok=False, note=f"MT5 reconnect failed: {err_msg}")

            from stability_monitor import MT5_RECONNECT_MAX_RETRIES
            if attempt_num >= MT5_RECONNECT_MAX_RETRIES:
                try:
                    send_message(
                        f"🆘 MT5 RECONNECT EXHAUSTED\n\n"
                        f"⏰ Time:       {_now()}\n"
                        f"❌ Error:      {err_msg[:200]}\n"
                        f"🔁 Attempts:   {attempt_num}/{MT5_RECONNECT_MAX_RETRIES}\n\n"
                        f"⚡ SAFE MODE has been activated.\n"
                        f"New operations are blocked until MT5 is restored."
                    )
                except Exception:
                    pass
            else:
                try:
                    send_message(
                        f"⚠️ MT5 RECONNECT FAILED\n\n"
                        f"⏰ Time:       {_now()}\n"
                        f"❌ Error:      {err_msg[:200]}\n"
                        f"🔁 Attempt:    #{attempt_num}/{MT5_RECONNECT_MAX_RETRIES}\n"
                        f"🕐 Next retry after {MT5_RECONNECT_BACKOFF_S[min(attempt_num, len(MT5_RECONNECT_BACKOFF_S)-1)]}s"
                    )
                except Exception:
                    pass

    except Exception as e:
        detail = str(e)
        print(f"[WATCHDOG] MT5 reconnect error: {detail}")
        try:
            monitor.record_mt5_reconnect_attempt(success=False, detail=detail)
        except Exception:
            pass
        record_health_check(runtime, ok=False, note=f"MT5 reconnect exception: {detail}")


# ── Cycle runner ──────────────────────────────────────────────────────────────

def _run_cycle(runtime: dict, monitor: StabilityMonitor) -> bool:
    """
    Execute one paper-trading cycle.

    Returns True on success, False on any exception.
    Also updates the StabilityMonitor with the result.
    """
    # ── Safe Mode check: skip trading if active ───────────────────────────────
    if monitor.is_safe_mode():
        state = monitor.get_state()
        reason = state.get("safe_mode_reason", "unknown")
        print(f"[WATCHDOG] ⚡ SAFE MODE ACTIVE — skipping cycle. Reason: {reason}")
        # Still count as a "skipped" cycle in runtime state
        record_health_check(runtime, ok=False,
                             note=f"Skipped (SAFE MODE): {reason[:100]}")
        return False

    try:
        paper_trading.main()

        # ── Success ──────────────────────────────────────────────────────────
        was_failing = runtime.get("consecutive_failures", 0) > 0
        record_health_check(runtime, ok=True, note="cycle OK")
        record_last_cycle(runtime)
        monitor.record_cycle_ok()

        if was_failing:
            record_recovery(runtime, "Cycle completed successfully after failures")
            send_message(
                f"✅ BOT RECOVERED\n\n"
                f"⏰ Time:    {_now()}\n"
                f"⏱ Uptime:  {format_uptime(runtime)}\n"
                f"🔄 Run #:   {runtime['restart_count']}\n"
                f"📊 Total crashes all-time: {runtime['total_crashes']}\n\n"
                f"The bot has resumed normal operation."
            )
        return True

    except Exception as e:
        # ── Failure ──────────────────────────────────────────────────────────
        err_str = str(e) or type(e).__name__
        tb_str  = traceback.format_exc()
        print(f"[WATCHDOG] Cycle error: {err_str}\n{tb_str}")

        log_crash(e, context="paper_trading_cycle")
        record_crash(runtime, err_str)
        record_health_check(runtime, ok=False, note=err_str[:120])
        save_runtime_state(runtime)
        monitor.record_cycle_fail(err_str)

        failures = runtime.get("consecutive_failures", 0)

        if failures == 1:
            try:
                send_message(
                    f"⚠️ BOT CYCLE FAILED — Retrying\n\n"
                    f"⏰ Time:    {_now()}\n"
                    f"❌ Error:   {err_str[:250]}\n"
                    f"🔁 Retry in {RETRY_DELAY}s\n\n"
                    f"⏱ Uptime:  {format_uptime(runtime)}"
                )
            except Exception:
                pass

        elif failures == MAX_RETRIES_WARN:
            try:
                recent = get_recent_crashes(3)
                errors = "\n".join(f"  • {c['error']}: {c['message'][:80]}" for c in recent)
                send_message(
                    f"🚨 BOT REPEATED FAILURES ({failures} in a row)\n\n"
                    f"⏰ Time:    {_now()}\n"
                    f"📊 Recent errors:\n{errors}\n\n"
                    f"📈 Total crashes: {runtime['total_crashes']}\n"
                    f"⏱ Uptime:  {format_uptime(runtime)}\n\n"
                    f"The bot is still running and retrying automatically."
                )
            except Exception:
                pass

        elif failures >= CRITICAL_THRESHOLD and failures % 5 == 0:
            try:
                safe_note = " | ⚡ SAFE MODE ACTIVE" if monitor.is_safe_mode() else ""
                send_message(
                    f"🆘 CRITICAL — BOT UNSTABLE ({failures} consecutive failures){safe_note}\n\n"
                    f"⏰ Time:    {_now()}\n"
                    f"❌ Last error: {err_str[:200]}\n"
                    f"📊 Total crashes: {runtime['total_crashes']}\n"
                    f"⏱ Uptime:  {format_uptime(runtime)}\n\n"
                    f"Manual intervention may be required.\n"
                    f"Check logs/crash_log.jsonl for full tracebacks."
                )
            except Exception:
                pass

        return False


# ── Startup alert ─────────────────────────────────────────────────────────────

def _get_quick_price() -> str:
    try:
        import yfinance as yf
        ticker = yf.Ticker("GC=F")
        hist = ticker.history(period="1d", interval="5m")
        if not hist.empty:
            price = hist["Close"].iloc[-1]
            return f"${price:,.2f}"
    except Exception:
        pass
    return "—"


def _get_active_strategies() -> str:
    try:
        import json
        stats_file = os.path.join("trades", "strategy_stats.json")
        with open(stats_file) as f:
            data = json.load(f)
        strategies = data.get("strategies", {})
        active = [
            k.replace("_", " ").title()
            for k, v in strategies.items()
            if isinstance(v, dict) and v.get("effectively_enabled", True)
        ]
        return ", ".join(active) if active else "All enabled"
    except Exception:
        return "Trend Following, Mean Reversion, Breakout Momentum"


def _send_startup_alert(runtime: dict, diag: dict | None = None) -> None:
    prev_runs    = runtime["restart_count"]
    prev_crashes = runtime["total_crashes"]

    if prev_runs > 1:
        history = f"🔄 Run #{prev_runs}  •  💥 Lifetime crashes: {prev_crashes}\n"
        if runtime.get("last_crash_at"):
            history += f"⏱ Last crash: {runtime['last_crash_at']}\n"
    else:
        history = "🆕 First run — no prior crash history.\n"

    price      = _get_quick_price()
    strategies = _get_active_strategies()

    config_note = ""
    if diag and not diag["telegram"]["ok"]:
        config_note = "⚠️ Note: Telegram credentials may be incomplete.\n"

    send_message(
        f"🤖 XAUUSD BOT ONLINE\n"
        f"{'─' * 28}\n"
        f"⏰ Started:    {_now()}\n"
        f"💰 Mode:       Paper Trading\n"
        f"📊 XAUUSD:     {price}\n"
        f"🧠 Strategies: {strategies}\n"
        f"🔁 Cycle:      Every {CYCLE_SECONDS // 60} min\n"
        f"🛡 Stability:  Monitor active\n"
        f"{'─' * 28}\n"
        f"{history}"
        f"{'─' * 28}\n"
        f"✅ Monitoring active — dashboard is live.\n"
        f"{config_note}"
    )


# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    global _shutdown
    print(f"[WATCHDOG] XAUUSD bot watchdog starting at {_now()}")

    # Run startup diagnostics
    diag = None
    try:
        diag = run_startup_diagnostics()
    except Exception as e:
        print(f"[WATCHDOG] Diagnostics error: {e}")

    # Write config health file
    try:
        from config_health import write_health
        write_health()
        print("[WATCHDOG] Config health written to trades/config_health.json")
    except Exception as e:
        print(f"[WATCHDOG] Config health write failed: {e}")

    # Initialize stability monitor
    monitor = StabilityMonitor()
    monitor.mark_watchdog_alive()
    monitor.update_heartbeat(force=True)
    print("[WATCHDOG] Stability monitor initialized")

    # Load (or create) persistent runtime state
    runtime = load_runtime_state()
    record_startup(runtime)
    save_runtime_state(runtime)

    # Send startup Telegram alert
    try:
        _send_startup_alert(runtime, diag=diag)
        monitor.record_telegram_ok()
    except Exception as e:
        print(f"[WATCHDOG] Startup alert failed: {e}")
        monitor.record_telegram_fail(str(e))

    print(f"[WATCHDOG] Loop started — cycle every {CYCLE_SECONDS}s, retry after {RETRY_DELAY}s")

    _last_cmd = "running"

    while not _shutdown:
        # ── 1. Mark watchdog as alive ─────────────────────────────────────────
        monitor.mark_watchdog_alive()

        # ── 2. Check if Safe Mode should auto-clear ───────────────────────────
        cleared = monitor.maybe_auto_clear_safe_mode()
        if cleared:
            print(f"[WATCHDOG] Safe mode auto-cleared at {_now()}")
            try:
                send_message(
                    f"✅ SAFE MODE AUTO-CLEARED\n\n"
                    f"⏰ Time: {_now()}\n"
                    f"The bot has resumed normal operation after the "
                    f"auto-clear timeout. Verify system health in the dashboard."
                )
                monitor.record_telegram_ok()
            except Exception as e:
                monitor.record_telegram_fail(str(e))

        # ── 3. Check bridge health ────────────────────────────────────────────
        try:
            bridge_result = monitor.check_bridge()
            if bridge_result.get("stale"):
                print(f"[WATCHDOG] Bridge: {bridge_result['detail']}")
        except Exception as e:
            print(f"[WATCHDOG] Bridge check error: {e}")

        # ── 4. Update heartbeat ───────────────────────────────────────────────
        try:
            monitor.update_heartbeat()
        except Exception as e:
            print(f"[WATCHDOG] Heartbeat error: {e}")

        # ── 5. Read the current dashboard control command ─────────────────────
        try:
            ctrl = load_control()
            cmd  = ctrl.get("command", "running")
        except Exception:
            cmd = "running"

        # ── 6. React to command transitions ───────────────────────────────────
        if cmd != _last_cmd:
            _on_command_change(_last_cmd, cmd, runtime)
            _last_cmd = cmd
            save_runtime_state(runtime)

        # ── 7. Stop or Emergency stop ─────────────────────────────────────────
        if cmd in ("stop", "emergency_stop") or _shutdown:
            _shutdown = True
            break

        # ── 8. Paused ─────────────────────────────────────────────────────────
        if cmd == "paused":
            print(f"[WATCHDOG] Paused — holding at {_now()}")
            _sleep_with_control_check(PAUSE_POLL_SECONDS)
            continue

        # ── 9. Running — execute one trading cycle ────────────────────────────
        cycle_start = time.time()

        safe_note = " | ⚡SAFE MODE" if monitor.is_safe_mode() else ""
        print(
            f"[WATCHDOG] Running cycle at {_now()} "
            f"(uptime: {format_uptime(runtime)}, "
            f"failures: {runtime.get('consecutive_failures', 0)}){safe_note}"
        )
        print(f"[WATCHDOG] Components: {monitor.status_line()}")

        success = _run_cycle(runtime, monitor)
        save_runtime_state(runtime)

        if not success and not monitor.is_safe_mode():
            _try_mt5_reconnect(runtime, monitor)
            wait = RETRY_DELAY
        elif success:
            # Reset MT5 reconnect counter on successful cycle
            monitor.reset_mt5_reconnect_attempts()
            monitor.record_mt5_ok("Cycle completed OK")
            elapsed = time.time() - cycle_start
            wait    = max(0.0, CYCLE_SECONDS - elapsed)
        else:
            # Safe mode active — wait longer before re-checking
            wait = RETRY_DELAY * 2

        if not _shutdown:
            print(f"[WATCHDOG] Waiting {wait:.0f}s until next cycle...")
            _sleep_with_control_check(wait)

    # ── Clean shutdown ────────────────────────────────────────────────────────
    print(f"[WATCHDOG] Shutting down cleanly at {_now()}")

    if runtime.get("status") != "stopped":
        record_shutdown(runtime)
        save_runtime_state(runtime)

    # Final heartbeat — mark bot as dead
    try:
        import json
        heartbeat_file = os.path.join("trades", "heartbeat.json")
        with open(heartbeat_file) as f:
            hb = json.load(f)
        hb["bot_alive"]      = False
        hb["watchdog_alive"] = False
        hb["engine_alive"]   = False
        hb["last_heartbeat"] = _now()
        with open(heartbeat_file, "w") as f:
            json.dump(hb, f, indent=2)
    except Exception:
        pass

    try:
        send_message(
            f"🛑 XAUUSD BOT STOPPED\n\n"
            f"⏰ Time:      {_now()}\n"
            f"⏱ Uptime:    {format_uptime(runtime)}\n"
            f"🔄 Run #:     {runtime['restart_count']}\n"
            f"💥 Lifetime crashes: {runtime['total_crashes']}\n\n"
            f"The bot was shut down cleanly."
        )
    except Exception as e:
        print(f"[WATCHDOG] Shutdown alert failed: {e}")

    print("[WATCHDOG] Shutdown complete.")


if __name__ == "__main__":
    main()
