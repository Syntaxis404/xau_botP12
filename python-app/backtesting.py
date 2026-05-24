"""
backtesting.py
──────────────
Historical backtest for the XAUUSD multi-timeframe strategy.

This module exposes two things:

  1. simulate_strategy(data, params) → list of trades
       Pure function — the optimizer calls this with many parameter sets.
       Re-usable, no I/O, no Telegram, no prints.

  2. run_backtest()
       CLI entry point. Downloads data with the default settings from
       config.py, runs one simulation, prints the summary, and sends it
       to Telegram.

All defaults come from config.py:
  BACKTEST_INTERVAL  — candle size (e.g. "1h")
  BACKTEST_PERIOD    — lookback window (e.g. "6mo")
  BACKTEST_LOOKAHEAD — how many candles ahead to look for TP/SL hits
  EMA_FAST / EMA_SLOW / RSI_OVERSOLD / RSI_OVERBOUGHT / SL_MULTIPLIER / TP_MULTIPLIER

Run:
    python backtesting.py
"""

import pandas as pd

from config import (
    SL_MULTIPLIER,
    TP_MULTIPLIER,
    EMA_FAST,
    EMA_SLOW,
    RSI_OVERSOLD,
    RSI_OVERBOUGHT,
    RSI_PERIOD,
    ATR_PERIOD,
    PIP_VALUE_PER_LOT,
    LONDON_OPEN, LONDON_CLOSE, NY_OPEN, NY_CLOSE,
    BACKTEST_INTERVAL,
    BACKTEST_PERIOD,
    BACKTEST_LOOKAHEAD,
)
from indicators import rsi_series, ema_series, atr_series
from market_data import fetch_ohlcv
from risk_management import is_active_session
from telegram_bot import send_message


# Fixed lot used by the backtest/optimizer to convert price points → USD P&L.
# Using a stable value lets us compare param combos apples-to-apples.
BACKTEST_LOT = 0.1


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _session_for_hour(hour: int) -> str:
    """Return the label of the session a UTC hour falls in."""
    in_london = LONDON_OPEN <= hour < LONDON_CLOSE
    in_ny     = NY_OPEN     <= hour < NY_CLOSE
    if in_london and in_ny: return "London + New York"
    if in_london:           return "London"
    if in_ny:               return "New York"
    return "Inactive"


# ──────────────────────────────────────────────────────────────────────────────
# Core simulation — pure function, reused by the optimizer
# ──────────────────────────────────────────────────────────────────────────────

def simulate_strategy(data: pd.DataFrame, params: dict | None = None) -> list[dict]:
    """
    Walk through `data` candle-by-candle and simulate trades using `params`.

    Args:
        data:   OHLCV DataFrame (with DatetimeIndex). Must include columns
                Open, High, Low, Close.
        params: Strategy parameters dict. Any key omitted falls back to the
                value from config.py. Supported keys:
                    rsi_period, atr_period, ema_fast, ema_slow,
                    rsi_oversold, rsi_overbought,
                    sl_mult, tp_mult, lookahead, lot

    Returns:
        List of trade dicts compatible with analytics.compute_analytics():
            id, signal, entry_price, close_price, pnl_usd, result,
            session, opened_at, closed_at
    """
    p = {
        "rsi_period":     RSI_PERIOD,
        "atr_period":     ATR_PERIOD,
        "ema_fast":       EMA_FAST,
        "ema_slow":       EMA_SLOW,
        "rsi_oversold":   RSI_OVERSOLD,
        "rsi_overbought": RSI_OVERBOUGHT,
        "sl_mult":        SL_MULTIPLIER,
        "tp_mult":        TP_MULTIPLIER,
        "lookahead":      BACKTEST_LOOKAHEAD,
        "lot":            BACKTEST_LOT,
        **(params or {}),
    }

    if data.empty:
        return []

    df = data.copy()
    df["RSI"]      = rsi_series(df["Close"], p["rsi_period"])
    df["EMA_FAST"] = ema_series(df["Close"], p["ema_fast"])
    df["EMA_SLOW"] = ema_series(df["Close"], p["ema_slow"])
    df["ATR"]      = atr_series(df,          p["atr_period"])
    df.dropna(inplace=True)
    if df.empty:
        return []

    closes = df["Close"].values
    highs  = df["High"].values
    lows   = df["Low"].values
    times  = df.index

    trades: list[dict] = []
    trade_id = 0

    for i in range(len(df) - 1):
        ts   = times[i]
        hour = ts.hour if hasattr(ts, "hour") else pd.Timestamp(ts).hour

        if not is_active_session(hour):
            continue

        rsi      = df["RSI"].iat[i]
        ema_fast = df["EMA_FAST"].iat[i]
        ema_slow = df["EMA_SLOW"].iat[i]
        atr      = df["ATR"].iat[i]
        price    = closes[i]

        if ema_fast > ema_slow and rsi < p["rsi_oversold"]:
            signal      = "BUY"
            stop_loss   = price - p["sl_mult"] * atr
            take_profit = price + p["tp_mult"] * atr
        elif ema_fast < ema_slow and rsi > p["rsi_overbought"]:
            signal      = "SELL"
            stop_loss   = price + p["sl_mult"] * atr
            take_profit = price - p["tp_mult"] * atr
        else:
            continue

        # Walk forward to see if TP or SL hits first
        result      = None
        pnl_points  = 0.0
        close_price = None
        closed_at   = None

        # Walk up to `lookahead` future candles (inclusive). The previous
        # bound was off-by-one and only checked `lookahead - 1` candles.
        for j in range(i + 1, min(i + 1 + p["lookahead"], len(df))):
            fh = highs[j]
            fl = lows[j]

            if signal == "BUY":
                if fh >= take_profit:
                    result, pnl_points, close_price = "WIN",  take_profit - price, take_profit
                    closed_at = times[j]
                    break
                if fl <= stop_loss:
                    result, pnl_points, close_price = "LOSS", -(price - stop_loss), stop_loss
                    closed_at = times[j]
                    break
            else:  # SELL
                if fl <= take_profit:
                    result, pnl_points, close_price = "WIN",  price - take_profit, take_profit
                    closed_at = times[j]
                    break
                if fh >= stop_loss:
                    result, pnl_points, close_price = "LOSS", -(stop_loss - price), stop_loss
                    closed_at = times[j]
                    break

        if result is None:
            continue  # Trade expired without hitting TP/SL — ignore

        trade_id += 1
        pnl_usd = round(pnl_points * PIP_VALUE_PER_LOT * p["lot"], 2)

        trades.append({
            "id":          trade_id,
            "signal":      signal,
            "entry_price": round(float(price), 2),
            "close_price": round(float(close_price), 2),
            "pnl_usd":     pnl_usd,
            "result":      result,
            "session":     _session_for_hour(hour),
            "opened_at":   ts.strftime("%Y-%m-%d %H:%M UTC")    if hasattr(ts, "strftime")    else str(ts),
            "closed_at":   closed_at.strftime("%Y-%m-%d %H:%M UTC") if hasattr(closed_at, "strftime") else str(closed_at),
        })

    return trades


# ──────────────────────────────────────────────────────────────────────────────
# CLI: classic single backtest with default config settings
# ──────────────────────────────────────────────────────────────────────────────

def run_backtest() -> None:
    """Download data, run one default backtest, print + send to Telegram."""
    print(f"Downloading {BACKTEST_PERIOD} of XAUUSD data ({BACKTEST_INTERVAL} candles)...")
    data = fetch_ohlcv(BACKTEST_INTERVAL, BACKTEST_PERIOD)

    if data.empty:
        print("Failed to fetch historical data.")
        return

    print(f"Total candles: {len(data)}")

    trades = simulate_strategy(data)
    wins   = sum(1 for t in trades if t["result"] == "WIN")
    losses = sum(1 for t in trades if t["result"] == "LOSS")
    total  = wins + losses
    win_rate  = round(wins / total * 100, 2) if total else 0.0
    total_pnl = round(sum(t["pnl_usd"] for t in trades), 2)
    pnl_icon  = "🟢" if total_pnl >= 0 else "🔴"

    print(f"\nBacktest Results:")
    print(f"Total trades: {total}  |  Wins: {wins}  |  Losses: {losses}")
    print(f"Win Rate: {win_rate}%  |  Total P&L: ${total_pnl}")

    message = (
        f"📊 XAUUSD Backtest Results\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"📅 Period:       {BACKTEST_PERIOD} ({BACKTEST_INTERVAL} candles)\n"
        f"🔍 Strategy:     RSI + EMA{EMA_FAST}/{EMA_SLOW} + ATR\n"
        f"🕐 Session:      London + New York only\n\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📈 Total Trades: {total}\n"
        f"✅ Wins:         {wins}\n"
        f"❌ Losses:       {losses}\n"
        f"🎯 Win Rate:     {win_rate}%\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{pnl_icon} Total P&L:   ${total_pnl}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n\n"
        f"⚙️ Settings:\n"
        f"   RSI:  oversold < {RSI_OVERSOLD}, overbought > {RSI_OVERBOUGHT}\n"
        f"   SL  = {SL_MULTIPLIER} × ATR\n"
        f"   TP  = {TP_MULTIPLIER} × ATR\n"
        f"   RR Ratio = 1 : {round(TP_MULTIPLIER / SL_MULTIPLIER, 2)}"
    )

    print("\nSending results to Telegram...")
    result = send_message(message)
    if result.get("ok"):
        print("Results sent successfully.")
    else:
        print(f"Telegram error: {result}")


if __name__ == "__main__":
    run_backtest()
