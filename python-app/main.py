"""
main.py
───────
XAUUSD signal analysis bot — the main entry point.

Run once per candle close (every 5 minutes via cron/scheduler) to:
  1. Check the trading session
  2. Check the economic news calendar
  3. Download the latest XAUUSD market data
  4. Calculate indicators (EMA50/200, RSI, ATR)
  5. Evaluate the trade signal
  6. Log the result to trades/trades_log.csv
  7. Send a Telegram alert with full analysis

Cron example (every 5 minutes):
    */5 * * * * /usr/bin/python3 /path/to/main.py

Related scripts:
    paper_trading.py  — runs the same logic and simulates actual trades
    backtesting.py    — tests the strategy on 6 months of historical data
    dashboard.py      — provides a JSON snapshot for the web dashboard
"""

import csv
import os
from datetime import datetime, timezone

from config import TRADES_LOG_FILE, LOG_HEADERS, EMA_FAST, EMA_SLOW, RSI_OVERSOLD, RSI_OVERBOUGHT
from indicators import current_rsi, current_ema, current_atr
from market_data import fetch_live_data
from news_filter import check_news_filter
from risk_management import get_session, compute_sl_tp
from telegram_bot import send_message
from regime import detect_regime, emoji_for
from debug_log import build_snapshot, log_snapshot, build_telegram_debug_block
from trade_score import score_trade_setup, score_telegram_line
from execution_control import evaluate_execution, exec_telegram_line
from strategies import StrategyContext
import strategy_manager
import cooldown_manager


# ── Trade log helpers ─────────────────────────────────────────────────────────

def save_to_csv(row: dict) -> None:
    """Append a signal row to the CSV trade log."""
    file_exists = os.path.isfile(TRADES_LOG_FILE)
    with open(TRADES_LOG_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def get_statistics() -> tuple:
    """
    Count signal types from the trade log CSV.

    Returns:
        (total, buy_count, sell_count, no_trade_count)
    """
    if not os.path.isfile(TRADES_LOG_FILE):
        return 0, 0, 0, 0

    buy = sell = no_trade = 0
    with open(TRADES_LOG_FILE, newline="") as f:
        for row in csv.DictReader(f):
            sig = row.get("signal", "")
            if sig == "BUY":
                buy += 1
            elif sig == "SELL":
                sell += 1
            else:
                no_trade += 1

    return buy + sell + no_trade, buy, sell, no_trade


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 1. Session check
    session_label, session_active = get_session()
    print(f"Session: {session_label}")

    if not session_active:
        send_message(
            "🌙 Market session inactive\n\n"
            "No signals are analysed outside London and New York sessions."
        )
        return

    # 2. News filter check
    print("Checking economic calendar...")
    news_blocked, news_event, minutes_away = check_news_filter()

    if news_blocked:
        msg = (
            f"🚫 High impact USD news detected - Trading paused\n\n"
            f"📰 Event:    {news_event}\n"
            f"⏱ Distance: ~{minutes_away} min\n"
            f"🕐 Session:  {session_label}\n"
            f"⏰ Time:     {timestamp}\n\n"
            f"Trading will resume after the news window passes."
        )
        print(msg)
        send_message(msg)
        return

    print("No high-impact events nearby. Analysing market...")

    # 3. Fetch market data
    data_1h, data_15m, data_5m = fetch_live_data()

    if data_1h.empty or data_15m.empty or data_5m.empty:
        print("Failed to fetch market data.")
        return

    # 4. Calculate indicators (EMA periods come from config: EMA_FAST / EMA_SLOW)
    ema50_1h   = current_ema(data_1h["Close"],  EMA_FAST)
    ema200_1h  = current_ema(data_1h["Close"],  EMA_SLOW)
    atr        = current_atr(data_1h)

    ema50_15m  = current_ema(data_15m["Close"], EMA_FAST)
    ema200_15m = current_ema(data_15m["Close"], EMA_SLOW)

    rsi_5m = current_rsi(data_5m["Close"])
    price  = round(data_5m["Close"].iloc[-1], 2)

    trend_1h  = "Bullish 📈" if ema50_1h  > ema200_1h  else "Bearish 📉"
    trend_15m = "Bullish 📈" if ema50_15m > ema200_15m else "Bearish 📉"

    bullish_1h  = ema50_1h  > ema200_1h
    bullish_15m = ema50_15m > ema200_15m

    # Detect market regime so the alert tells you the context of the signal
    regime = detect_regime(data_1h)
    print(f"Regime: {regime['label']}  (strength {regime['trend_strength']}%, ATR ratio {regime['atr_ratio']})")

    print(f"1H  → Trend: {trend_1h}  EMA50: {ema50_1h}  EMA200: {ema200_1h}")
    print(f"15M → Trend: {trend_15m}  EMA50: {ema50_15m}  EMA200: {ema200_15m}")
    print(f"5M  → RSI: {rsi_5m}  Price: {price}  ATR: {atr}")

    # 5. Strategy selection + signal generation via the multi-strategy manager
    strategy_state = strategy_manager.load_state()
    selection = strategy_manager.select_strategy(
        strategy_state,
        regime=regime.get("regime",     "Unknown"),
        volatility=regime.get("volatility", "Unknown"),
    )
    print(f"Active strategy: {selection['display_name'] or '⚠️ none'}  — {selection['reason']}")

    if selection["strategy"] is None:
        signal = "NO TRADE"
    else:
        ctx = StrategyContext(
            price=price, rsi_5m=rsi_5m,
            bullish_1h=bullish_1h, bullish_15m=bullish_15m,
            atr=atr,
            regime=regime.get("regime",     "Unknown"),
            volatility=regime.get("volatility", "Unknown"),
            data_1h=data_1h,
        )
        signal = selection["strategy"].evaluate(ctx)

    # Persist the selection so the dashboard reflects it even when main.py
    # runs without opening a trade.
    strategy_manager.save_state(strategy_state)

    # Load cooldown state for display in the Telegram alert (main.py is
    # signal-analysis only — it never opens trades — so we just show status).
    cooldown_state = cooldown_manager.load_state()

    if signal == "BUY":
        stop_loss, take_profit = compute_sl_tp("BUY", price, atr)
    elif signal == "SELL":
        stop_loss, take_profit = compute_sl_tp("SELL", price, atr)
    else:
        stop_loss   = "-"
        take_profit = "-"

    # 5a. Score the trade setup quality (0-100 across 8 dimensions)
    setup_score = score_trade_setup(
        signal=signal,
        bullish_1h=bullish_1h, bullish_15m=bullish_15m,
        rsi_5m=rsi_5m,
        regime=regime.get("regime", "Unknown"),
        volatility=regime.get("volatility", "Unknown"),
        trend_strength=regime.get("trend_strength", 0.0),
        consistency=regime.get("consistency", 0.0),
        atr_ratio=regime.get("atr_ratio", 1.0),
        session_label=session_label, session_active=True,
        news_blocked=False, minutes_to_news=minutes_away,
        risk_allowed=None,
    )
    print(f"Setup quality: {setup_score['score']}/100 ({setup_score['grade']})")

    # 5b. Evaluate execution priority (analysis only — main.py does not open trades)
    exec_eval = evaluate_execution(
        signal=signal,
        score=setup_score["score"],
        grade=setup_score["grade"],
        volatility=regime.get("volatility", "Normal"),
        regime=regime.get("regime",     "Unknown"),
        consecutive_losses=0,   # main.py has no risk state; use safe default
    )
    print(f"Execution eval: {exec_eval['priority']} Priority  "
          f"{'✅ Would Approve' if exec_eval['approved'] else '🚫 Would Block'}"
          + (f"  — {exec_eval['reason']}" if not exec_eval["approved"] else ""))

    # 6. Build debug snapshot and log it to logs/debug_log.jsonl
    indicators_snap = {
        "price":             price,
        "rsi_5m":            rsi_5m,
        "ema50_1h":          ema50_1h,
        "ema200_1h":         ema200_1h,
        "ema50_15m":         ema50_15m,
        "ema200_15m":        ema200_15m,
        "atr":               atr,
        "trend_1h_bullish":  bullish_1h,
        "trend_15m_bullish": bullish_15m,
        "rsi_oversold":      rsi_5m < RSI_OVERSOLD,
        "rsi_overbought":    rsi_5m > RSI_OVERBOUGHT,
    }
    action = "TRADE_OPENED" if signal in ("BUY", "SELL") else "SKIPPED_NO_SIGNAL"
    debug_snap = build_snapshot(
        cycle="signal",
        signal=signal,
        action=action,
        indicators=indicators_snap,
        session={"label": session_label, "active": True},
        news={"blocked": False, "event": None, "minutes_away": None},
        risk={"allowed": None, "reason": None},
        regime=regime,
        stop_loss=stop_loss if isinstance(stop_loss, float) else None,
        take_profit=take_profit if isinstance(take_profit, float) else None,
        timestamp=timestamp,
        score=setup_score,
    )
    log_snapshot(debug_snap)
    print(f"Debug snapshot logged → action: {action}")

    # Log to CSV
    save_to_csv({
        "timestamp":   timestamp,
        "signal":      signal,
        "entry_price": price,
        "rsi_5m":      rsi_5m,
        "ema50_1h":    ema50_1h,
        "ema200_1h":   ema200_1h,
        "atr":         atr,
        "stop_loss":   stop_loss,
        "take_profit": take_profit,
        "session":     session_label,
        "trend_1h":    trend_1h,
        "trend_15m":   trend_15m,
    })

    total, buy_count, sell_count, no_trade_count = get_statistics()

    # 7. Build Telegram message
    if signal == "BUY":
        signal_line = "🟢 BUY Signal XAUUSD"
        levels = (
            f"💰 Entry Price: {price}\n"
            f"🛑 Stop Loss:   {stop_loss}\n"
            f"🎯 Take Profit: {take_profit}\n\n"
        )
    elif signal == "SELL":
        signal_line = "🔴 SELL Signal XAUUSD"
        levels = (
            f"💰 Entry Price: {price}\n"
            f"🛑 Stop Loss:   {stop_loss}\n"
            f"🎯 Take Profit: {take_profit}\n\n"
        )
    else:
        signal_line = "⏸ No valid trade setup"
        levels      = f"💰 Price:  {price}\n\n"

    # Build optional conditions-checklist block for Telegram
    debug_block = build_telegram_debug_block(debug_snap)
    debug_section = f"\n\n{debug_block}" if debug_block else ""

    message = (
        f"{signal_line}\n\n"
        f"🕐 Session:   {session_label}\n"
        f"⏰ Time:      {timestamp}\n"
        f"📰 News:      ✅ Clear\n"
        f"{emoji_for(regime)} Regime:    {regime['label']}\n"
        f"{strategy_manager.strategy_telegram_block(selection, strategy_state)}\n"
        f"{score_telegram_line(setup_score)}\n"
        f"{exec_telegram_line(exec_eval)}\n"
        f"{cooldown_manager.cooldown_telegram_line(cooldown_state)}\n\n"
        f"── Timeframe Analysis ──\n"
        f"📊 1H  Trend: {trend_1h}\n"
        f"📊 15M Trend: {trend_15m}\n"
        f"📊 5M  RSI:   {rsi_5m}\n\n"
        f"{levels}"
        f"📉 EMA50  (1H): {ema50_1h}\n"
        f"📈 EMA200 (1H): {ema200_1h}\n"
        f"⚡ ATR    (1H): {atr}\n\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📋 Trade Log Statistics\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📦 Total:    {total}\n"
        f"🟢 BUY:      {buy_count}\n"
        f"🔴 SELL:     {sell_count}\n"
        f"⏸ No Trade: {no_trade_count}"
        f"{debug_section}"
    )

    print(f"\nMessage to send:\n{message}")

    result = send_message(message)
    if result.get("ok"):
        print("\nMessage sent to Telegram successfully.")
    else:
        print(f"Telegram error: {result}")


if __name__ == "__main__":
    main()
