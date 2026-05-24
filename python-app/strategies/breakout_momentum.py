"""
strategies/breakout_momentum.py
───────────────────────────────
Breakout momentum strategy.

Idea
────
When price breaks above the highest high of the last N 1H bars (or
below the lowest low), with RSI showing momentum in the same direction,
the market is often starting a new directional move. We jump on that
move.

  BUY   → 5M price closes above the highest high of the last N 1H bars
          AND RSI(5M) > BO_MOMENTUM_RSI_BUY (momentum confirms strength)
  SELL  → 5M price closes below the lowest low  of the last N 1H bars
          AND RSI(5M) < BO_MOMENTUM_RSI_SELL

This works best when volatility is expanding — quiet markets rarely
break cleanly out of their range.
"""

from config import (
    BO_LOOKBACK_BARS,
    BO_MOMENTUM_RSI_BUY,
    BO_MOMENTUM_RSI_SELL,
)
from strategies.base import Strategy, StrategyContext


class BreakoutMomentum(Strategy):
    name         = "breakout_momentum"
    display_name = "Breakout Momentum"
    description  = "Trade breakouts of recent N-bar highs/lows confirmed by RSI momentum."

    def evaluate(self, ctx: StrategyContext) -> str:
        # Need enough 1H bars to look back; bail safely otherwise.
        if ctx.data_1h is None or ctx.data_1h.empty or len(ctx.data_1h) < BO_LOOKBACK_BARS + 1:
            return "NO TRADE"

        # Exclude the most recent (still-forming) bar from the comparison so
        # we don't compare price against itself.
        prior_bars = ctx.data_1h.iloc[-(BO_LOOKBACK_BARS + 1):-1]
        recent_high = float(prior_bars["High"].max())
        recent_low  = float(prior_bars["Low"].min())

        if ctx.price > recent_high and ctx.rsi_5m > BO_MOMENTUM_RSI_BUY:
            return "BUY"
        if ctx.price < recent_low  and ctx.rsi_5m < BO_MOMENTUM_RSI_SELL:
            return "SELL"
        return "NO TRADE"

    def regime_fit(self, regime: str, volatility: str) -> float:
        # Breakouts need volatility expansion. Calm markets rarely break
        # cleanly out of their range — most breakouts in low vol fail.
        if volatility == "High":
            if regime in ("Trending Up", "Trending Down"): return 1.00
            if regime == "Ranging":                        return 0.85
            return 0.70
        if volatility == "Normal":
            if regime in ("Trending Up", "Trending Down"): return 0.65
            return 0.45
        return 0.15  # Low or Unknown volatility — breakouts unlikely to follow through

    def explain_fit(self, regime: str, volatility: str) -> str:
        if volatility == "High":
            return f"{volatility} volatility in {regime.lower()} market — ideal for momentum breakouts."
        if volatility == "Normal":
            return "Normal volatility — breakouts possible but less reliable."
        return "Volatility is low — breakouts rarely follow through. Avoiding."
