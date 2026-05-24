"""
strategies/
───────────
Registry of all trading strategies available to the bot.

To add a new strategy:
  1. Create a new file in this folder (copy trend_following.py as a template).
  2. Add an entry to ALL_STRATEGIES below.

The strategy manager (`strategy_manager.py`) walks ALL_STRATEGIES to
score and pick the best fit for the current market regime.
"""

from strategies.base import Strategy, StrategyContext, info
from strategies.trend_following   import TrendFollowing
from strategies.mean_reversion    import MeanReversion
from strategies.breakout_momentum import BreakoutMomentum


# Order here is the default presentation order on the dashboard.
ALL_STRATEGIES: list[Strategy] = [
    TrendFollowing(),
    MeanReversion(),
    BreakoutMomentum(),
]


def get_strategy(name: str) -> Strategy | None:
    """Look up a registered strategy by its `name` field. Returns None if not found."""
    for s in ALL_STRATEGIES:
        if s.name == name:
            return s
    return None


__all__ = [
    "Strategy", "StrategyContext", "info",
    "ALL_STRATEGIES", "get_strategy",
    "TrendFollowing", "MeanReversion", "BreakoutMomentum",
]
