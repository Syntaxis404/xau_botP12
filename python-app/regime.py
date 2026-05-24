"""
regime.py
─────────
Market regime detection for XAUUSD.

A "regime" is the personality of the market at this moment — is it
trending up, trending down, or just stuck in a range? Is it calm or
volatile? Knowing the regime helps you understand why a signal might
work today and not tomorrow.

The detector combines three simple, well-known measurements:

  1. Trend direction & strength    — based on the spread between the
                                      fast and slow EMAs (50 vs 200).
  2. Directional consistency       — how often recent closes sat on
                                      the same side of the fast EMA.
                                      A ranging market flips back and
                                      forth, a trending one stays put.
  3. Volatility (ATR-based)        — current ATR vs its rolling
                                      average, expressed as a % of
                                      price.

All thresholds live in config.py (REGIME_* settings) so they're easy
to tune without touching this file.

Public API:
    detect_regime(data_1h)  → dict   # full report
    quick_label(report)      → str   # short human-readable summary
"""

import pandas as pd

from config import (
    EMA_FAST, EMA_SLOW, ATR_PERIOD,
    REGIME_TREND_THRESHOLD_PCT,
    REGIME_CONSISTENCY_LOOKBACK,
    REGIME_VOL_HIGH_RATIO,
    REGIME_VOL_LOW_RATIO,
    REGIME_VOL_LOOKBACK,
    ADAPTIVE_DANGEROUS_ATR_RATIO,
    ADAPTIVE_DANGEROUS_CONSISTENCY,
)
from indicators import ema_series, atr_series


# Regime constants — kept as strings so they're easy to read in logs/JSON
TREND_UP   = "Trending Up"
TREND_DOWN = "Trending Down"
RANGING    = "Ranging"

VOL_HIGH   = "High"
VOL_NORMAL = "Normal"
VOL_LOW    = "Low"


def detect_regime(data: pd.DataFrame) -> dict:
    """
    Classify the current market regime from a 1H OHLCV DataFrame.

    Args:
        data: 1H candle DataFrame with at least Open/High/Low/Close columns.
              Should contain at least max(EMA_SLOW, ATR_PERIOD + lookbacks)
              candles to produce a stable reading.

    Returns:
        dict with:
            regime           — "Trending Up" | "Trending Down" | "Ranging"
            volatility       — "High" | "Normal" | "Low"
            label            — combined human-readable label
            trend_strength   — % spread between fast/slow EMAs (0+)
            consistency      — 0..100, % of recent closes on one side
            atr_pct          — current ATR as a % of current price
            atr_ratio        — current ATR vs its lookback average
            available        — False if not enough data
    """
    # Guard: not enough data → return an "Unknown" report instead of crashing
    needed = max(EMA_SLOW, ATR_PERIOD + REGIME_VOL_LOOKBACK, REGIME_CONSISTENCY_LOOKBACK) + 5
    if data is None or data.empty or len(data) < needed:
        return {
            "regime":         "Unknown",
            "volatility":     "Unknown",
            "label":          "Unknown — not enough data",
            "trend_strength": 0.0,
            "consistency":    0.0,
            "atr_pct":        0.0,
            "atr_ratio":      0.0,
            "available":      False,
        }

    close = data["Close"]
    ema_f = ema_series(close, EMA_FAST)
    ema_s = ema_series(close, EMA_SLOW)
    atr   = atr_series(data, ATR_PERIOD)

    last_close = float(close.iloc[-1])
    last_ema_f = float(ema_f.iloc[-1])
    last_ema_s = float(ema_s.iloc[-1])
    last_atr   = float(atr.iloc[-1])

    # ── 1. Trend strength & direction ──────────────────────────────────────
    trend_strength_pct = abs(last_ema_f - last_ema_s) / last_ema_s * 100.0

    # ── 2. Directional consistency: % of last N closes above the fast EMA
    look = REGIME_CONSISTENCY_LOOKBACK
    recent_close = close.iloc[-look:]
    recent_ema   = ema_f.iloc[-look:]
    above_count  = int((recent_close > recent_ema).sum())
    above_pct    = above_count / look * 100.0
    consistency  = max(above_pct, 100.0 - above_pct)   # 50 = pure noise, 100 = perfectly one-sided

    # Classification — needs both meaningful spread AND directional consistency
    bullish = last_ema_f > last_ema_s
    strong  = trend_strength_pct >= REGIME_TREND_THRESHOLD_PCT and consistency >= 60.0

    if strong and bullish:
        regime = TREND_UP
    elif strong and not bullish:
        regime = TREND_DOWN
    else:
        regime = RANGING

    # ── 3. Volatility regime — ATR relative to its own rolling average ────
    atr_pct       = last_atr / last_close * 100.0
    avg_atr       = float(atr.iloc[-REGIME_VOL_LOOKBACK:].mean())
    atr_ratio     = last_atr / avg_atr if avg_atr > 0 else 1.0

    if atr_ratio >= REGIME_VOL_HIGH_RATIO:
        volatility = VOL_HIGH
    elif atr_ratio <= REGIME_VOL_LOW_RATIO:
        volatility = VOL_LOW
    else:
        volatility = VOL_NORMAL

    # ── 4. Dangerous/Unstable regime ──────────────────────────────────────────
    # Market is classified as Dangerous when conditions make reliable trading
    # very difficult: extreme ATR spikes, high volatility with low directional
    # consistency, or a ranging + high-volatility "chop" environment.
    dangerous = (
        atr_ratio >= ADAPTIVE_DANGEROUS_ATR_RATIO
        or (volatility == VOL_HIGH and consistency < ADAPTIVE_DANGEROUS_CONSISTENCY)
        or (regime == RANGING and volatility == VOL_HIGH)
    )

    label = f"{regime} · {volatility} Volatility"
    if dangerous:
        label = f"⚠️ Dangerous ({regime} · {volatility})"

    return {
        "regime":         regime,
        "volatility":     volatility,
        "dangerous":      dangerous,
        "label":          label,
        "trend_strength": round(trend_strength_pct, 3),
        "consistency":    round(consistency, 1),
        "atr_pct":        round(atr_pct, 3),
        "atr_ratio":      round(atr_ratio, 2),
        "available":      True,
    }


def quick_label(report: dict) -> str:
    """Return the short combined regime label (safe on Unknown reports)."""
    return report.get("label", "Unknown")


def emoji_for(report: dict) -> str:
    """Return a single emoji that visually represents the regime."""
    if not report.get("available"):
        return "❔"
    r, v = report["regime"], report["volatility"]
    if r == TREND_UP:   return "🚀" if v == VOL_HIGH else "📈"
    if r == TREND_DOWN: return "💥" if v == VOL_HIGH else "📉"
    return "🌪" if v == VOL_HIGH else "😴" if v == VOL_LOW else "↔️"


if __name__ == "__main__":
    # Quick manual test using live data
    from market_data import fetch_ohlcv
    df = fetch_ohlcv("1h", "1mo")
    rep = detect_regime(df)
    print(f"{emoji_for(rep)}  {rep['label']}")
    for k, v in rep.items():
        print(f"   {k}: {v}")
