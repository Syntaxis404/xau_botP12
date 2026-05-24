"""
config.py
─────────
Central configuration for the XAUUSD trading bot.

Edit this single file to change ANY setting — every other module imports
its parameters from here. Each section below is independent, so you can
tweak just one thing without touching anything else.

Sections (jump table):
  1. Telegram credentials
  2. Trading symbol
  3. Timeframes & history windows
  4. Indicators (RSI / EMA / ATR periods)
  5. Strategy thresholds (RSI overbought / oversold)
  6. Stop-loss & take-profit (ATR multipliers)
  7. Risk engine (capital protection)
  8. Trading sessions (UTC)
  9. News filter
 10. Paper trading
 11. Backtesting
 12. File paths
 13. Trade quality scoring
 14. Execution control
 15. Multi-strategy manager
"""

import os
import pytz

# ── 3-tier configuration loader ───────────────────────────────────────────────
# Priority (highest → lowest):
#   1. Replit Secrets  — os.getenv(...)
#   2. Saved config    — trades/saved_config.json (written by the setup wizard)
#   3. Hardcoded below — edit the *_FALLBACK constants for a quick backup
#
# This means you can import this project to a new Replit, fill in the wizard,
# and the bot will work without touching Secrets at all.

from saved_config import _saved as _sc  # noqa: E402 — loaded once at import

def _get(env_key: str, save_key: str = "", fallback: str = "") -> str:
    """Return first non-empty value from: env → saved_config → fallback."""
    return (
        os.getenv(env_key, "")
        or _sc.get(save_key or env_key, "")
        or fallback
    )


# ──────────────────────────────────────────────────────────────────────────────
# 1. TELEGRAM CREDENTIALS
# ──────────────────────────────────────────────────────────────────────────────
# How to get your credentials:
#   TOKEN:   Create a bot via @BotFather on Telegram → it gives you a token.
#   CHAT_ID: Send any message to your bot, then visit:
#            https://api.telegram.org/bot<TOKEN>/getUpdates
#            Look for "chat":{"id": <number>} — that number is your chat ID.

TELEGRAM_TOKEN_FALLBACK   = ""   # ← paste your bot token here as a hardcoded backup
TELEGRAM_CHAT_ID_FALLBACK = ""   # ← paste your chat ID here as a hardcoded backup

TELEGRAM_TOKEN   = _get("TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", TELEGRAM_TOKEN_FALLBACK)
TELEGRAM_CHAT_ID = _get("TELEGRAM_CHAT_ID",   "TELEGRAM_CHAT_ID",   TELEGRAM_CHAT_ID_FALLBACK)

# Aliases kept for backwards compatibility with older imports
TOKEN   = TELEGRAM_TOKEN
CHAT_ID = TELEGRAM_CHAT_ID


# ──────────────────────────────────────────────────────────────────────────────
# 2. TRADING SYMBOL
# ──────────────────────────────────────────────────────────────────────────────
# Yahoo Finance ticker for XAUUSD (gold futures).
SYMBOL = "GC=F"


# ──────────────────────────────────────────────────────────────────────────────
# 3. TIMEFRAMES & HISTORY WINDOWS
# ──────────────────────────────────────────────────────────────────────────────
# The bot uses three timeframes for multi-timeframe confluence.
# Each entry is (interval, period) — interval is the candle size and
# period is how much history to download (Yahoo Finance format).
TF_1H  = {"interval": "1h",  "period": "60d"}   # Higher timeframe trend
TF_15M = {"interval": "15m", "period": "8d"}    # Mid timeframe trend
TF_5M  = {"interval": "5m",  "period": "2d"}    # Entry timing
TF_1M  = {"interval": "1m",  "period": "1d"}    # M1 — entry confirmation only


# ──────────────────────────────────────────────────────────────────────────────
# 4. INDICATORS — period (lookback) settings
# ──────────────────────────────────────────────────────────────────────────────
RSI_PERIOD = 14    # Standard RSI period
ATR_PERIOD = 14    # Standard ATR period

EMA_FAST   = 50    # Fast EMA — short-term trend
EMA_SLOW   = 200   # Slow EMA — long-term trend
# Trend is "Bullish" when EMA_FAST > EMA_SLOW, "Bearish" otherwise.


# ──────────────────────────────────────────────────────────────────────────────
# 5. STRATEGY THRESHOLDS
# ──────────────────────────────────────────────────────────────────────────────
# RSI levels used to detect oversold / overbought conditions on the 5M chart.
RSI_OVERSOLD   = 30    # BUY signal allowed when RSI(5M) is BELOW this
RSI_OVERBOUGHT = 70    # SELL signal allowed when RSI(5M) is ABOVE this


# ──────────────────────────────────────────────────────────────────────────────
# 6. STOP LOSS & TAKE PROFIT — based on ATR
# ──────────────────────────────────────────────────────────────────────────────
SL_MULTIPLIER = 1.5   # Stop loss  = entry ± SL_MULTIPLIER × ATR(1H)
TP_MULTIPLIER = 2.5   # Take profit = entry ± TP_MULTIPLIER × ATR(1H)
# Default reward:risk = 2.5 / 1.5 ≈ 1.67


# ──────────────────────────────────────────────────────────────────────────────
# 7. RISK ENGINE — capital protection
# ──────────────────────────────────────────────────────────────────────────────
# Risk per trade as a fraction of account balance.
# 0.01 = 1 %  →  on a $10,000 account, max risk per trade = $100.
RISK_PER_TRADE_PCT = 0.01

# Maximum daily loss as a fraction of account balance.
# Once daily loss reaches this value, trading is paused until UTC midnight.
# 0.05 = 5 %  →  trading pauses after losing $500 on a $10,000 account.
MAX_DAILY_DRAWDOWN_PCT = 0.05

# Pause trading after this many consecutive losing trades.
MAX_CONSECUTIVE_LOSSES = 3

# Maximum number of trades that can be opened in a single UTC day.
MAX_TRADES_PER_DAY = 5

# XAUUSD contract specification:
#   1 standard lot = 100 oz of gold
#   $1 price move  = $100 P&L per lot
PIP_VALUE_PER_LOT = 100.0    # USD profit/loss per $1 price move, per lot

# Safety bounds for the calculated lot size.
MIN_LOT  = 0.01
MAX_LOT  = 5.00
LOT_STEP = 0.01              # Most brokers round to 0.01


# ──────────────────────────────────────────────────────────────────────────────
# 8. TRADING SESSIONS (UTC hours)
# ──────────────────────────────────────────────────────────────────────────────
# The bot only trades during London and New York sessions, when gold has
# enough liquidity and volatility for the strategy to work well.
LONDON_OPEN  = 8     # London opens at 08:00 UTC
LONDON_CLOSE = 17    # London closes at 17:00 UTC
NY_OPEN      = 13    # New York opens at 13:00 UTC
NY_CLOSE     = 22    # New York closes at 22:00 UTC


# ──────────────────────────────────────────────────────────────────────────────
# 9. NEWS FILTER
# ──────────────────────────────────────────────────────────────────────────────
# Trading is paused this many minutes before/after a high-impact USD event.
NEWS_WINDOW_MINUTES = 30
CALENDAR_URL = "https://cdn-nfs.faireconomy.media/ff_calendar_thisweek.json"
ET_ZONE      = pytz.timezone("America/New_York")

# Events containing any of these keywords are treated as high impact.
HIGH_IMPACT_KEYWORDS = [
    "CPI", "FOMC", "Federal Funds Rate", "Interest Rate",
    "NFP", "Non-Farm", "Non Farm", "Nonfarm",
    "Powell", "Unemployment", "GDP", "PPI", "PCE",
    "Retail Sales", "ISM", "Jobs",
]


# ──────────────────────────────────────────────────────────────────────────────
# 10. PAPER TRADING
# ──────────────────────────────────────────────────────────────────────────────
# Used as a fallback when no real broker balance is available
# (e.g. when MT5 is still in demo mode).
PAPER_STARTING_BALANCE = 10000.0

# If True, paper trades that don't hit TP or SL stay open indefinitely.
# If False, they're left open and re-checked on every run (current behaviour).
PAPER_AUTO_EXPIRE = False


# ──────────────────────────────────────────────────────────────────────────────
# 11. BACKTESTING
# ──────────────────────────────────────────────────────────────────────────────
BACKTEST_INTERVAL  = "1h"    # Candle size used by the historical simulation
BACKTEST_PERIOD    = "6mo"   # Lookback window for the backtest
BACKTEST_LOOKAHEAD = 50      # How many future candles to check for TP/SL hit


# ──────────────────────────────────────────────────────────────────────────────
# 11b. OPTIMIZER — strategy parameter sweep
# ──────────────────────────────────────────────────────────────────────────────
# The optimizer brute-force searches a grid of parameter combinations and ranks
# them by profit factor (or net P&L). Keep grids small for fast iteration —
# total combinations = product of all list lengths × OPT_INTERVALS length.
#
# Defaults below produce 3×3×2×3×3 = 162 runs per interval, ~30s on 6mo of 1h.

# ──────────────────────────────────────────────────────────────────────────────
# 10b. MARKET REGIME DETECTION (regime.py)
# ──────────────────────────────────────────────────────────────────────────────
# Tune these to match how aggressively the bot should classify trends and
# volatility. All values are unitless percentages or ratios.

REGIME_TREND_THRESHOLD_PCT  = 0.30   # EMA spread (% of slow EMA) needed to call "Trending"
REGIME_CONSISTENCY_LOOKBACK = 20     # how many recent candles vote on direction
REGIME_VOL_LOOKBACK         = 50     # rolling window used to compute "normal" ATR
REGIME_VOL_HIGH_RATIO       = 1.4    # current ATR ≥ this × average → High volatility
REGIME_VOL_LOW_RATIO        = 0.6    # current ATR ≤ this × average → Low volatility


OPT_INTERVALS         = ["1h"]                  # add "15m" to also sweep that timeframe
OPT_PERIOD            = "6mo"                   # history window per run

OPT_RSI_OVERSOLD      = [25, 30, 35]
OPT_RSI_OVERBOUGHT    = [65, 70, 75]
OPT_EMA_PAIRS         = [(20, 100), (50, 200)]  # (fast, slow) tuples
OPT_SL_MULTIPLIERS    = [1.0, 1.5, 2.0]
OPT_TP_MULTIPLIERS    = [2.0, 2.5, 3.0]

OPT_RANK_METRIC       = "profit_factor"         # one of: profit_factor, net_pnl, win_rate, expectancy
OPT_MIN_TRADES        = 5                       # ignore combos that produced fewer than this many trades
OPT_TOP_N             = 10                      # how many top results to keep / display


# ──────────────────────────────────────────────────────────────────────────────
# 13. TRADE QUALITY SCORING
# ──────────────────────────────────────────────────────────────────────────────
# Each potential trade setup is rated 0-100 across 8 dimensions.
# Adjust these thresholds to change how strict the grading is.
#
# Grade mapping:
#   SCORE_HIGH_THRESHOLD   and above → "High Quality"   (ideal setup)
#   SCORE_MEDIUM_THRESHOLD and above → "Medium Quality"  (acceptable)
#   Below SCORE_MEDIUM_THRESHOLD     → "Low Quality"     (avoid or size down)
SCORE_HIGH_THRESHOLD   = 70   # 70-100 = High Quality
SCORE_MEDIUM_THRESHOLD = 40   # 40-69  = Medium Quality
                               # 0-39   = Low Quality


# ──────────────────────────────────────────────────────────────────────────────
# 14. EXECUTION CONTROL
# ──────────────────────────────────────────────────────────────────────────────
# Controls which setups are actually allowed to open a paper trade.
# All thresholds map directly to the quality score (0-100) from trade_score.py.
#
# Blocking rules:
#   1. Low Priority (score < SCORE_MEDIUM_THRESHOLD) — always blocked
#   2. High volatility — score must reach EXEC_HIGH_VOL_MIN_SCORE
#   3. Ranging market  — score must reach EXEC_RANGING_MIN_SCORE
#   4. Losing streak   — score must reach EXEC_LOSS_STREAK_MIN_SCORE
#                        after EXEC_LOSS_STREAK_TRIGGER consecutive losses

EXEC_BLOCK_LOW_QUALITY     = True   # Block any setup scoring below SCORE_MEDIUM_THRESHOLD
EXEC_HIGH_VOL_MIN_SCORE    = 60     # Min score needed when volatility == "High"
EXEC_RANGING_MIN_SCORE     = 55     # Min score needed when regime == "Ranging"
EXEC_LOSS_STREAK_TRIGGER   = 2      # Start raising the bar after this many consecutive losses
EXEC_LOSS_STREAK_MIN_SCORE = 65     # Min score required while a losing streak is active
EXEC_MAX_RECENT_DECISIONS  = 20     # Decision ring-buffer size in execution_state.json


# ──────────────────────────────────────────────────────────────────────────────
# 15. MULTI-STRATEGY MANAGER
# ──────────────────────────────────────────────────────────────────────────────
# The strategy manager dynamically picks a strategy based on the current
# market regime + recent performance. Each strategy has a master on/off
# switch and an auto-disable safety net for runs of bad performance.
#
# Mean reversion uses DEEPER oversold/overbought thresholds than the
# trend-following strategy — fading mild extremes in a range is noisy
# and unprofitable. Breakout momentum needs a price break of the last N
# 1H bars confirmed by RSI in the same direction.

# Master enable/disable per strategy (turn off to remove from selection)
STRATEGIES_ENABLED = {
    "trend_following":   True,
    "mean_reversion":    True,
    "breakout_momentum": True,
}

# Mean reversion thresholds (deeper than trend strategy on purpose)
MR_DEEP_OVERSOLD     = 25     # BUY when RSI(5M) is below this in ranges
MR_DEEP_OVERBOUGHT   = 75     # SELL when RSI(5M) is above this in ranges

# Breakout momentum thresholds
BO_LOOKBACK_BARS     = 20     # Compare current price against this many prior 1H bars
BO_MOMENTUM_RSI_BUY  = 55     # RSI(5M) must be above this to confirm a bullish breakout
BO_MOMENTUM_RSI_SELL = 45     # RSI(5M) must be below this to confirm a bearish breakout

# Auto enable/disable safety net
STRATEGY_RECENT_WINDOW         = 10   # How many recent trades count as "recent"
STRATEGY_AUTO_DISABLE_MIN      = 5    # Need at least this many recent trades before judging
STRATEGY_AUTO_DISABLE_WINRATE  = 30.0 # Below this recent win rate (%) → auto-disable
STRATEGY_AUTO_DISABLE_COOLDOWN = 5    # Re-enable after this many *new* recorded trades elapse

# ── Health scoring & performance protection ───────────────────────────────────
# Additional auto-disable triggers (checked alongside the win rate rule above).
# Any ONE of these is enough to bench the strategy for STRATEGY_AUTO_DISABLE_COOLDOWN trades.
STRATEGY_MAX_CONSECUTIVE_LOSSES = 3     # Auto-disable after this many consecutive losses
STRATEGY_MIN_PROFIT_FACTOR      = 0.7   # Auto-disable when profit factor drops below this
                                         #   (only enforced once STRATEGY_AUTO_DISABLE_MIN trades done)
STRATEGY_MAX_DRAWDOWN_PCT       = 20.0  # Auto-disable when per-strategy drawdown exceeds this %
                                         #   (measured against PAPER_STARTING_BALANCE)

# Warning alerts — sent before a strategy is actually disabled.
STRATEGY_WARNING_WINRATE        = 40.0  # Send a warning alert when win rate falls below this
STRATEGY_WARNING_CONSECUTIVE    = 2     # Send a warning after this many consecutive losses

# Set to True to send Telegram alerts on disable / recovery / warning events.
STRATEGY_TELEGRAM_ALERTS        = True


# ──────────────────────────────────────────────────────────────────────────────
# 16. TRADE COOLDOWN & OVERTRADING PROTECTION
# ──────────────────────────────────────────────────────────────────────────────
# The cooldown manager pauses new trade entries when ANY of these conditions
# is met. All durations are in minutes. Thresholds marked "global" apply
# across all strategies combined — not per-strategy.

# ── Condition 1: Consecutive losses ──────────────────────────────────────────
COOLDOWN_CONSECUTIVE_LOSSES   = 3    # Global consecutive losses before cooldown
COOLDOWN_CONSECUTIVE_DURATION = 60   # How many minutes to pause after triggering

# ── Condition 2: Trade frequency (overtrading) ────────────────────────────────
COOLDOWN_MAX_TRADES_PER_WINDOW = 5   # Max trades allowed inside the rolling window
COOLDOWN_FREQUENCY_WINDOW_MIN  = 60  # Rolling window length in minutes
COOLDOWN_FREQUENCY_DURATION    = 30  # Cooldown duration after overtrading
COOLDOWN_WARN_TRADES           = 4   # Send an overtrading warning at this many trades
                                      #   (one below the limit, so the bot can alert early)

# ── Condition 3: Extreme volatility ───────────────────────────────────────────
COOLDOWN_VOLATILITY_ATR_RATIO  = 2.0 # ATR ratio above this = extreme volatility
                                      #   (regime.py's atr_ratio: 1.0 = baseline ATR)
COOLDOWN_VOLATILITY_BASE_MIN   = 45  # Base pause duration for extreme volatility
                                      #   Actual duration scales with how extreme the
                                      #   ATR ratio is (more extreme = longer pause)

# ── Alerts ────────────────────────────────────────────────────────────────────
COOLDOWN_TELEGRAM_ALERTS = True  # Send Telegram alerts on activate / expire / warning


# ──────────────────────────────────────────────────────────────────────────────
# 17. MT5 DEMO TRADING
# ──────────────────────────────────────────────────────────────────────────────
# Credentials for your MetaTrader 5 DEMO account.
# Leave MT5_LOGIN = 0 to run in simulation mode (no real MT5 connection).
#
# To enable real MT5 demo execution:
#   1. Run on a Windows machine with MetaTrader 5 terminal installed.
#   2. pip install MetaTrader5
#   3. Open the MT5 terminal and log into your demo account.
#   4. Set MT5_LOGIN, MT5_PASSWORD, MT5_SERVER below (or via env vars).
#   5. Run: python mt5_trading.py
#
# Reference: https://www.mql5.com/en/docs/python_metatrader5

# Fallback values — fill these in if you don't use Replit Secrets or the wizard
MT5_LOGIN_FALLBACK    = 0    # ← your demo account number (integer)
MT5_PASSWORD_FALLBACK = ""   # ← your demo account password
MT5_SERVER_FALLBACK   = ""   # ← broker server, e.g. "MetaQuotes-Demo"

MT5_LOGIN    = int(_get("MT5_LOGIN",    "MT5_LOGIN",    str(MT5_LOGIN_FALLBACK)) or "0")
MT5_PASSWORD = _get("MT5_PASSWORD", "MT5_PASSWORD", MT5_PASSWORD_FALLBACK)
MT5_SERVER   = _get("MT5_SERVER",   "MT5_SERVER",   MT5_SERVER_FALLBACK)

# Symbol name on your broker — Exness uses "XAUUSDm"; others may use "XAUUSD",
# "XAUUSD.", "XAUUSD#", or "GOLD".  The bot auto-detects the correct name at
# startup, but this value is the first candidate tried (and the env-var override).
MT5_SYMBOL   = os.getenv("MT5_SYMBOL",       "XAUUSDm")

# URL of your Replit deployment — used by the Windows bot to push MT5 status
# directly to the dashboard without needing a file sync or git push.
# Example: https://your-slug.repl.co
# Leave empty to disable the push (file-based sync is used instead).
REPLIT_API_URL = os.getenv("REPLIT_API_URL", "")

# Trade execution settings
MT5_MAGIC     = 20260522  # Magic number — uniquely tags all bot orders so they
                            #   can be filtered from manual trades
MT5_DEVIATION = 10         # Maximum price slippage allowed in points
MT5_TIMEOUT   = 10_000    # Terminal connection timeout in milliseconds

# Set to True to send Telegram alerts for MT5 events (opens, closes, errors)
MT5_TELEGRAM_ALERTS = True


# ──────────────────────────────────────────────────────────────────────────────
# 7b. ADVANCED RISK MANAGEMENT
# ──────────────────────────────────────────────────────────────────────────────
# Daily loss limit in absolute USD.  0 = use MAX_DAILY_DRAWDOWN_PCT instead.
# Example: 500.0 means trading stops if the day's loss exceeds $500.
DAILY_LOSS_LIMIT_USD = 0.0

# How many minutes to pause after hitting MAX_CONSECUTIVE_LOSSES.
# 0 = stay paused until manual intervention or next UTC midnight.
CONSECUTIVE_LOSS_COOLDOWN_MINUTES = 60

# Maximum allowed spread in points.  For XAUUSD, 1 point ≈ $0.01.
# Typical spreads: tight broker 5-20 pts, wider broker 30-80 pts.
# 0 = spread filter disabled (no MT5 connection in simulation mode).
MAX_SPREAD_POINTS = 50

# Trading Session Protection — avoids low-liquidity and rollover periods.
SESSION_PROTECT_ENABLE  = True    # Block when BOTH London and NY are closed
ROLLOVER_PROTECT_ENABLE = True    # Block trades around the daily rollover
ROLLOVER_HOUR_UTC       = 22      # Rollover at 22:00 UTC (broker midnight)
ROLLOVER_WINDOW_MINUTES = 15      # Block ± this many minutes around rollover


# ──────────────────────────────────────────────────────────────────────────────
# 12. FILE PATHS
# ──────────────────────────────────────────────────────────────────────────────
TRADES_DIR    = "trades"
LOGS_DIR      = "logs"
DATA_DIR      = "data"
ANALYTICS_DIR = "analytics"

# ── Structured logging directories (auto-created at first write) ───────────────
CYCLES_DIR  = os.path.join(LOGS_DIR,      "cycles")   # per-cycle JSONL
EVENTS_DIR  = os.path.join(LOGS_DIR,      "events")   # runtime events JSONL

# ── Key snapshot files (single-record JSON — dashboard live feed) ──────────────
LAST_CYCLE_FILE   = os.path.join(TRADES_DIR,    "last_cycle.json")
ACTIVITY_LOG_FILE = os.path.join(TRADES_DIR,    "activity_log.json")

# ── Shadow / AI dataset files ─────────────────────────────────────────────────
SHADOW_DECISIONS_FILE = os.path.join(ANALYTICS_DIR, "shadow_decisions.jsonl")
SHADOW_ACTIVE_FILE    = os.path.join(ANALYTICS_DIR, "shadow_active.json")
SHADOW_STATS_FILE     = os.path.join(ANALYTICS_DIR, "shadow_stats.json")

TRADES_LOG_FILE       = os.path.join(TRADES_DIR, "trades_log.csv")
PAPER_TRADES_FILE     = os.path.join(TRADES_DIR, "paper_trades.json")
RISK_STATE_FILE       = os.path.join(TRADES_DIR, "risk_state.json")
RISK_ADVANCED_FILE    = os.path.join(TRADES_DIR, "risk_advanced.json")
RISK_CONFIG_FILE      = os.path.join(TRADES_DIR, "risk_config.json")
OPT_RESULTS_FILE      = os.path.join(TRADES_DIR, "optimization_results.json")
EXEC_STATE_FILE       = os.path.join(TRADES_DIR, "execution_state.json")
STRATEGY_STATS_FILE   = os.path.join(TRADES_DIR, "strategy_stats.json")
COOLDOWN_STATE_FILE   = os.path.join(TRADES_DIR, "cooldown_state.json")
MT5_STATE_FILE        = os.path.join(TRADES_DIR, "mt5_state.json")
SIGNAL_QUALITY_FILE   = os.path.join(TRADES_DIR, "signal_quality.json")
DEBUG_LOG_FILE        = os.path.join(LOGS_DIR,   "debug_log.jsonl")

# ── Debug / Trade Replay settings ────────────────────────────────────────────
# DEBUG_TELEGRAM_SIMPLE — append a compact conditions checklist to each
# Telegram alert. Useful for quickly seeing which conditions passed/failed
# without reading the full dashboard. Set False to keep alerts shorter.
DEBUG_TELEGRAM_SIMPLE = True

LOG_HEADERS = [
    "timestamp", "signal", "entry_price", "rsi_5m",
    "ema50_1h", "ema200_1h", "atr", "stop_loss", "take_profit",
    "session", "trend_1h", "trend_15m",
]

# ──────────────────────────────────────────────────────────────────────────────
# 18. SIGNAL ENTRY FILTERS
# ──────────────────────────────────────────────────────────────────────────────
# Advanced pre-trade filters that evaluate each signal for quality before
# execution. All filters are independent; any failed filter blocks the trade.
# Disable individual filters by setting their ENABLE flag to False.

# ── M1 Multi-Timeframe Confirmation ──────────────────────────────────────────
# Last N M1 candles must align (≥ 67%) with the trade direction before entry.
MTF_M1_ENABLE    = True   # Require M1 candle alignment
MTF_M1_CANDLES   = 3      # Number of consecutive M1 candles to check

# ── Trend Strength Filter ─────────────────────────────────────────────────────
# EMA50/EMA200 separation must exceed this threshold — prevents entries in
# flat / compressed markets where the trend signal is unreliable.
TREND_FILTER_ENABLE   = True
TREND_MIN_EMA_SEP_PCT = 0.02   # Min separation as % of EMA200 on the 1H chart
                                 # 0.02% ≈ $0.50 on gold at $2,500

# ── Range Market Detection ────────────────────────────────────────────────────
# Blocks trend-following signals when the market is clearly in a range.
# Uses ATR ratio (current vs. baseline) combined with the regime classifier.
RANGE_BLOCK_TREND_SIGNALS  = True
RANGE_ATR_RATIO_THRESHOLD  = 0.65   # ATR ratio below this → classified as range

# ── Volatility Filter ─────────────────────────────────────────────────────────
# Rejects trades when the market is too quiet (spreads eat profit) OR
# too wild (stop-losses become unreliable). ATR measured as % of price.
VOLATILITY_FILTER_ENABLE = True
VOLATILITY_ATR_MIN_PCT   = 0.0008   # Below = too quiet, skip entry
VOLATILITY_ATR_MAX_PCT   = 0.0200   # Above = too wild,  skip entry

# ── Session Priority Scoring ──────────────────────────────────────────────────
# Scores the current session: peak (London+NY) > active > low > dead.
# Does NOT hard-block — contributes to the composite filter score instead.
SESSION_PRIORITY_ENABLE = True

# ── Fake Breakout Protection ──────────────────────────────────────────────────
# Only active for BreakoutMomentum signals. Requires the last N M5 candles
# to have CLOSED beyond the breakout level to confirm the move is real.
FAKEOUT_PROTECT_ENABLE    = True
FAKEOUT_CONFIRM_CANDLES   = 2     # M5 candles that must hold beyond breakout

# ── Composite gate ─────────────────────────────────────────────────────────────
# Trades scoring below this composite filter score (0-100) are blocked
# even if all individual hard-block filters pass. Raise to be more selective.
SIGNAL_FILTER_MIN_SCORE = 40


# ──────────────────────────────────────────────────────────────────────────────
# 19. ADAPTIVE ENGINE
# ──────────────────────────────────────────────────────────────────────────────
# Central adaptive intelligence system. Controls dynamic lot sizing, adaptive
# SL/TP multipliers, risk mode classification, and the "dangerous" regime flag.

# ── Dangerous Regime Detection ────────────────────────────────────────────────
# ATR ratio at or above this value = extreme volatility spike (news, gaps, etc.)
ADAPTIVE_DANGEROUS_ATR_RATIO  = 2.5

# If volatility == High AND directional consistency is below this % → dangerous
ADAPTIVE_DANGEROUS_CONSISTENCY = 40.0

# ── Risk Mode Thresholds (consecutive losses to escalate) ─────────────────────
ADAPTIVE_CAUTIOUS_LOSSES = 1   # ≥1 loss  → CAUTIOUS (0.75× lot)
ADAPTIVE_REDUCED_LOSSES  = 2   # ≥2 losses → REDUCED  (0.50× lot)
ADAPTIVE_MINIMAL_LOSSES  = 3   # ≥3 losses → MINIMAL  (0.25× lot)

# ── Lot Multipliers by Risk Mode ──────────────────────────────────────────────
ADAPTIVE_LOT_NORMAL   = 1.00   # NORMAL   — full position sizing
ADAPTIVE_LOT_CAUTIOUS = 0.75   # CAUTIOUS — slight reduction
ADAPTIVE_LOT_REDUCED  = 0.50   # REDUCED  — half position
ADAPTIVE_LOT_MINIMAL  = 0.25   # MINIMAL  — survival mode (SAFE = 0)

# ── Adaptive SL/TP Multipliers ────────────────────────────────────────────────
# Low volatility: tighter stops and targets
ADAPTIVE_SL_LOW_VOL   = 1.0
ADAPTIVE_TP_LOW_VOL   = 2.0

# High volatility: wider stops to avoid noise-driven stop-outs
ADAPTIVE_SL_HIGH_VOL  = 2.0
ADAPTIVE_TP_HIGH_VOL  = 3.0

# Dangerous / Minimal mode: maximum protection
ADAPTIVE_SL_DANGEROUS = 2.5
ADAPTIVE_TP_DANGEROUS = 2.5

# ── Alerts ────────────────────────────────────────────────────────────────────
ADAPTIVE_TELEGRAM_ALERTS = True   # Send alert when Risk Mode changes

# ── State file ────────────────────────────────────────────────────────────────
ADAPTIVE_STATE_FILE = os.path.join(TRADES_DIR, "adaptive_state.json")


# ──────────────────────────────────────────────────────────────────────────────
# 20. SMART COOLDOWNS (additions to section 16)
# ──────────────────────────────────────────────────────────────────────────────

# ── Condition 4: Fake breakout detected ───────────────────────────────────────
# After a confirmed fake breakout, pause new breakout_momentum trades.
COOLDOWN_FAKEOUT_DURATION = 45   # Minutes to pause after a fakeout is detected
COOLDOWN_FAKEOUT_ENABLE   = True

# ── Condition 5: Spread anomaly ───────────────────────────────────────────────
# Pause when spread is abnormally wide (ratio of current vs normal spread).
# E.g. 2.5 = pause when spread is 2.5× the baseline MAX_SPREAD_POINTS.
COOLDOWN_SPREAD_RATIO_TRIGGER = 2.5   # Spread × baseline before cooldown fires
COOLDOWN_SPREAD_DURATION      = 20    # Minutes to pause on spread anomaly
COOLDOWN_SPREAD_ENABLE        = True


# ──────────────────────────────────────────────────────────────────────────────
# 21. LOCAL AI ENGINE
# ──────────────────────────────────────────────────────────────────────────────
# Motor IA completamente local — sin APIs externas, sin costos, sin latencia de red.
# Usa modelos estadísticos, scoring heurístico y sistemas de reglas adaptativas para:
#   - Clasificar el régimen de mercado (trending/ranging/dangerous/unstable/favorable)
#   - Filtrar setups con scoring probabilístico multi-factor
#   - Detectar anomalías con Z-score sobre ventana deslizante
#   - Optimizar rendimiento analizando historial de trades
#   - Registrar decisiones IA con contexto completo (JSONL rotativo)

# Habilitar/deshabilitar el motor IA completo
AI_ENABLED = True

# ── Detección de anomalías ────────────────────────────────────────────────────
# Umbral Z-score por encima del cual una métrica se marca como anómala
AI_ANOMALY_ZSCORE_THRESHOLD = 2.5
# Tamaño de la ventana deslizante (ciclos) para calcular el baseline
AI_ANOMALY_WINDOW_SIZE = 25

# ── Filtro de trades ──────────────────────────────────────────────────────────
# Score mínimo de probabilidad IA (0-100) para considerar un trade favorable.
# La IA es advisory — por debajo de este umbral agrega advertencia pero NO bloquea.
AI_FILTER_PROBABILITY_GATE = 42

# ── Optimizador de rendimiento ────────────────────────────────────────────────
# Mínimo de trades cerrados necesarios para generar recomendaciones adaptativas
AI_OPTIMIZE_MIN_TRADES = 8

# ── Log de decisiones ─────────────────────────────────────────────────────────
AI_LOG_DECISIONS   = True
AI_LOG_MAX_ENTRIES = 500
AI_LOG_FILE        = os.path.join(LOGS_DIR, "ai_decisions.jsonl")

# ── Archivo de estado ─────────────────────────────────────────────────────────
AI_STATE_FILE = os.path.join(TRADES_DIR, "ai_state.json")


# Create required directories on import so other modules never have to.
for _dir in (TRADES_DIR, LOGS_DIR, DATA_DIR):
    os.makedirs(_dir, exist_ok=True)
