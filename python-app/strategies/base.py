"""
strategies/base.py
──────────────────
Common contract for every trading strategy in the bot.

A strategy is a small, focused object that answers ONE question:

    "Given the current market context, should I BUY, SELL, or NO TRADE?"

Each strategy also tells the manager which market regimes it prefers to
trade in via `regime_fit()`. This is what lets the manager dynamically
pick the right tool for the current market — for example, a mean
reversion strategy is great in ranging markets but terrible in strong
trends.

To add a new strategy, just:
  1. Create a new file in strategies/ (copy one of the existing three).
  2. Subclass `Strategy` and implement `evaluate()` and `regime_fit()`.
  3. Register it in strategies/__init__.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass
class StrategyContext:
    """
    Everything a strategy needs to make a decision, in one bundle.

    The manager builds this once per cycle and hands the same object to
    every strategy it asks. Strategies should treat it as read-only.
    """
    price:        float          # latest 5M close
    rsi_5m:       float          # RSI(14) on 5M
    bullish_1h:   bool           # 1H EMA_FAST > EMA_SLOW
    bullish_15m:  bool           # 15M EMA_FAST > EMA_SLOW
    atr:          float          # ATR(14) on 1H
    regime:       str            # "Trending Up" | "Trending Down" | "Ranging" | "Unknown"
    volatility:   str            # "High" | "Normal" | "Low" | "Unknown"
    data_1h:      pd.DataFrame   # 1H OHLCV — for strategies that need raw bars (e.g. breakout)


class Strategy:
    """Base class — see file docstring for how to add a new strategy."""

    # Override these in subclasses.
    name:         str = "base"
    display_name: str = "Base"
    description:  str = "Base strategy — do not use directly."

    def evaluate(self, ctx: StrategyContext) -> str:
        """Return 'BUY', 'SELL', or 'NO TRADE'. Subclasses must override."""
        raise NotImplementedError

    def regime_fit(self, regime: str, volatility: str) -> float:
        """
        How well this strategy fits the given market regime.
        Returns a score between 0.0 (terrible fit) and 1.0 (perfect fit).
        The manager uses this to rank strategies before picking one.
        """
        return 0.5  # neutral default

    def explain_fit(self, regime: str, volatility: str) -> str:
        """One short sentence explaining WHY this fit score was given."""
        return f"{self.display_name} is neutral in {regime} / {volatility} volatility."


def info(strategy: Strategy) -> dict[str, Any]:
    """Small helper to serialise a strategy's metadata for the dashboard / API."""
    return {
        "name":         strategy.name,
        "display_name": strategy.display_name,
        "description":  strategy.description,
    }
