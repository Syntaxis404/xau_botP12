"""
strategies/mean_reversion.py
────────────────────────────
Mean reversion strategy for ranging markets.

Idea
────
When the market is going nowhere (ranging), price tends to snap back to
the middle after stretching too far in either direction. This strategy
fades those stretches by buying deep oversold and selling deep
overbought conditions — but ONLY when the regime is "Ranging", because
fading a real trend is a quick way to lose money.

  BUY   → Regime is Ranging AND RSI(5M) < MR_DEEP_OVERSOLD
  SELL  → Regime is Ranging AND RSI(5M) > MR_DEEP_OVERBOUGHT

Why the deeper thresholds? In a range you want a really clear stretch
before you fade it — the shallower oversold/overbought used by the
trend strategy fires far too often in chop.
"""

from config import MR_DEEP_OVERSOLD, MR_DEEP_OVERBOUGHT
from strategies.base import Strategy, StrategyContext


class MeanReversion(Strategy):
    name         = "mean_reversion"
    display_name = "Mean Reversion"
    description  = "Fade RSI extremes in ranging markets — buy deep oversold, sell deep overbought."

    def evaluate(self, ctx: StrategyContext) -> str:
        # Only trade when we are actually in a range. Outside of that, this
        # strategy stays flat — let the trend strategy take over.
        if ctx.regime != "Ranging":
            return "NO TRADE"

        if ctx.rsi_5m < MR_DEEP_OVERSOLD:
            return "BUY"
        if ctx.rsi_5m > MR_DEEP_OVERBOUGHT:
            return "SELL"
        return "NO TRADE"

    def regime_fit(self, regime: str, volatility: str) -> float:
        # Mean reversion shines in calm ranges and gets dangerous when
        # ranges break out (high volatility often = breakout).
        if regime == "Ranging":
            if volatility == "Low":    return 1.00
            if volatility == "Normal": return 0.95
            return 0.55                                   # High vol — fading is risky
        if regime in ("Trending Up", "Trending Down"):
            return 0.10                                   # Never fade real trends
        return 0.35

    def explain_fit(self, regime: str, volatility: str) -> str:
        if regime == "Ranging" and volatility != "High":
            return "Market is ranging quietly — perfect for fading RSI extremes."
        if regime == "Ranging":
            return "Range with high volatility — mean reversion is workable but risky."
        return f"Mean reversion avoids {regime.lower()} markets — would get run over."
