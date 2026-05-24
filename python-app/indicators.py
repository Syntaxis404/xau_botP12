"""
indicators.py
─────────────
Technical indicator calculations for XAUUSD.

All default periods come from config.py (RSI_PERIOD, ATR_PERIOD) so you
can change them in one place. EMA period must always be passed explicitly
because the strategy uses two different EMAs (EMA_FAST and EMA_SLOW).

Each indicator is provided in two forms:
  - <name>_series()  → returns a full pandas Series (used by backtesting)
  - current_<name>() → returns the latest scalar value (used by live trading)
"""

import pandas as pd
from config import RSI_PERIOD, ATR_PERIOD


# ── RSI (Relative Strength Index) ─────────────────────────────────────────────

def rsi_series(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    """Return a full RSI series for the given close prices."""
    delta    = close.diff()
    gain     = delta.clip(lower=0)
    loss     = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()
    rs       = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def current_rsi(close: pd.Series, period: int = RSI_PERIOD) -> float:
    """Return the most recent RSI value as a rounded float."""
    return round(rsi_series(close, period).iloc[-1], 2)


# ── EMA (Exponential Moving Average) ──────────────────────────────────────────

def ema_series(close: pd.Series, period: int) -> pd.Series:
    """Return a full EMA series for the given close prices and period."""
    return close.ewm(span=period, adjust=False).mean()


def current_ema(close: pd.Series, period: int) -> float:
    """Return the most recent EMA value as a rounded float."""
    return round(ema_series(close, period).iloc[-1], 2)


# ── ATR (Average True Range) ───────────────────────────────────────────────────

def atr_series(data: pd.DataFrame, period: int = ATR_PERIOD) -> pd.Series:
    """Return a full ATR series from an OHLCV DataFrame."""
    high  = data["High"]
    low   = data["Low"]
    close = data["Close"]
    true_range = (
        (high - low)
        .combine(abs(high - close.shift()), max)
        .combine(abs(low  - close.shift()), max)
    )
    return true_range.rolling(window=period).mean()


def current_atr(data: pd.DataFrame, period: int = ATR_PERIOD) -> float:
    """Return the most recent ATR value as a rounded float."""
    return round(atr_series(data, period).iloc[-1], 2)
