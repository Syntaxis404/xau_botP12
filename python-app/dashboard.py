"""
dashboard.py
────────────
Snapshot script for the web dashboard API.

Called by the Express API server (artifacts/api-server) to get a
fresh snapshot of XAUUSD indicators plus runtime health status.
Outputs a single JSON object to stdout so the Node.js route can parse it.

Direct usage (for testing):
    python dashboard.py
"""

import json
import os
import sys

from config import EMA_FAST, EMA_SLOW, PAPER_TRADES_FILE
from indicators import current_rsi, current_ema, current_atr
from market_data import fetch_live_data
from regime import detect_regime
from runtime_state import load_runtime_state, get_health_summary


def get_paper_trade_summary() -> dict:
    """
    Read current paper trading stats from disk without running the bot.
    Returns a summary dict with open trades, wins, losses, P&L, etc.
    """
    if not os.path.isfile(PAPER_TRADES_FILE):
        return {
            "open_trades":   0,
            "closed_trades": 0,
            "wins":          0,
            "losses":        0,
            "win_rate":      0.0,
            "total_pnl_usd": 0.0,
        }
    try:
        with open(PAPER_TRADES_FILE) as f:
            state = json.load(f)
        total_closed = state.get("wins", 0) + state.get("losses", 0)
        win_rate = (
            round(state["wins"] / total_closed * 100, 1)
            if total_closed > 0 else 0.0
        )
        return {
            "open_trades":   len(state.get("open_trades",   [])),
            "closed_trades": total_closed,
            "wins":          state.get("wins",          0),
            "losses":        state.get("losses",        0),
            "win_rate":      win_rate,
            "total_pnl_usd": state.get("total_pnl_usd", 0.0),
        }
    except Exception:
        return {
            "open_trades":   0,
            "closed_trades": 0,
            "wins":          0,
            "losses":        0,
            "win_rate":      0.0,
            "total_pnl_usd": 0.0,
        }


def get_snapshot() -> dict:
    """
    Fetch live XAUUSD data and build the full dashboard snapshot.

    Returns a dict with:
      - price, RSI, EMAs, ATR, trend, regime  (market data)
      - runtime  (uptime, restart count, health, recovery events)
      - paper_trading  (wins, losses, P&L, open trades)
    """
    data_1h, data_15m, data_5m = fetch_live_data()

    if data_1h.empty or data_15m.empty or data_5m.empty:
        return {"error": "no data"}

    price      = round(float(data_5m["Close"].iloc[-1]), 2)
    rsi_5m     = current_rsi(data_5m["Close"])
    ema50_1h   = current_ema(data_1h["Close"],  EMA_FAST)
    ema200_1h  = current_ema(data_1h["Close"],  EMA_SLOW)
    ema50_15m  = current_ema(data_15m["Close"], EMA_FAST)
    ema200_15m = current_ema(data_15m["Close"], EMA_SLOW)
    atr        = current_atr(data_1h)

    trend_1h  = "Bullish" if ema50_1h  > ema200_1h  else "Bearish"
    trend_15m = "Bullish" if ema50_15m > ema200_15m else "Bearish"

    regime = detect_regime(data_1h)

    # Runtime health — read from persistent state file (no subprocess needed)
    runtime_raw = load_runtime_state()
    runtime     = get_health_summary(runtime_raw)

    # Paper trading stats — read from trades/paper_trades.json
    paper = get_paper_trade_summary()

    return {
        "price":        price,
        "rsi_5m":       rsi_5m,
        "ema50_1h":     ema50_1h,
        "ema200_1h":    ema200_1h,
        "ema50_15m":    ema50_15m,
        "ema200_15m":   ema200_15m,
        "atr":          atr,
        "trend_1h":     trend_1h,
        "trend_15m":    trend_15m,
        "regime":       regime,
        "runtime":      runtime,
        "paper_trading": paper,
    }


def main():
    snapshot = get_snapshot()
    if "error" in snapshot:
        print(json.dumps(snapshot))
        sys.exit(1)
    print(json.dumps(snapshot))


if __name__ == "__main__":
    main()
