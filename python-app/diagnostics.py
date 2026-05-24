"""
diagnostics.py
──────────────
Startup diagnostics for the XAUUSD bot.

Validates Telegram, MT5, and file-system configuration on startup.
Logs clear messages for anything missing or misconfigured.

Usage:
    from diagnostics import run_startup_diagnostics
    report = run_startup_diagnostics()
"""

import os
from datetime import datetime, timezone

import config


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _check_telegram() -> dict:
    """Validate Telegram credentials."""
    token    = config.TELEGRAM_TOKEN
    chat_id  = config.TELEGRAM_CHAT_ID
    issues   = []

    if not token:
        issues.append(
            "TELEGRAM_BOT_TOKEN is not set.\n"
            "  → Add it to Replit Secrets (key: TELEGRAM_BOT_TOKEN)\n"
            "    OR set TELEGRAM_TOKEN_FALLBACK in python-app/config.py"
        )
    elif len(token) < 30 or ":" not in token:
        issues.append(
            f"TELEGRAM_BOT_TOKEN looks invalid (length={len(token)}, missing ':').\n"
            "  → A valid token looks like: 123456789:ABCDefGHIjklMNOpqrSTUvwxyz"
        )

    if not chat_id:
        issues.append(
            "TELEGRAM_CHAT_ID is not set.\n"
            "  → Add it to Replit Secrets (key: TELEGRAM_CHAT_ID)\n"
            "    OR set TELEGRAM_CHAT_ID_FALLBACK in python-app/config.py\n"
            "  → To find your chat ID: send a message to your bot, then open:\n"
            "    https://api.telegram.org/bot<TOKEN>/getUpdates"
        )

    return {
        "ok":           len(issues) == 0,
        "token_set":    bool(token),
        "chat_id_set":  bool(chat_id),
        "issues":       issues,
    }


def _check_mt5() -> dict:
    """Validate MT5 configuration (optional — simulation mode is always available)."""
    login    = config.MT5_LOGIN
    password = config.MT5_PASSWORD
    server   = config.MT5_SERVER
    notes    = []

    if login == 0:
        notes.append(
            "MT5_LOGIN is 0 — bot will run in paper/simulation mode (no real MT5).\n"
            "  → This is fine for paper trading. Set MT5_LOGIN in Replit Secrets\n"
            "    if you want live demo execution."
        )
        return {"ok": True, "mode": "simulation", "notes": notes}

    issues = []
    if not password:
        issues.append("MT5_PASSWORD is not set (required when MT5_LOGIN > 0).")
    if not server:
        issues.append("MT5_SERVER is not set (required when MT5_LOGIN > 0).")

    return {
        "ok":     len(issues) == 0,
        "mode":   "live_demo" if len(issues) == 0 else "misconfigured",
        "login":  login,
        "issues": issues,
        "notes":  notes,
    }


def _check_filesystem() -> dict:
    """Verify required directories exist (they are created by config.py on import)."""
    missing = []
    for d in (config.TRADES_DIR, config.LOGS_DIR, config.DATA_DIR):
        if not os.path.isdir(d):
            missing.append(d)
    return {"ok": len(missing) == 0, "missing_dirs": missing}


def run_startup_diagnostics() -> dict:
    """
    Run all startup checks and print a clear summary.

    Returns a dict with sections: telegram, mt5, filesystem, overall_ok.
    """
    print(f"\n{'─'*60}")
    print(f"[DIAG] XAUUSD Bot — Startup Diagnostics  {_now()}")
    print(f"{'─'*60}")

    tg = _check_telegram()
    mt5 = _check_mt5()
    fs = _check_filesystem()

    # ── Telegram ─────────────────────────────────────────────────────────────
    if tg["ok"]:
        print("[DIAG] ✅ Telegram  — token and chat ID configured")
    else:
        print("[DIAG] ⚠️  Telegram  — CONFIGURATION ISSUES DETECTED:")
        for issue in tg["issues"]:
            for line in issue.split("\n"):
                print(f"         {line}")

    # ── MT5 ──────────────────────────────────────────────────────────────────
    if mt5["mode"] == "simulation":
        print("[DIAG] ℹ️  MT5       — running in paper/simulation mode (no MT5 needed)")
    elif mt5["ok"]:
        print(f"[DIAG] ✅ MT5       — demo account #{mt5.get('login')} configured")
    else:
        print("[DIAG] ⚠️  MT5       — CONFIGURATION ISSUES:")
        for issue in mt5.get("issues", []):
            print(f"         {issue}")

    # ── File system ───────────────────────────────────────────────────────────
    if fs["ok"]:
        print("[DIAG] ✅ Filesystem — trades/, logs/, data/ directories present")
    else:
        print(f"[DIAG] ⚠️  Filesystem — missing dirs: {fs['missing_dirs']}")
        for d in fs["missing_dirs"]:
            try:
                os.makedirs(d, exist_ok=True)
                print(f"[DIAG]    Created: {d}")
            except Exception as e:
                print(f"[DIAG]    ❌ Could not create {d}: {e}")

    # ── Summary ───────────────────────────────────────────────────────────────
    overall_ok = fs["ok"]   # filesystem must be OK; telegram/MT5 are warnings
    if not tg["ok"]:
        print("[DIAG] ℹ️  Telegram alerts will be DISABLED until credentials are set.")

    print(f"{'─'*60}\n")

    return {
        "telegram":   tg,
        "mt5":        mt5,
        "filesystem": fs,
        "overall_ok": overall_ok,
    }
