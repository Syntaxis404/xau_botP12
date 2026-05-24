"""
env_repair.py
─────────────
Self-healing Python environment manager for the XAUUSD bot.

Detects missing packages, auto-installs them, and writes a health report
to trades/env_health.json so the dashboard can display environment status.

IMPORTANT: This module uses ONLY Python stdlib — no third-party imports.
It must be importable even when the environment is broken.

Uses subprocess-based import checking (not importlib) to avoid in-process
sys.path caching issues that occur in Nix/NixOS environments (Replit).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

# ── Package registry ──────────────────────────────────────────────────────────
# Each entry: (pip_install_name, import_name, critical, description)
# critical=True → bot cannot run without it
# critical=False → optional (Windows-only or nice-to-have)

PACKAGES: list[tuple[str, str, bool, str]] = [
    ("pandas",   "pandas",   True,  "Data analysis & market data processing"),
    ("numpy",    "numpy",    True,  "Numerical computing for indicators"),
    ("yfinance", "yfinance", True,  "Yahoo Finance market data feed"),
    ("requests", "requests", True,  "HTTP client for Telegram & news feed"),
    ("pytz",     "pytz",     True,  "Timezone support for session filtering"),
    # Optional — Windows-only MetaTrader 5 SDK (gracefully skipped on Linux)
    ("MetaTrader5", "MetaTrader5", False, "MT5 live demo execution (Windows only)"),
]

_BOT_DIR     = os.path.dirname(os.path.abspath(__file__))
_HEALTH_FILE = os.path.join(_BOT_DIR, "trades", "env_health.json")

# Replit stores user-installed packages here — always in sys.path
_PYTHONLIBS = os.path.join(
    os.path.dirname(os.path.dirname(_BOT_DIR)),  # workspace root
    ".pythonlibs", "lib",
    f"python{sys.version_info.major}.{sys.version_info.minor}",
    "site-packages",
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _check_import(import_name: str) -> tuple[bool, str | None]:
    """
    Check if a package is importable by running a fresh Python subprocess.
    Returns (available, version_string_or_None).

    Using subprocess avoids sys.path caching issues that can cause
    importlib.import_module to fail even when a package is installed.
    """
    script = (
        f"import {import_name}; "
        f"import importlib.metadata; "
        f"print(importlib.metadata.version('{import_name}'))"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if result.returncode == 0:
            return True, result.stdout.strip() or "installed"
        return False, None
    except Exception:
        return False, None


def _pip_install(pip_name: str) -> tuple[bool, str]:
    """
    Install a package via pip. Tries multiple install strategies to
    handle Nix/NixOS PEP-668 restrictions.
    Returns (success, message).
    """
    # Build a list of pip command variants to try in order
    base_flags = [
        sys.executable, "-m", "pip", "install", pip_name,
        "--quiet", "--no-warn-script-location", "--disable-pip-version-check",
    ]

    strategies = [
        # 1. Standard install (works when pip has user-site writable)
        base_flags,
        # 2. Explicit --user install
        base_flags + ["--user"],
        # 3. Nix override (last resort)
        base_flags + ["--break-system-packages"],
        # 4. Install directly into .pythonlibs if it exists
        base_flags + ["--target", _PYTHONLIBS] if os.path.isdir(_PYTHONLIBS) else None,
    ]

    for cmd in strategies:
        if cmd is None:
            continue
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=180,
            )
            if result.returncode == 0:
                return True, f"Installed {pip_name} OK"
        except subprocess.TimeoutExpired:
            return False, f"pip install {pip_name} timed out"
        except Exception as exc:
            return False, f"pip install {pip_name} exception: {exc}"

    # All strategies failed — report the last error
    return False, f"pip install {pip_name} failed (all strategies exhausted)"


def _ensure_health_dir() -> None:
    os.makedirs(os.path.dirname(_HEALTH_FILE), exist_ok=True)


def _write_health(report: dict) -> None:
    try:
        _ensure_health_dir()
        with open(_HEALTH_FILE, "w") as f:
            json.dump(report, f, indent=2)
    except Exception as exc:
        print(f"[ENV] Warning: could not write env_health.json: {exc}")


# ── Main repair function ──────────────────────────────────────────────────────

def repair_environment() -> dict:
    """
    Check all required packages and install any that are missing.

    - Writes trades/env_health.json with the full status report.
    - Prints clear progress messages to stdout.
    - Returns the status report dict.
    - Never raises — all errors are caught and reported.
    """
    print(f"\n{'─' * 60}")
    print(f"[ENV] XAUUSD Bot — Environment Check  {_now()}")
    print(f"[ENV] Python {sys.version.split()[0]} @ {sys.executable}")
    print(f"{'─' * 60}")

    # Write an in-progress marker immediately
    _ensure_health_dir()
    _write_health({
        "status": "checking",
        "checked_at": _now(),
        "python_version": sys.version.split()[0],
        "packages": [],
        "repair_log": [],
        "all_critical_ok": False,
    })

    repair_log: list[str] = []
    package_results: list[dict] = []
    any_installed = False
    any_critical_failed = False

    for pip_name, import_name, critical, description in PACKAGES:
        available, version = _check_import(import_name)

        if available:
            icon = "✅"
            print(f"[ENV] {icon} {pip_name:<20} OK  ({version})")
            package_results.append({
                "name": pip_name,
                "pip_name": pip_name,
                "import_name": import_name,
                "available": True,
                "version": version,
                "critical": critical,
                "installed_this_session": False,
                "description": description,
            })
        else:
            tag = "CRITICAL" if critical else "optional"
            print(f"[ENV] ⚠  {pip_name:<20} missing ({tag}) — installing…")
            repair_log.append(f"Missing: {pip_name} ({tag})")

            success, msg = _pip_install(pip_name)

            if success:
                available2, version2 = _check_import(import_name)
                if available2:
                    print(f"[ENV] ✅ {pip_name:<20} installed OK ({version2})")
                    repair_log.append(f"Installed: {pip_name} → {version2 or 'OK'}")
                    any_installed = True
                    package_results.append({
                        "name": pip_name,
                        "pip_name": pip_name,
                        "import_name": import_name,
                        "available": True,
                        "version": version2,
                        "critical": critical,
                        "installed_this_session": True,
                        "description": description,
                    })
                else:
                    print(f"[ENV] ❌ {pip_name:<20} installed but still not importable")
                    repair_log.append(f"Install verified failed: {pip_name}")
                    if critical:
                        any_critical_failed = True
                    package_results.append({
                        "name": pip_name, "pip_name": pip_name,
                        "import_name": import_name, "available": False,
                        "version": None, "critical": critical,
                        "installed_this_session": False, "description": description,
                    })
            else:
                print(f"[ENV] ❌ {pip_name:<20} install failed")
                repair_log.append(f"Install failed: {pip_name}")
                if critical:
                    any_critical_failed = True
                package_results.append({
                    "name": pip_name, "pip_name": pip_name,
                    "import_name": import_name, "available": False,
                    "version": None, "critical": critical,
                    "installed_this_session": False, "description": description,
                })

    # ── Overall status ─────────────────────────────────────────────────────────
    if any_critical_failed:
        overall = "failed"
    elif any_installed:
        overall = "repaired"
    else:
        overall = "healthy"

    all_critical_ok = not any_critical_failed

    print(f"{'─' * 60}")
    if overall == "healthy":
        print("[ENV] ✅ Environment healthy — all packages available")
    elif overall == "repaired":
        count = sum(1 for p in package_results if p["installed_this_session"])
        print(f"[ENV] 🔧 Environment repaired — installed {count} package(s)")
    else:
        missing = [p["name"] for p in package_results if not p["available"] and p["critical"]]
        print(f"[ENV] ❌ Environment degraded — critical missing: {', '.join(missing)}")
    print(f"{'─' * 60}\n")

    report = {
        "status": overall,
        "checked_at": _now(),
        "python_version": sys.version.split()[0],
        "packages": package_results,
        "repair_log": repair_log,
        "all_critical_ok": all_critical_ok,
    }
    _write_health(report)
    return report


# ── CLI entry point ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    report = repair_environment()
    sys.exit(0 if report["all_critical_ok"] else 1)
