"""
saved_config.py
───────────────
Reads and writes configuration overrides saved by the setup wizard.

This is the second tier in the config priority chain:

  1. Replit Secrets  (os.getenv)             ← highest priority
  2. saved_config.json  (this module)         ← set by the dashboard wizard
  3. Hardcoded fallbacks in config.py         ← lowest priority

The dashboard API (Node.js) writes trades/saved_config.json when the user
submits the setup wizard. Python reads it here — so credentials persist
across restarts even without Replit Secrets.

Usage inside config.py:
    from saved_config import _saved
    value = os.getenv("MY_KEY") or _saved.get("MY_KEY", "") or FALLBACK
"""

import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
SAVED_CONFIG_FILE = os.path.join(_HERE, "trades", "saved_config.json")


def load() -> dict:
    """Load saved config, returning an empty dict if the file is missing."""
    try:
        with open(SAVED_CONFIG_FILE, "r") as f:
            raw = json.load(f)
            return raw if isinstance(raw, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(data: dict) -> None:
    """Merge new key/value pairs into saved_config.json."""
    existing = load()
    for k, v in data.items():
        if v is not None and v != "":
            existing[k] = str(v)
    os.makedirs(os.path.dirname(SAVED_CONFIG_FILE), exist_ok=True)
    with open(SAVED_CONFIG_FILE, "w") as f:
        json.dump(existing, f, indent=2)


# Loaded once at import time — config.py reads this dict
_saved: dict = load()
