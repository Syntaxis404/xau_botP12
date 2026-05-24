"""
optimizer.py
────────────
Strategy parameter optimization engine for the XAUUSD bot.

Brute-force grid search over the parameter ranges defined in config.py
(OPT_*). For each combination, it simulates the strategy against the same
historical data and ranks the results by a chosen metric (profit factor
by default).

Key features:
  • Data is fetched ONCE per interval and reused across every combo (fast).
  • Each result includes win rate, profit factor, net P&L, max drawdown,
    avg win/loss, expectancy, and the streaks — all from analytics.py.
  • Results are saved to `trades/optimization_results.json` for the API
    and Telegram report to consume.
  • A summary of the top-N configurations is printed to the console.

Run:
    python optimizer.py            # full sweep, print summary, save to disk
    python optimizer.py --quick    # use a smaller grid (RSI + SL/TP only)
"""

import json
import sys
import time
from itertools import product

from config import (
    OPT_INTERVALS,
    OPT_PERIOD,
    OPT_RSI_OVERSOLD,
    OPT_RSI_OVERBOUGHT,
    OPT_EMA_PAIRS,
    OPT_SL_MULTIPLIERS,
    OPT_TP_MULTIPLIERS,
    OPT_RANK_METRIC,
    OPT_MIN_TRADES,
    OPT_TOP_N,
    OPT_RESULTS_FILE,
    EMA_FAST,
    EMA_SLOW,
)
from analytics import compute_analytics
from backtesting import simulate_strategy
from market_data import fetch_ohlcv


# ──────────────────────────────────────────────────────────────────────────────
# Grid building
# ──────────────────────────────────────────────────────────────────────────────

def _build_grid(quick: bool = False) -> list[dict]:
    """
    Build the list of parameter combinations to test.

    The quick grid varies only RSI thresholds and SL/TP multipliers
    (good for fast iteration during development).
    """
    if quick:
        rsi_os = OPT_RSI_OVERSOLD
        rsi_ob = OPT_RSI_OVERBOUGHT
        ema    = [(EMA_FAST, EMA_SLOW)]
        sl     = OPT_SL_MULTIPLIERS
        tp     = OPT_TP_MULTIPLIERS
    else:
        rsi_os = OPT_RSI_OVERSOLD
        rsi_ob = OPT_RSI_OVERBOUGHT
        ema    = OPT_EMA_PAIRS
        sl     = OPT_SL_MULTIPLIERS
        tp     = OPT_TP_MULTIPLIERS

    # Use a dict keyed on the param tuple to silently drop duplicates that
    # could arise from accidental repetition in the config lists.
    seen: dict[tuple, dict] = {}
    for os_, ob, (ef, es), sm, tm in product(rsi_os, rsi_ob, ema, sl, tp):
        # Skip nonsensical RSI ranges (oversold >= overbought)
        if os_ >= ob:
            continue
        key = (os_, ob, ef, es, sm, tm)
        if key in seen:
            continue
        seen[key] = {
            "rsi_oversold":   os_,
            "rsi_overbought": ob,
            "ema_fast":       ef,
            "ema_slow":       es,
            "sl_mult":        sm,
            "tp_mult":        tm,
        }
    return list(seen.values())


# ──────────────────────────────────────────────────────────────────────────────
# Single-combo evaluation
# ──────────────────────────────────────────────────────────────────────────────

def _evaluate(data, params: dict, interval: str) -> dict | None:
    """Run one backtest, compute analytics, return a result row (or None)."""
    trades = simulate_strategy(data, params)
    if len(trades) < OPT_MIN_TRADES:
        return None

    a = compute_analytics(trades)
    return {
        "interval":      interval,
        "params":        params,
        "total_trades":  a["total_trades"],
        "wins":          a["wins"],
        "losses":        a["losses"],
        "win_rate":      a["win_rate"],
        "net_pnl":       a["net_pnl"],
        "profit_factor": a["profit_factor"],
        "max_drawdown_usd": a["max_drawdown_usd"],
        "max_drawdown_pct": a["max_drawdown_pct"],
        "avg_profit":    a["avg_profit"],
        "avg_loss":      a["avg_loss"],
        "expectancy":    a["expectancy"],
        "max_consecutive_wins":   a["max_consecutive_wins"],
        "max_consecutive_losses": a["max_consecutive_losses"],
        "best_session":  a["best_session"],
    }


# ──────────────────────────────────────────────────────────────────────────────
# Main optimization loop
# ──────────────────────────────────────────────────────────────────────────────

def optimize(quick: bool = False) -> dict:
    """
    Run the full grid search and persist results to disk.

    Returns a summary dict with:
        ran_at, total_combinations, evaluated, top_results, grid_summary
    """
    grid = _build_grid(quick=quick)
    total_combos = len(grid) * len(OPT_INTERVALS)
    print(f"Optimizer starting — {total_combos} combinations over {len(OPT_INTERVALS)} interval(s)")
    print(f"Ranking by: {OPT_RANK_METRIC}  |  Min trades filter: {OPT_MIN_TRADES}")

    started = time.time()
    results: list[dict] = []

    for interval in OPT_INTERVALS:
        print(f"\nFetching {OPT_PERIOD} of {interval} data...")
        data = fetch_ohlcv(interval, OPT_PERIOD)
        if data.empty:
            print(f"  ⚠ no data for {interval}, skipping")
            continue
        print(f"  {len(data)} candles loaded")

        for n, params in enumerate(grid, 1):
            row = _evaluate(data, params, interval)
            if row is not None:
                results.append(row)
            if n % 25 == 0 or n == len(grid):
                print(f"  [{interval}]  {n}/{len(grid)} combos tested, {len(results)} valid")

    # Rank by chosen metric, descending
    metric_key = OPT_RANK_METRIC if OPT_RANK_METRIC in (
        "profit_factor", "net_pnl", "win_rate", "expectancy"
    ) else "profit_factor"
    results.sort(key=lambda r: r[metric_key], reverse=True)

    duration = round(time.time() - started, 1)
    top      = results[:OPT_TOP_N]

    summary = {
        "ran_at":             time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "duration_seconds":   duration,
        "rank_metric":        metric_key,
        "min_trades_filter":  OPT_MIN_TRADES,
        "total_combinations": total_combos,
        "evaluated":          len(results),
        "intervals":          OPT_INTERVALS,
        "period":             OPT_PERIOD,
        "top_results":        top,
        "best":               top[0] if top else None,
    }

    # Persist for the API & Telegram report
    with open(OPT_RESULTS_FILE, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved → {OPT_RESULTS_FILE}")

    return summary


# ──────────────────────────────────────────────────────────────────────────────
# Console pretty-printer
# ──────────────────────────────────────────────────────────────────────────────

def _pretty_print(summary: dict) -> None:
    print("\n" + "═" * 72)
    print(f"XAUUSD Optimizer — top {len(summary['top_results'])} of {summary['evaluated']} valid combinations")
    print(f"Ranked by {summary['rank_metric']}  |  Period {summary['period']}  |  {summary['duration_seconds']}s")
    print("═" * 72)
    if not summary["top_results"]:
        print("No combinations met the minimum trades filter.")
        return

    header = f"{'#':>2}  {'TF':>3}  {'RSI(OS/OB)':>10}  {'EMA':>8}  {'SL/TP':>8}  {'Trades':>6}  {'Win%':>5}  {'PF':>5}  {'P&L':>9}  {'MaxDD':>7}"
    print(header)
    print("-" * len(header))
    for i, r in enumerate(summary["top_results"], 1):
        p = r["params"]
        ema_pair = f"{p['ema_fast']}/{p['ema_slow']}"
        rsi_pair = f"{p['rsi_oversold']}/{p['rsi_overbought']}"
        sl_tp    = f"{p['sl_mult']}/{p['tp_mult']}"
        print(
            f"{i:>2}  {r['interval']:>3}  {rsi_pair:>10}  {ema_pair:>8}  "
            f"{sl_tp:>8}  {r['total_trades']:>6}  {r['win_rate']:>5.1f}  "
            f"{r['profit_factor']:>5.2f}  ${r['net_pnl']:>7.2f}  "
            f"{r['max_drawdown_pct']:>6.1f}%"
        )


if __name__ == "__main__":
    quick = "--quick" in sys.argv
    summary = optimize(quick=quick)
    _pretty_print(summary)
