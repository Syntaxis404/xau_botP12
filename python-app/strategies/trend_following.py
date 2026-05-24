"""
strategies/trend_following.py
─────────────────────────────
Multi-timeframe trend-following strategy.

Idea
────
Trade WITH the dominant trend, but only enter on a pullback.

  BUY   → 1H and 15M are both bullish (EMA_FAST > EMA_SLOW)
          AND RSI(5M) has dipped below RSI_OVERSOLD (pullback in an uptrend).
  SELL  → 1H and 15M are both bearish
          AND RSI(5M) has popped above RSI_OVERBOUGHT (pullback in a downtrend).

This is the bot's original strategy — it lives best in clean trending
markets and struggles in choppy ranges.
"""

from config import RSI_OVERSOLD, RSI_OVERBOUGHT
from strategies.base import Strategy, StrategyContext


class TrendFollowing(Strategy):
    name         = "trend_following"
    display_name = "Trend Following"
    description  = "Buy pullbacks in uptrends, sell rallies in downtrends (EMA + RSI)."

    def evaluate(self, ctx: StrategyContext) -> str:
        if ctx.bullish_1h and ctx.bullish_15m and ctx.rsi_5m < RSI_OVERSOLD:
            return "BUY"
        if (not ctx.bullish_1h) and (not ctx.bullish_15m) and ctx.rsi_5m > RSI_OVERBOUGHT:
            return "SELL"
        return "NO TRADE"

    def regime_fit(self, regime: str, volatility: str) -> float:
        # Best in clean trends with normal/low volatility — high vol shakes
        # us out of pullback entries before they can recover.
        if regime in ("Trending Up", "Trending Down"):
            if volatility == "High":   return 0.65
            if volatility == "Low":    return 0.75
            return 1.00                                   # Normal volatility — ideal
        if regime == "Ranging":
            return 0.15                                   # Trends needed — bad fit
        return 0.40                                       # Unknown — small but non-zero

    def explain_fit(self, regime: str, volatility: str) -> str:
        if regime in ("Trending Up", "Trending Down"):
            return f"Strong {regime.lower()} market — ideal for following the trend."
        if regime == "Ranging":
            return "Market is ranging — trend-following will get chopped up."
        return "Market regime unclear — using trend-following as a safe default."
