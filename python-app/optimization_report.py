"""
optimization_report.py
──────────────────────
Reads the latest optimization run from `trades/optimization_results.json`
and sends a beginner-friendly Telegram summary of the best strategies found.

Usage:
    python optimization_report.py          # read results + send to Telegram
    python optimization_report.py --print  # only print, do not send
    python optimization_report.py --run    # run optimizer first, then send

Tip: pair this with optimizer.py in a single cron job so the dashboard
and Telegram always show fresh numbers.
"""

import json
import os
import sys

from config import OPT_RESULTS_FILE
from telegram_bot import send_message


def load_summary() -> dict | None:
    """Read the latest optimization summary, or None if missing/corrupt."""
    if not os.path.isfile(OPT_RESULTS_FILE):
        return None
    try:
        with open(OPT_RESULTS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _format_row(rank: int, r: dict) -> str:
    """One-line summary for a single configuration in the Telegram message."""
    p = r["params"]
    return (
        f"#{rank}  {r['interval']}  RSI {p['rsi_oversold']}/{p['rsi_overbought']}  "
        f"EMA {p['ema_fast']}/{p['ema_slow']}  SL/TP {p['sl_mult']}/{p['tp_mult']}\n"
        f"   {r['total_trades']}T · WR {r['win_rate']}% · PF {r['profit_factor']} · "
        f"${r['net_pnl']:+.2f} · DD {r['max_drawdown_pct']}%\n"
    )


def format_telegram(summary: dict) -> str:
    """Turn the optimization summary into a Telegram-ready message."""
    if not summary or not summary.get("top_results"):
        return (
            "🧪 XAUUSD Strategy Optimizer\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "No optimization results yet — run `python optimizer.py` first."
        )

    best = summary["best"]
    bp   = best["params"]

    top_lines = ""
    for i, r in enumerate(summary["top_results"], 1):
        top_lines += _format_row(i, r)

    return (
        "🧪 XAUUSD Strategy Optimizer\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🕐 Ran:        {summary['ran_at']}\n"
        f"📅 Period:     {summary['period']}\n"
        f"⏱  Took:       {summary['duration_seconds']}s\n"
        f"🔢 Tested:     {summary['total_combinations']} combos "
        f"({summary['evaluated']} valid)\n"
        f"📏 Ranked by:  {summary['rank_metric']}\n\n"
        "🏆 BEST CONFIGURATION\n"
        f"   Timeframe:    {best['interval']}\n"
        f"   RSI:          oversold < {bp['rsi_oversold']}, overbought > {bp['rsi_overbought']}\n"
        f"   EMA:          fast {bp['ema_fast']}, slow {bp['ema_slow']}\n"
        f"   SL × ATR:     {bp['sl_mult']}\n"
        f"   TP × ATR:     {bp['tp_mult']}\n\n"
        "📊 BEST RESULTS\n"
        f"   📦 Trades:        {best['total_trades']}\n"
        f"   🎯 Win Rate:      {best['win_rate']}%\n"
        f"   📈 Profit Factor: {best['profit_factor']}\n"
        f"   💵 Net P&L:       ${best['net_pnl']}\n"
        f"   📉 Max Drawdown:  ${best['max_drawdown_usd']} ({best['max_drawdown_pct']}%)\n"
        f"   💡 Expectancy:    ${best['expectancy']} per trade\n"
        f"   🏟  Best Session:  {best['best_session'] or '—'}\n\n"
        f"── TOP {len(summary['top_results'])} CONFIGS ──\n"
        f"{top_lines}"
    )


def main() -> None:
    if "--run" in sys.argv:
        from optimizer import optimize
        print("Running optimizer first...")
        optimize()

    summary = load_summary()
    if summary is None:
        print("No optimization results file found. Run optimizer.py first.")
        return

    message = format_telegram(summary)
    print(message)

    if "--print" in sys.argv:
        return

    print("Sending to Telegram...")
    result = send_message(message)
    if result.get("ok"):
        print("Report sent successfully.")
    else:
        print(f"Telegram error: {result}")


if __name__ == "__main__":
    main()
