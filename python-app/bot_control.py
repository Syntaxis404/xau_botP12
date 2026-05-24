"""
bot_control.py
──────────────
Dashboard-initiated control state for the watchdog loop.

The dashboard API writes a command to trades/bot_control.json.
The watchdog reads it on every cycle and responds accordingly.

Commands
--------
running        — normal operation (default)
paused         — skip trading cycles but keep the loop alive
emergency_stop — exit the watchdog process immediately
"""

import json
import os
from datetime import datetime, timezone

from config import TRADES_DIR

CONTROL_FILE   = os.path.join(TRADES_DIR, "bot_control.json")
VALID_COMMANDS = frozenset({"running", "paused", "stop", "emergency_stop"})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _defaults() -> dict:
    return {
        "command":      "running",
        "requested_at": _now(),
        "source":       "auto",
    }


def load_control() -> dict:
    """
    Return the current control state.
    Falls back to the running default if the file is missing or corrupt.
    """
    if os.path.isfile(CONTROL_FILE):
        try:
            with open(CONTROL_FILE) as f:
                data = json.load(f)
            if data.get("command") in VALID_COMMANDS:
                return data
        except Exception:
            pass
    return _defaults()


def save_control(command: str, source: str = "dashboard") -> dict:
    """
    Write a new control command and return the saved state.

    Raises ValueError for unknown commands.
    """
    if command not in VALID_COMMANDS:
        raise ValueError(f"Invalid command: {command!r}. Must be one of {sorted(VALID_COMMANDS)}")
    state = {
        "command":      command,
        "requested_at": _now(),
        "source":       source,
    }
    try:
        with open(CONTROL_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass
    return state


def get_command() -> str:
    """Shortcut — return just the current command string."""
    return load_control().get("command", "running")
