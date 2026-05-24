"""
telegram_test.py
────────────────
Standalone script — sends a manual Telegram test alert.

Called by the API server when the user clicks "Test Alert" in the dashboard.
Exits 0 on success, 1 on failure.
Writes result JSON to stdout so the API server can parse it.

Usage:
    python3 telegram_test.py
"""

import json
import sys

from telegram_bot import test_connection

if __name__ == "__main__":
    result = test_connection()
    print(json.dumps(result))
    sys.exit(0 if result["success"] else 1)
