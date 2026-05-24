"""
crash_logger.py
───────────────
Logs crashes with full tracebacks to logs/crash_log.jsonl.

Each line is a valid JSON object so the file is easy to parse or
tail -f for real-time monitoring.

Usage:
    from crash_logger import log_crash, get_recent_crashes
    try:
        ...
    except Exception as e:
        log_crash(e, context="paper_trading_cycle")
"""

import json
import os
import traceback
from datetime import datetime, timezone

from config import LOGS_DIR

CRASH_LOG_FILE = os.path.join(LOGS_DIR, "crash_log.jsonl")


def log_crash(error: Exception, context: str = "") -> None:
    """
    Append a crash entry to crash_log.jsonl.

    Args:
        error:   The caught exception.
        context: Short label for where the crash happened (e.g. 'cycle', 'startup').
    """
    entry = {
        "time":      datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "context":   context,
        "error":     type(error).__name__,
        "message":   str(error)[:500],
        "traceback": traceback.format_exc(),
    }
    try:
        with open(CRASH_LOG_FILE, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass


def get_recent_crashes(n: int = 5) -> list:
    """
    Return the n most recent crash entries from crash_log.jsonl.

    Returns an empty list if the file does not exist or cannot be read.
    """
    if not os.path.isfile(CRASH_LOG_FILE):
        return []
    try:
        with open(CRASH_LOG_FILE) as f:
            lines = f.readlines()
        entries = []
        for line in reversed(lines[-200:]):
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except Exception:
                pass
            if len(entries) >= n:
                break
        return entries
    except Exception:
        return []


def get_crash_count() -> int:
    """Return the total number of crashes recorded in the log file."""
    if not os.path.isfile(CRASH_LOG_FILE):
        return 0
    try:
        with open(CRASH_LOG_FILE) as f:
            return sum(1 for line in f if line.strip())
    except Exception:
        return 0
