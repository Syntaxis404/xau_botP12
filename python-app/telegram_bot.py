"""
telegram_bot.py
───────────────
Sends messages to the configured Telegram chat.

Usage:
    from telegram_bot import send_message, test_connection
    send_message("Hello from the bot!")
    result = test_connection()
"""

import json
import os
import time
from datetime import datetime, timezone

import requests
from config import TOKEN, CHAT_ID, TRADES_DIR

STATUS_FILE = os.path.join(TRADES_DIR, "telegram_status.json")


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _write_status(connected: bool, alert_type: str = "", error: str = "") -> None:
    """Persist Telegram connectivity status so the dashboard can read it."""
    try:
        existing: dict = {}
        try:
            with open(STATUS_FILE, "r") as f:
                existing = json.load(f)
        except Exception:
            pass

        existing["connected"]          = connected
        existing["token_configured"]   = bool(TOKEN)
        existing["chat_id_configured"] = bool(CHAT_ID)
        existing["checked_at"]         = _now_utc()

        if connected:
            existing["last_alert_at"]   = _now_utc()
            existing["last_alert_type"] = alert_type or "MESSAGE"
            existing["error"]           = None
        else:
            existing["error"] = error or "Unknown error"

        with open(STATUS_FILE, "w") as f:
            json.dump(existing, f, indent=2)
    except Exception as e:
        print(f"[TELEGRAM] Could not write status file: {e}")


def send_message(text: str) -> dict:
    """
    Send a text message to the Telegram chat defined in config.py.

    Returns the Telegram API response dict.
    Silently degrades if credentials are not configured.
    """
    if not TOKEN or not CHAT_ID:
        _write_status(False, error="Token or Chat ID not configured")
        return {"ok": False, "error": "credentials_missing"}

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        response = requests.post(
            url,
            data={"chat_id": CHAT_ID, "text": text},
            timeout=10,
        )
        data = response.json()
        if data.get("ok"):
            _write_status(True, alert_type="MESSAGE")
        else:
            _write_status(False, error=data.get("description", "API error"))
        return data
    except requests.exceptions.Timeout:
        _write_status(False, error="Request timed out")
        return {"ok": False, "error": "timeout"}
    except Exception as e:
        _write_status(False, error=str(e))
        return {"ok": False, "error": str(e)}


def test_connection() -> dict:
    """
    Send a manual test alert to verify Telegram connectivity.

    Returns:
        {"success": bool, "error": str | None, "message": str}
    """
    if not TOKEN:
        _write_status(False, error="TELEGRAM_BOT_TOKEN not set")
        return {
            "success": False,
            "error":   "TELEGRAM_BOT_TOKEN is not configured. Add it to Replit Secrets or config.py.",
        }

    if not CHAT_ID:
        _write_status(False, error="TELEGRAM_CHAT_ID not set")
        return {
            "success": False,
            "error":   "TELEGRAM_CHAT_ID is not configured. Add it to Replit Secrets or config.py.",
        }

    test_msg = (
        f"🔔 XAUUSD BOT — MANUAL TEST\n\n"
        f"✅ Telegram connection is working!\n"
        f"⏰ Tested at: {_now_utc()}\n\n"
        f"This message was sent from the dashboard Test Alert button."
    )

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        response = requests.post(
            url,
            data={"chat_id": CHAT_ID, "text": test_msg},
            timeout=10,
        )
        data = response.json()
        if data.get("ok"):
            _write_status(True, alert_type="TEST")
            return {"success": True, "error": None}
        else:
            err = data.get("description", "Telegram API rejected the message")
            _write_status(False, error=err)
            return {"success": False, "error": err}
    except requests.exceptions.Timeout:
        _write_status(False, error="Connection timed out")
        return {"success": False, "error": "Connection timed out — check your internet or bot token."}
    except Exception as e:
        _write_status(False, error=str(e))
        return {"success": False, "error": str(e)}
