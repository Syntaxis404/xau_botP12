"""
analytics_report.py
───────────────────
Builds and sends a beginner-friendly Telegram analytics summary.

Usage:
    python analytics_report.py          # build + send to Telegram + print
    python analytics_report.py --print  # only print, do not send

Best run on a schedule (e.g. once at the end of every trading day) via cron:
    0 22 * * * /usr/bin/python3 /path/to/analytics_report.py
"""

import sys

from analytics import compute_analytics
from telegram_bot import send_message


def format_telegram(report: dict) -> str:
    """Turn the analytics dict into a readable multi-line Telegram message."""
    if report["total_trades"] == 0:
        return (
            "📊 XAUUSD Analytics Report\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "No closed trades yet — run the bot to start collecting data."
        )

    pnl_icon = "🟢" if report["net_pnl"] >= 0 else "🔴"
    streak   = report["current_streak"]
    streak_icon = "🔥" if streak > 0 else "❄️" if streak < 0 else "·"

    # Sessions block
    by_session_lines = ""
    for r in report["by_session"][:3]:
        by_session_lines += (
            f"   • {r['key']:<20}  {r['trades']:>2}T  "
            f"WR {r['win_rate']:>5}%   ${r['net_pnl']:+.2f}\n"
        )

    # Hours block (top 3)
    by_hour_lines = ""
    for r in report["by_hour"][:3]:
        if r["key"] is not None:
            by_hour_lines += (
                f"   • {int(r['key']):02d}:00 UTC          "
                f"{r['trades']:>2}T  WR {r['win_rate']:>5}%   ${r['net_pnl']:+.2f}\n"
            )

    # BUY vs SELL block
    by_signal_lines = ""
    for r in report["by_signal"]:
        by_signal_lines += (
            f"   • {r['key']:<5}                {r['trades']:>2}T  "
            f"WR {r['win_rate']:>5}%   ${r['net_pnl']:+.2f}\n"
        )

    return (
        "📊 XAUUSD Performance Analytics\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "🧮 Headline\n"
        f"   📦 Total Trades:   {report['total_trades']}\n"
        f"   ✅ Wins / ❌ Losses:  {report['wins']} / {report['losses']}\n"
        f"   🎯 Win Rate:       {report['win_rate']}%\n"
        f"   {pnl_icon} Net P&L:        ${report['net_pnl']}\n"
        f"   💵 Gross Profit:   ${report['gross_profit']}\n"
        f"   💸 Gross Loss:     ${report['gross_loss']}\n\n"
        "📈 Quality\n"
        f"   📊 Profit Factor:  {report['profit_factor']}\n"
        f"   💡 Expectancy:     ${report['expectancy']} per trade\n"
        f"   💰 Avg Win:        ${report['avg_profit']}\n"
        f"   📉 Avg Loss:       ${report['avg_loss']}\n\n"
        "🛡 Risk\n"
        f"   📉 Max Drawdown:   ${report['max_drawdown_usd']} ({report['max_drawdown_pct']}%)\n"
        f"   ⛰ Peak Equity:    ${report['peak_equity']}\n"
        f"   💼 Current Equity: ${report['current_equity']}\n\n"
        "🔥 Streaks\n"
        f"   {streak_icon} Current Streak:  {streak} ({report['current_streak_type']})\n"
        f"   ✅ Max Wins Row:   {report['max_consecutive_wins']}\n"
        f"   ❌ Max Loss Row:   {report['max_consecutive_losses']}\n\n"
        "🏆 Best Performance\n"
        f"   🕐 Best Session:   {report['best_session'] or '—'}\n"
        f"   ⏰ Best Hour:      {report['best_hour'] or '—'}\n\n"
        f"── By Session ──\n{by_session_lines or '   (no data)\n'}\n"
        f"── By Hour (top 3) ──\n{by_hour_lines or '   (no data)\n'}\n"
        f"── By Signal ──\n{by_signal_lines or '   (no data)\n'}"
    )


def main() -> None:
    report  = compute_analytics()
    message = format_telegram(report)

    print(message)

    if "--print" in sys.argv:
        return

    print("\nSending to Telegram...")
    result = send_message(message)
    if result.get("ok"):
        print("Analytics report sent successfully.")
    else:
        print(f"Telegram error: {result}")


if __name__ == "__main__":
    main()
