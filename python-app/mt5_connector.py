"""
mt5_connector.py
────────────────
MetaTrader 5 connector — supports both real demo execution and simulation mode.

Mode selection (automatic):
  SIMULATION — MetaTrader5 package not installed, or MT5_LOGIN == 0.
               All trades are tracked internally in trades/mt5_state.json.
               No real broker connection is made. Fully functional.
  DEMO LIVE  — MetaTrader5 package installed (Windows only) AND MT5_LOGIN is set.
               Real market orders are sent to the MT5 demo server.
               State is synced from the MT5 terminal each cycle.

To switch from simulation to real MT5 demo execution:
  1. Run on a Windows machine with MetaTrader 5 terminal installed.
  2. Run: pip install MetaTrader5
  3. Open the MT5 terminal and log in to your demo account.
  4. Set MT5_LOGIN, MT5_PASSWORD, MT5_SERVER in config.py (or as env vars).
  5. Run: python mt5_trading.py — the bot connects and trades automatically.

All functions return the same dict shape regardless of mode, so the rest of
the bot does not need to know which mode is active.

Reference: https://www.mql5.com/en/docs/python_metatrader5
"""

from __future__ import annotations

import time
import random
from datetime import datetime, timezone
from typing import Any

from config import (
    MT5_LOGIN, MT5_PASSWORD, MT5_SERVER,
    MT5_SYMBOL, MT5_MAGIC, MT5_DEVIATION, MT5_TIMEOUT,
    PAPER_STARTING_BALANCE,
)

# ── Symbol auto-detection ─────────────────────────────────────────────────────
# Brokers suffix the gold symbol differently. Exness uses "XAUUSDm"; others
# use "XAUUSD", "XAUUSD.", "XAUUSD#", or "GOLD".
# The configured MT5_SYMBOL is always tried first, then the remaining candidates
# in order, so we find the right one automatically at connect time.
_SYMBOL_CANDIDATES: list[str] = ["XAUUSDm", "XAUUSD", "XAUUSD.", "XAUUSD#", "GOLD"]

# Updated to the validated broker symbol once connect() runs in real mode.
_ACTIVE_SYMBOL: str = MT5_SYMBOL


def get_active_symbol() -> str:
    """Return the broker-validated MT5 symbol (resolved during connect)."""
    return _ACTIVE_SYMBOL


def _detect_symbol() -> str:
    """
    Probe the connected MT5 terminal and return the first tradeable gold symbol.

    Must be called AFTER mt5.initialize() + mt5.login() have succeeded.
    Tries MT5_SYMBOL first, then every entry in _SYMBOL_CANDIDATES.
    Each candidate is enabled via symbol_select() before the info lookup so
    hidden symbols are also detected.
    """
    global _ACTIVE_SYMBOL
    tried: list[str] = []
    candidates = [MT5_SYMBOL] + [s for s in _SYMBOL_CANDIDATES if s != MT5_SYMBOL]

    for sym in candidates:
        tried.append(sym)
        try:
            _mt5.symbol_select(sym, True)
            info = _mt5.symbol_info(sym)
        except Exception:
            info = None
        if info is not None:
            _ACTIVE_SYMBOL = sym
            print(f"[MT5] Active symbol: {sym}")
            return sym

    print(
        f"[MT5] WARNING: None of the candidates {tried} found on this broker. "
        f"Falling back to configured symbol: {MT5_SYMBOL}"
    )
    _ACTIVE_SYMBOL = MT5_SYMBOL
    return MT5_SYMBOL


# ── Mode detection ────────────────────────────────────────────────────────────
# Try importing the MetaTrader5 package. On Linux / Mac this always fails —
# that is expected. The bot simply runs in simulation mode instead.

_MT5_PKG_AVAILABLE = False
_mt5 = None

try:
    import MetaTrader5 as _mt5  # type: ignore[import]
    _MT5_PKG_AVAILABLE = True
except ImportError:
    pass

# Real mode requires BOTH the package AND valid credentials in config.py
_CREDENTIALS_SET = bool(MT5_LOGIN and MT5_LOGIN != 0 and MT5_PASSWORD and MT5_SERVER)
MT5_REAL_MODE    = _MT5_PKG_AVAILABLE and _CREDENTIALS_SET


def get_mode() -> str:
    """Return the active execution mode: 'demo_live' or 'simulation'."""
    return "demo_live" if MT5_REAL_MODE else "simulation"


def is_package_available() -> bool:
    """True when the MetaTrader5 Python package is installed."""
    return _MT5_PKG_AVAILABLE


# ── MT5 return-code table (most common codes) ─────────────────────────────────

_RETCODES: dict[int, str] = {
    10004: "Requote",
    10006: "Request rejected",
    10007: "Request cancelled by trader",
    10008: "Order placed",
    10009: "Request completed (success)",
    10010: "Only part of the request completed",
    10011: "Request processing error",
    10012: "Request cancelled by timeout",
    10013: "Invalid request",
    10014: "Invalid volume",
    10015: "Invalid price",
    10016: "Invalid stops",
    10017: "Trade is disabled",
    10018: "Market is closed",
    10019: "Insufficient funds",
    10020: "Prices changed",
    10021: "No quotes to process",
    10022: "Invalid order expiration date",
    10024: "Too frequent requests",
    10026: "Autotrading disabled by server",
    10027: "Autotrading disabled by client terminal",
    10031: "No connection with trade server",
    10034: "Volume limit reached for this symbol",
}


def retcode_message(code: int) -> str:
    """Human-readable description for an MT5 return code."""
    return _RETCODES.get(code, f"Unknown retcode {code}")


# ── Timing helpers ────────────────────────────────────────────────────────────

def _now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _timed(fn):
    """Run fn(), return (result, latency_ms)."""
    t0 = time.perf_counter()
    result = fn()
    return result, round((time.perf_counter() - t0) * 1000, 1)


# ── Simulation account defaults ───────────────────────────────────────────────

def _sim_account() -> dict[str, Any]:
    """Placeholder account info used when running in simulation mode."""
    return {
        "login":       MT5_LOGIN or 0,
        "server":      MT5_SERVER or "Simulation",
        "name":        "Simulation Account",
        "currency":    "USD",
        "balance":     PAPER_STARTING_BALANCE,
        "equity":      PAPER_STARTING_BALANCE,
        "margin":      0.0,
        "free_margin": PAPER_STARTING_BALANCE,
        "leverage":    100,
        "demo":        True,
        "mode":        "simulation",
    }


# ── Connect / disconnect ──────────────────────────────────────────────────────

def connect() -> dict[str, Any]:
    """
    Connect to the MT5 terminal (or confirm simulation mode).

    Returns:
        {
          "success":    bool,
          "mode":       "demo_live" | "simulation",
          "message":    str,
          "latency_ms": float,
          "account":    dict,
        }
    """
    if not MT5_REAL_MODE:
        reason = (
            "MetaTrader5 package not installed (Windows only)"
            if not _MT5_PKG_AVAILABLE
            else "MT5_LOGIN / MT5_PASSWORD / MT5_SERVER not set in config.py"
        )
        return {
            "success":    True,
            "mode":       "simulation",
            "message":    f"Simulation mode active — {reason}",
            "latency_ms": 0.0,
            "account":    _sim_account(),
        }

    def _do():
        if not _mt5.initialize(timeout=MT5_TIMEOUT):
            return None, str(_mt5.last_error())
        if not _mt5.login(MT5_LOGIN, password=MT5_PASSWORD, server=MT5_SERVER):
            err = str(_mt5.last_error())
            _mt5.shutdown()
            return None, err
        return _mt5.account_info(), None

    (info, err), latency_ms = _timed(_do)

    if err or info is None:
        return {
            "success":    False,
            "mode":       "demo_live",
            "message":    f"Connection failed: {err}",
            "latency_ms": latency_ms,
            "account":    {},
        }

    # Detect the correct broker symbol now that we have a live connection.
    _detect_symbol()

    account = {
        "login":       info.login,
        "server":      info.server,
        "name":        info.name,
        "currency":    info.currency,
        "balance":     round(info.balance, 2),
        "equity":      round(info.equity, 2),
        "margin":      round(info.margin, 2),
        "free_margin": round(info.margin_free, 2),
        "leverage":    info.leverage,
        "demo":        True,
        "mode":        "demo_live",
    }
    return {
        "success":    True,
        "mode":       "demo_live",
        "message":    f"Connected to {account['server']} — account #{account['login']}",
        "latency_ms": latency_ms,
        "account":    account,
    }


def disconnect() -> None:
    """Shut down the MT5 terminal connection cleanly."""
    if MT5_REAL_MODE and _mt5 is not None:
        _mt5.shutdown()


# ── Account info ──────────────────────────────────────────────────────────────

def get_account_info() -> dict[str, Any]:
    """
    Return current account information (balance, equity, etc.).

    Called by paper_trading.py to get the account balance for lot sizing.
    Safe to call at any time — returns simulation placeholder if not connected.
    """
    if not MT5_REAL_MODE:
        return _sim_account()

    def _fetch():
        info = _mt5.account_info()
        if info is None:
            return None
        return {
            "login":       info.login,
            "server":      info.server,
            "name":        info.name,
            "currency":    info.currency,
            "balance":     round(info.balance, 2),
            "equity":      round(info.equity, 2),
            "margin":      round(info.margin, 2),
            "free_margin": round(info.margin_free, 2),
            "leverage":    info.leverage,
            "demo":        True,
            "mode":        "demo_live",
        }

    result, _ = _timed(_fetch)
    return result or _sim_account()


# ── Ping ─────────────────────────────────────────────────────────────────────

def ping() -> float | None:
    """
    Measure round-trip latency to the MT5 terminal in milliseconds.
    Returns None in simulation mode.
    """
    if not MT5_REAL_MODE:
        return None
    _, latency_ms = _timed(lambda: _mt5.account_info())
    return latency_ms


# ── Open positions ────────────────────────────────────────────────────────────

def get_open_positions(symbol: str | None = None) -> list[dict[str, Any]]:
    """
    Return all open positions for this symbol tagged with our magic number.

    In live mode: fetches directly from the MT5 terminal.
    In simulation mode: returns [] — mt5_trading.py reads from mt5_state.json.
    """
    if not MT5_REAL_MODE:
        return []

    sym = symbol if symbol is not None else _ACTIVE_SYMBOL

    def _fetch():
        positions = _mt5.positions_get(symbol=sym)
        if positions is None:
            return []
        return [
            {
                "ticket":        p.ticket,
                "signal":        "BUY" if p.type == 0 else "SELL",
                "volume":        p.volume,
                "entry_price":   round(p.price_open, 2),
                "current_price": round(p.price_current, 2),
                "stop_loss":     round(p.sl, 2),
                "take_profit":   round(p.tp, 2),
                "profit":        round(p.profit, 2),
                "opened_at":     str(p.time),
                "magic":         p.magic,
                "comment":       p.comment,
            }
            for p in positions
            if p.magic == MT5_MAGIC
        ]

    result, _ = _timed(_fetch)
    return result or []


# ── Open a trade ──────────────────────────────────────────────────────────────

def open_trade(
    signal: str,
    price: float,
    stop_loss: float,
    take_profit: float,
    volume: float,
    comment: str = "",
) -> dict[str, Any]:
    """
    Send a market order to open a new position.

    Args:
        signal:      "BUY" or "SELL"
        price:       Reference entry price (used in simulation mode)
        stop_loss:   Stop-loss level
        take_profit: Take-profit level
        volume:      Trade size in lots (e.g. 0.01)
        comment:     Order comment visible in MT5 terminal

    Returns a result dict:
        {
          "success":     bool,
          "ticket":      int | None,
          "price":       float,
          "volume":      float,
          "signal":      "BUY" | "SELL",
          "stop_loss":   float,
          "take_profit": float,
          "latency_ms":  float,
          "retcode":     int | None,
          "message":     str,
          "mode":        "simulation" | "demo_live",
        }
    """
    direction = signal.upper()
    if direction not in ("BUY", "SELL"):
        return {
            "success":     False, "ticket":     None, "price":      price,
            "volume":      volume, "signal":     direction,
            "stop_loss":   stop_loss, "take_profit": take_profit,
            "latency_ms":  0.0, "retcode":     None,
            "message":     f"Invalid signal: {signal}", "mode": get_mode(),
        }

    if not MT5_REAL_MODE:
        # Simulation: assign a random fake ticket number
        ticket = random.randint(100_000, 999_999)
        return {
            "success":     True,
            "ticket":      ticket,
            "price":       price,
            "volume":      volume,
            "signal":      direction,
            "stop_loss":   stop_loss,
            "take_profit": take_profit,
            "latency_ms":  0.0,
            "retcode":     10009,
            "message":     f"Simulation — trade #{ticket} recorded (no real order sent)",
            "mode":        "simulation",
        }

    # ── Real MT5 execution ────────────────────────────────────────────────────
    order_type   = _mt5.ORDER_TYPE_BUY if direction == "BUY" else _mt5.ORDER_TYPE_SELL
    order_comment = comment or f"{_ACTIVE_SYMBOL} bot"
    request = {
        "action":       _mt5.TRADE_ACTION_DEAL,
        "symbol":       _ACTIVE_SYMBOL,
        "volume":       volume,
        "type":         order_type,
        "price":        price,
        "sl":           stop_loss,
        "tp":           take_profit,
        "deviation":    MT5_DEVIATION,
        "magic":        MT5_MAGIC,
        "comment":      order_comment,
        "type_time":    _mt5.ORDER_TIME_GTC,
        "type_filling": _mt5.ORDER_FILLING_IOC,
    }

    result, latency_ms = _timed(lambda: _mt5.order_send(request))

    if result is None or result.retcode != _mt5.TRADE_RETCODE_DONE:
        retcode       = result.retcode        if result else -1
        broker_comment = result.comment       if result else "N/A"
        msg           = retcode_message(retcode) if result else "order_send returned None"
        print(
            f"[MT5] EXECUTION FAILED\n"
            f"  Symbol:  {_ACTIVE_SYMBOL}\n"
            f"  Signal:  {direction}\n"
            f"  Volume:  {volume} lots\n"
            f"  Price:   {price}\n"
            f"  SL:      {stop_loss}\n"
            f"  TP:      {take_profit}\n"
            f"  Retcode: {retcode} — {msg}\n"
            f"  Broker:  {broker_comment}\n"
            f"  Latency: {latency_ms:.0f} ms"
        )
        return {
            "success":        False,
            "ticket":         None,
            "price":          price,
            "volume":         volume,
            "signal":         direction,
            "stop_loss":      stop_loss,
            "take_profit":    take_profit,
            "latency_ms":     latency_ms,
            "retcode":        retcode,
            "broker_comment": broker_comment,
            "message":        f"Order failed: {msg} (retcode {retcode})",
            "mode":           "demo_live",
        }

    return {
        "success":     True,
        "ticket":      result.order,
        "price":       round(result.price, 2),
        "volume":      result.volume,
        "signal":      direction,
        "stop_loss":   stop_loss,
        "take_profit": take_profit,
        "latency_ms":  latency_ms,
        "retcode":     result.retcode,
        "message":     f"Order executed — ticket #{result.order}",
        "mode":        "demo_live",
    }


# ── Close a trade ─────────────────────────────────────────────────────────────

def close_trade(
    ticket: int,
    volume: float,
    signal: str,
    price: float,
) -> dict[str, Any]:
    """
    Close an open position by ticket.

    `signal` is the direction of the ORIGINAL trade (BUY/SELL); the close
    order automatically uses the opposite direction.

    Returns a result dict:
        {
          "success":     bool,
          "ticket":      int,
          "close_price": float,
          "latency_ms":  float,
          "retcode":     int | None,
          "message":     str,
          "mode":        "simulation" | "demo_live",
        }
    """
    if not MT5_REAL_MODE:
        return {
            "success":     True,
            "ticket":      ticket,
            "close_price": price,
            "latency_ms":  0.0,
            "retcode":     10009,
            "message":     f"Simulation — position #{ticket} closed (no real order sent)",
            "mode":        "simulation",
        }

    # ── Real MT5 close ────────────────────────────────────────────────────────
    close_type = _mt5.ORDER_TYPE_SELL if signal == "BUY" else _mt5.ORDER_TYPE_BUY
    tick = _mt5.symbol_info_tick(_ACTIVE_SYMBOL)
    if tick is None:
        return {
            "success":     False, "ticket": ticket, "close_price": price,
            "latency_ms":  0.0, "retcode": -1,
            "message":     f"Could not get current tick for {_ACTIVE_SYMBOL} — close aborted",
            "mode":        "demo_live",
        }

    close_px = tick.bid if close_type == _mt5.ORDER_TYPE_SELL else tick.ask
    request = {
        "action":       _mt5.TRADE_ACTION_DEAL,
        "symbol":       _ACTIVE_SYMBOL,
        "volume":       volume,
        "type":         close_type,
        "position":     ticket,
        "price":        close_px,
        "deviation":    MT5_DEVIATION,
        "magic":        MT5_MAGIC,
        "comment":      f"{_ACTIVE_SYMBOL} bot close",
        "type_time":    _mt5.ORDER_TIME_GTC,
        "type_filling": _mt5.ORDER_FILLING_IOC,
    }

    result, latency_ms = _timed(lambda: _mt5.order_send(request))

    if result is None or result.retcode != _mt5.TRADE_RETCODE_DONE:
        retcode        = result.retcode  if result else -1
        broker_comment = result.comment  if result else "N/A"
        msg            = retcode_message(retcode) if result else "order_send returned None"
        print(
            f"[MT5] CLOSE FAILED\n"
            f"  Symbol:  {_ACTIVE_SYMBOL}\n"
            f"  Ticket:  {ticket}\n"
            f"  Volume:  {volume} lots\n"
            f"  Price:   {close_px}\n"
            f"  Retcode: {retcode} — {msg}\n"
            f"  Broker:  {broker_comment}\n"
            f"  Latency: {latency_ms:.0f} ms"
        )
        return {
            "success":        False,
            "ticket":         ticket,
            "close_price":    close_px,
            "latency_ms":     latency_ms,
            "retcode":        retcode,
            "broker_comment": broker_comment,
            "message":        f"Close failed: {msg} (retcode {retcode})",
            "mode":           "demo_live",
        }

    return {
        "success":     True,
        "ticket":      ticket,
        "close_price": round(result.price, 2),
        "latency_ms":  latency_ms,
        "retcode":     result.retcode,
        "message":     f"Position #{ticket} closed at {result.price:.2f}",
        "mode":        "demo_live",
    }


# ── Backward-compatibility shims ──────────────────────────────────────────────
# These match the original mt5_connector.py API so existing imports don't break.

def connect_mt5() -> bool:
    """Legacy wrapper — use connect() for the full result dict."""
    return connect()["success"]


def disconnect_mt5() -> None:
    """Legacy wrapper — use disconnect()."""
    disconnect()


# ── Self-test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("─" * 60)
    print(f"MT5 Connector — Mode: {get_mode().upper()}")
    print(f"Package available: {is_package_available()}")
    print("─" * 60)

    conn = connect()
    print(f"\nConnect result: {conn['message']}")
    print(f"Latency: {conn['latency_ms']} ms")
    print(f"Account: {conn['account']}")

    result = open_trade(
        signal="BUY", price=2350.50,
        stop_loss=2340.00, take_profit=2370.00,
        volume=0.01,
    )
    print(f"\nOpen trade: {result['message']}  (ticket={result['ticket']})")

    if result["success"] and result["ticket"]:
        close = close_trade(
            ticket=result["ticket"], volume=result["volume"],
            signal="BUY", price=2355.00,
        )
        print(f"Close trade: {close['message']}")

    print(f"\nPing: {ping()} ms")
    disconnect()
    print("\nSelf-test complete.")
