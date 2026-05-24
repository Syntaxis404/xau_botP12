"""
strategy.py
───────────
Signal generation logic for the XAUUSD multi-timeframe strategy.

All thresholds come from config.py (RSI_OVERSOLD, RSI_OVERBOUGHT) — edit
those values to tune the strategy without changing any code.

Strategy rules:
  BUY   → 1H Bullish (EMA_FAST > EMA_SLOW) AND 15M Bullish AND RSI(5M) < RSI_OVERSOLD
  SELL  → 1H Bearish (EMA_FAST < EMA_SLOW) AND 15M Bearish AND RSI(5M) > RSI_OVERBOUGHT
  Otherwise → NO TRADE
"""

from config import RSI_OVERSOLD, RSI_OVERBOUGHT


def evaluate_signal(bullish_1h: bool, bullish_15m: bool, rsi_5m: float) -> str:
    """
    Determine the trading signal based on multi-timeframe confluence.

    Args:
        bullish_1h:  True if 1H EMA_FAST > EMA_SLOW
        bullish_15m: True if 15M EMA_FAST > EMA_SLOW
        rsi_5m:      Current 5-minute RSI value

    Returns:
        "BUY", "SELL", or "NO TRADE"
    """
    if bullish_1h and bullish_15m and rsi_5m < RSI_OVERSOLD:
        return "BUY"
    if not bullish_1h and not bullish_15m and rsi_5m > RSI_OVERBOUGHT:
        return "SELL"
    return "NO TRADE"
