"""
risk_management.py
──────────────────
Session filtering and trade level calculations.

Functions:
  get_session()    → returns the current trading session name and active flag
  compute_sl_tp()  → returns (stop_loss, take_profit) for a given signal
"""

from datetime import datetime, timezone
from config import (
    LONDON_OPEN,
    LONDON_CLOSE,
    NY_OPEN,
    NY_CLOSE,
    SL_MULTIPLIER,
    TP_MULTIPLIER,
)


def get_session() -> tuple:
    """
    Determine the current trading session based on UTC time.

    Returns:
        (session_label: str, is_active: bool)

        Possible labels: "London", "New York", "London + New York", "Inactive"
    """
    hour        = datetime.now(timezone.utc).hour
    in_london   = LONDON_OPEN  <= hour < LONDON_CLOSE
    in_new_york = NY_OPEN      <= hour < NY_CLOSE

    if in_london and in_new_york:
        return "London + New York", True
    if in_london:
        return "London", True
    if in_new_york:
        return "New York", True
    return "Inactive", False


def is_active_session(hour: int) -> bool:
    """
    Check whether a given UTC hour falls within London or New York session.
    Used by the backtester when iterating over historical candles.

    Args:
        hour: UTC hour (0–23)

    Returns:
        True if inside an active session, False otherwise.
    """
    in_london   = LONDON_OPEN  <= hour < LONDON_CLOSE
    in_new_york = NY_OPEN      <= hour < NY_CLOSE
    return in_london or in_new_york


def compute_sl_tp(
    signal: str,
    price: float,
    atr: float,
    sl_multiplier: float | None = None,
    tp_multiplier: float | None = None,
) -> tuple:
    """
    Calculate stop loss and take profit levels from the ATR.

    Args:
        signal:        "BUY" or "SELL"
        price:         Current entry price
        atr:           Current ATR value
        sl_multiplier: Override the default SL multiplier (from adaptive_engine).
                       Uses config.SL_MULTIPLIER when None.
        tp_multiplier: Override the default TP multiplier (from adaptive_engine).
                       Uses config.TP_MULTIPLIER when None.

    Returns:
        (stop_loss: float, take_profit: float)
    """
    sl = sl_multiplier if sl_multiplier is not None else SL_MULTIPLIER
    tp = tp_multiplier if tp_multiplier is not None else TP_MULTIPLIER

    if signal == "BUY":
        stop_loss   = round(price - sl * atr, 2)
        take_profit = round(price + tp * atr, 2)
    else:  # SELL
        stop_loss   = round(price + sl * atr, 2)
        take_profit = round(price - tp * atr, 2)

    return stop_loss, take_profit
