# XAUUSD Trading Bot

An automated XAUUSD (Gold) signal analysis and trading bot with a React dashboard for monitoring and control.

## Run & Operate

- `pnpm --filter @workspace/dashboard run dev` — run the dashboard (port 23183)
- `pnpm --filter @workspace/api-server run dev` — run the API server (port 8080)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pip install -r python-app/requirements.txt` — install Python dependencies

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5 (TypeScript)
- Python 3.11 bot engine (yfinance, pandas, numpy, requests, pytz)
- Dashboard: React + Vite + Tailwind CSS
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

- `python-app/` — Python trading bot engine (watchdog, strategies, risk, MT5, AI)
- `python-app/main.py` — Main signal analysis entry point (run once per candle)
- `python-app/watchdog.py` — Persistent loop entry point (for long-running deployment)
- `main.py` — Root entry point that delegates to `python-app/watchdog.py`
- `artifacts/dashboard/` — React dashboard for monitoring and controlling the bot
- `artifacts/api-server/` — Express API server bridging the dashboard to bot state files
- `lib/api-spec/openapi.yaml` — OpenAPI contract (source of truth)
- `python-app/trades/` — Bot state files (runtime_state.json, paper_trades.json, etc.)
- `python-app/logs/` — Debug logs and crash logs (JSONL format)
- `python-app/config.py` — Central configuration (all settings in one place)

## Architecture decisions

- The Python bot writes state to JSON files in `python-app/trades/`; the Node.js API server reads those files and serves them to the dashboard — no database needed
- The bot supports three strategies: trend_following, mean_reversion, breakout_momentum — auto-selected based on market regime
- Market data comes from Yahoo Finance (yfinance) — no broker API key needed for signal analysis
- MT5 integration is optional — the bot runs in paper trading mode without it
- All bot settings live in `python-app/config.py` with a 3-tier config system: env vars → saved_config.json → hardcoded fallbacks

## Product

- Real-time XAUUSD signal analysis using EMA/RSI/ATR on 3 timeframes (1H, 15M, 5M)
- Multi-strategy manager with auto-disable for underperforming strategies
- Trade quality scoring (0-100) and execution control filters
- Risk management: daily drawdown limits, consecutive loss protection, cooldowns
- Adaptive engine: dynamic lot sizing based on recent performance
- Local AI engine: statistical scoring, anomaly detection, regime classification
- Optional MetaTrader 5 integration for live/demo trade execution
- Telegram alerts for signals, strategy events, and risk alerts
- React dashboard for monitoring, analytics, and bot control

## User preferences

- Project is Python-based (bot engine) with TypeScript API + React dashboard

## Gotchas

- The API server must be running for the dashboard to show live data (it reads Python state files)
- The bot writes state to `python-app/trades/*.json` — these files are the bridge between Python and Node.js
- Python dependencies are installed system-wide via pip (not venv) — run `pip install -r python-app/requirements.txt` if needed
- MT5 is optional: the bot runs in paper trading simulation mode without it
- Always restart the API server workflow after updating route files in `artifacts/api-server/src/routes/`

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
