"""
backtest_api.py
───────────────
CLI runner for the backtesting engine, called by the API server.

Usage:
    python3 backtest_api.py --params '{"interval":"1h","period":"6mo",...}'
    python3 backtest_api.py --out trades/backtest_result.json

Accepts all backtesting.py params plus:
    interval  — OHLCV candle size   (default: "1h")
    period    — Lookback period      (default: "6mo")

Writes the result to --out (default: trades/backtest_result.json)
and also prints JSON to stdout.
"""

import json
import sys
import os
import argparse
from datetime import datetime, timezone

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--params", type=str, default="{}")
    parser.add_argument("--out",    type=str, default="trades/backtest_result.json")
    args = parser.parse_args()

    try:
        params_raw = json.loads(args.params)
    except json.JSONDecodeError as e:
        result = {"status": "error", "error": f"Invalid params JSON: {e}", "result": None}
        print(json.dumps(result))
        sys.exit(1)

    interval = params_raw.pop("interval", "1h")
    period   = params_raw.pop("period",   "6mo")

    try:
        from backtesting import simulate_strategy
        from market_data import fetch_ohlcv
        from analytics import compute_analytics

        print(f"[backtest_api] Fetching {period} of {interval} data...", file=sys.stderr)
        data = fetch_ohlcv(interval, period)

        if data.empty:
            result = {"status": "error", "error": "Failed to fetch historical data — check network or yfinance.", "result": None}
        else:
            print(f"[backtest_api] Simulating {len(data)} candles...", file=sys.stderr)
            trades = simulate_strategy(data, params_raw)
            report = compute_analytics(trades)

            result = {
                "status":           "complete",
                "completed_at":     datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "params":           {"interval": interval, "period": period, **params_raw},
                "total_trades":     report["total_trades"],
                "wins":             report["wins"],
                "losses":           report["losses"],
                "win_rate":         report["win_rate"],
                "net_pnl":          report["net_pnl"],
                "profit_factor":    report["profit_factor"],
                "expectancy":       report["expectancy"],
                "sharpe_ratio":     report["sharpe_ratio"],
                "avg_rr":           report["avg_rr"],
                "max_drawdown_usd": report["max_drawdown_usd"],
                "max_drawdown_pct": report["max_drawdown_pct"],
                "by_session":       report["by_session"],
                "by_signal":        report["by_signal"],
                "by_month":         report["by_month"],
                "equity_curve":     report["equity_curve"],
                "result":           report,
            }
            print(f"[backtest_api] Done. {result['total_trades']} trades, WR={result['win_rate']}%", file=sys.stderr)

    except Exception as e:
        import traceback
        result = {
            "status": "error",
            "error":  str(e),
            "traceback": traceback.format_exc(),
            "result": None,
        }

    # Write to output file
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)

    print(json.dumps(result))


if __name__ == "__main__":
    main()
