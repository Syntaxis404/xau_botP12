"""
trade_score.py
──────────────
Trade setup quality scorer for the XAUUSD bot.

Every potential trade (or signal evaluation cycle) is rated from 0 to 100
across eight dimensions. The final score classifies the setup as:

  High Quality   (70-100) — all or most conditions strongly aligned
  Medium Quality (40-69)  — partial alignment, some friction
  Low Quality    (0-39)   — major conditions missing or conflicted

The score is stored on every paper trade in paper_trades.json so you can
later analyse whether higher-scoring setups produced better outcomes.

Weights (must sum to 100):
  Multi-timeframe confirmation   20 pts
  RSI conditions                 20 pts
  Trend strength                 15 pts
  Market regime alignment        15 pts
  Session quality                10 pts
  Volatility / ATR behaviour     10 pts
  News conditions                 5 pts
  Risk engine status              5 pts

Usage:
    from trade_score import score_trade_setup, score_telegram_line

    result = score_trade_setup(signal="BUY", bullish_1h=True, ...)
    print(score_telegram_line(result))   # ⭐ Setup Quality: 78/100 (High)

Run directly for a quick manual test:
    python trade_score.py
"""

from config import RSI_OVERSOLD, RSI_OVERBOUGHT, SCORE_HIGH_THRESHOLD, SCORE_MEDIUM_THRESHOLD


# ── Grade labels ───────────────────────────────────────────────────────────────

GRADE_HIGH   = "High Quality"
GRADE_MEDIUM = "Medium Quality"
GRADE_LOW    = "Low Quality"


def _classify(score: int) -> str:
    """Map a numeric score to the correct quality grade."""
    if score >= SCORE_HIGH_THRESHOLD:
        return GRADE_HIGH
    if score >= SCORE_MEDIUM_THRESHOLD:
        return GRADE_MEDIUM
    return GRADE_LOW


def _short_label(grade: str) -> str:
    """Return 'High', 'Medium', or 'Low' without the word 'Quality'."""
    return grade.replace(" Quality", "")


# ── Individual component scorers ───────────────────────────────────────────────

def _score_mtf(signal: str, bullish_1h: bool, bullish_15m: bool) -> dict:
    """
    Multi-timeframe confirmation (max 20 pts).

    The strategy already requires both timeframes to agree before signalling,
    but we still score the degree of alignment for NO TRADE cycles too.

    For a BUY signal:  +10 if 1H Bullish, +10 if 15M Bullish.
    For a SELL signal: +10 if 1H Bearish, +10 if 15M Bearish.
    For NO TRADE:      +10 if both TFs agree with each other (consistent).
    """
    if signal == "BUY":
        pts = (10 if bullish_1h else 0) + (10 if bullish_15m else 0)
        detail = (
            f"{'✓' if bullish_1h else '✗'} 1H Bullish  "
            f"{'✓' if bullish_15m else '✗'} 15M Bullish"
        )
    elif signal == "SELL":
        pts = (10 if not bullish_1h else 0) + (10 if not bullish_15m else 0)
        detail = (
            f"{'✓' if not bullish_1h else '✗'} 1H Bearish  "
            f"{'✓' if not bullish_15m else '✗'} 15M Bearish"
        )
    else:
        # NO TRADE: partial credit when both TFs at least agree with each other
        agree = bullish_1h == bullish_15m
        pts   = 10 if agree else 0
        detail = "Timeframes aligned (but no RSI trigger)" if agree else "Mixed timeframe signals"

    return {"score": pts, "max": 20, "detail": detail}


def _score_rsi(signal: str, rsi: float) -> dict:
    """
    RSI conditions (max 20 pts).

    For BUY setups: rewards how deeply oversold RSI is below the threshold.
    For SELL setups: rewards how deeply overbought RSI is above the threshold.
    For NO TRADE: neutral 5 pts (RSI is in the middle, which is acceptable).

    Depth bonus: every point deeper earns 2 extra pts, capped at 20 total.
    Example (BUY, RSI_OVERSOLD=30):
        RSI 30 → base 10 pts (just qualified, no depth bonus)
        RSI 27 → 10 + 6 = 16 pts
        RSI 25 → 10 + 10 = 20 pts (maximum)
    """
    if signal == "BUY":
        if rsi < RSI_OVERSOLD:
            depth = RSI_OVERSOLD - rsi
            pts   = min(20, 10 + int(depth * 2))
            detail = f"RSI {rsi:.1f} — {depth:.1f} below oversold threshold ({RSI_OVERSOLD})"
        else:
            pts    = 0
            detail = f"RSI {rsi:.1f} — not oversold (need < {RSI_OVERSOLD})"
    elif signal == "SELL":
        if rsi > RSI_OVERBOUGHT:
            depth = rsi - RSI_OVERBOUGHT
            pts   = min(20, 10 + int(depth * 2))
            detail = f"RSI {rsi:.1f} — {depth:.1f} above overbought threshold ({RSI_OVERBOUGHT})"
        else:
            pts    = 0
            detail = f"RSI {rsi:.1f} — not overbought (need > {RSI_OVERBOUGHT})"
    else:
        pts    = 5
        detail = f"RSI {rsi:.1f} — neutral (no active signal direction)"

    return {"score": pts, "max": 20, "detail": detail}


def _score_trend_strength(trend_strength: float, consistency: float) -> dict:
    """
    Trend strength (max 15 pts).

    Uses two measures from regime.py:
      trend_strength — % EMA spread between EMA50 and EMA200
      consistency    — % of recent candles on one side of EMA50 (50=noise, 100=perfect)

    Both need to be meaningful for a high score; strong spread alone is not enough.
    """
    if trend_strength >= 1.5 and consistency >= 80:
        pts    = 15
        detail = f"Strong trend: {trend_strength:.2f}% spread, {consistency:.0f}% consistent"
    elif trend_strength >= 1.0 and consistency >= 70:
        pts    = 12
        detail = f"Solid trend: {trend_strength:.2f}% spread, {consistency:.0f}% consistent"
    elif trend_strength >= 0.5 and consistency >= 60:
        pts    = 8
        detail = f"Moderate trend: {trend_strength:.2f}% spread, {consistency:.0f}% consistent"
    elif trend_strength >= 0.2:
        pts    = 5
        detail = f"Weak trend: {trend_strength:.2f}% spread"
    else:
        pts    = 2
        detail = f"Very weak / no trend: {trend_strength:.2f}% spread"

    return {"score": pts, "max": 15, "detail": detail}


def _score_regime(signal: str, regime: str) -> dict:
    """
    Market regime alignment (max 15 pts).

    The strategy is trend-following, so a clear trend in the same direction
    as the signal is strongly rewarded. A ranging market gets low marks.
    """
    buy_map  = {"Trending Up": 15, "Trending Down": 2, "Ranging": 5, "Unknown": 7}
    sell_map = {"Trending Down": 15, "Trending Up": 2, "Ranging": 5, "Unknown": 7}
    both_map = {"Trending Up": 10, "Trending Down": 10, "Ranging": 4, "Unknown": 7}

    buy_detail  = {
        "Trending Up":   "Regime strongly favours BUY",
        "Trending Down": "Regime opposes BUY signal",
        "Ranging":       "Ranging market — trend-follow strategies struggle here",
        "Unknown":       "Regime data unavailable",
    }
    sell_detail = {
        "Trending Down": "Regime strongly favours SELL",
        "Trending Up":   "Regime opposes SELL signal",
        "Ranging":       "Ranging market — trend-follow strategies struggle here",
        "Unknown":       "Regime data unavailable",
    }
    both_detail = {
        "Trending Up":   "Strong uptrend context",
        "Trending Down": "Strong downtrend context",
        "Ranging":       "Ranging market — low trend quality",
        "Unknown":       "Regime data unavailable",
    }

    if signal == "BUY":
        pts    = buy_map.get(regime, 7)
        detail = buy_detail.get(regime, f"Regime: {regime}")
    elif signal == "SELL":
        pts    = sell_map.get(regime, 7)
        detail = sell_detail.get(regime, f"Regime: {regime}")
    else:
        pts    = both_map.get(regime, 7)
        detail = both_detail.get(regime, f"Regime: {regime}")

    return {"score": pts, "max": 15, "detail": detail}


def _score_session(session_label: str, session_active: bool) -> dict:
    """
    Session quality (max 10 pts).

    The London / New York overlap window (13:00-17:00 UTC) has the highest
    liquidity — tighter spreads and more reliable price action.
    A single active session is still good. Off-hours scores 0.
    """
    if not session_active:
        return {"score": 0, "max": 10, "detail": "Session inactive — outside trading hours"}

    # Overlap detected by a '+' in the label or both names present
    is_overlap = "+" in session_label or (
        "London" in session_label and "New York" in session_label
    )
    if is_overlap:
        return {"score": 10, "max": 10, "detail": f"Peak liquidity window: {session_label}"}

    return {"score": 7, "max": 10, "detail": f"Active session: {session_label}"}


def _score_volatility(atr_ratio: float, volatility: str) -> dict:
    """
    Volatility / ATR behaviour (max 10 pts).

    Our ATR-based SL/TP works best when volatility is 'Normal' —
    not so quiet that the market won't move, not so wild that stops get blown.
    """
    if volatility == "Normal":
        pts    = 10
        detail = f"Normal volatility (ATR ratio {atr_ratio:.2f}) — ideal for ATR-based SL/TP"
    elif volatility == "Low":
        pts    = 5
        detail = f"Low volatility (ATR ratio {atr_ratio:.2f}) — price may lack follow-through"
    elif volatility == "High":
        pts    = 3
        detail = f"High volatility (ATR ratio {atr_ratio:.2f}) — wider stops, harder to manage"
    else:
        pts    = 6
        detail = f"Volatility classification unknown (ATR ratio {atr_ratio:.2f})"

    return {"score": pts, "max": 10, "detail": detail}


def _score_news(news_blocked: bool, minutes_to_news: int | None) -> dict:
    """
    News conditions (max 5 pts).

    High-impact USD events can cause violent price spikes.
    Full score when the calendar is clear; reduced or zero near events.
    """
    if news_blocked:
        return {"score": 0, "max": 5, "detail": "High-impact event — trading paused by news filter"}
    if minutes_to_news is not None and minutes_to_news < 15:
        return {"score": 0, "max": 5, "detail": f"News in ~{minutes_to_news} min — too close"}
    if minutes_to_news is not None and minutes_to_news < 30:
        return {"score": 2, "max": 5, "detail": f"News in ~{minutes_to_news} min — approaching window"}
    return {"score": 5, "max": 5, "detail": "News clear — no high-impact events nearby"}


def _score_risk(risk_allowed: bool | None) -> dict:
    """
    Risk engine status (max 5 pts).

    Full score when the risk engine has a clean slate (no drawdown, streak, or
    daily cap limits hit). A protected or unknown state reduces the score.
    """
    if risk_allowed is True:
        return {"score": 5, "max": 5, "detail": "Risk engine clear — no protections active"}
    if risk_allowed is False:
        return {"score": 0, "max": 5, "detail": "Risk protection active — new trades blocked"}
    return {"score": 3, "max": 5, "detail": "Risk status not yet checked"}


# ── Public API ─────────────────────────────────────────────────────────────────

def score_trade_setup(
    signal: str,
    bullish_1h: bool,
    bullish_15m: bool,
    rsi_5m: float,
    regime: str,
    volatility: str,
    trend_strength: float,
    consistency: float,
    atr_ratio: float,
    session_label: str,
    session_active: bool,
    news_blocked: bool,
    minutes_to_news: int | None,
    risk_allowed: bool | None = None,
) -> dict:
    """
    Score a trade setup from 0 to 100 across eight dimensions.

    Args:
        signal:          "BUY", "SELL", or "NO TRADE"
        bullish_1h:      True if 1H EMA50 > EMA200
        bullish_15m:     True if 15M EMA50 > EMA200
        rsi_5m:          Current 5-minute RSI value
        regime:          Market regime string ("Trending Up", "Trending Down", "Ranging", "Unknown")
        volatility:      Volatility class ("High", "Normal", "Low", "Unknown")
        trend_strength:  % EMA spread from regime.py
        consistency:     Directional consistency 0-100 from regime.py
        atr_ratio:       Current ATR / rolling average ATR from regime.py
        session_label:   Current session name (e.g. "London", "New York", "London + New York")
        session_active:  True when inside an active trading session
        news_blocked:    True when a high-impact event is within the news filter window
        minutes_to_news: Minutes to next high-impact event (None if none scheduled)
        risk_allowed:    True/False from the risk engine, None if not yet checked

    Returns:
        dict with:
            score      — int 0-100
            grade      — "High Quality" | "Medium Quality" | "Low Quality"
            label      — short version: "High" | "Medium" | "Low"
            components — dict of component_name → {score, max, detail}
    """
    mtf     = _score_mtf(signal, bullish_1h, bullish_15m)
    rsi     = _score_rsi(signal, rsi_5m)
    trend   = _score_trend_strength(trend_strength, consistency)
    reg     = _score_regime(signal, regime)
    session = _score_session(session_label, session_active)
    vol     = _score_volatility(atr_ratio, volatility)
    news    = _score_news(news_blocked, minutes_to_news)
    risk    = _score_risk(risk_allowed)

    total = (
        mtf["score"]  + rsi["score"]     + trend["score"] + reg["score"] +
        session["score"] + vol["score"]  + news["score"]  + risk["score"]
    )
    total = max(0, min(100, total))   # clamp — should always be in range, but be safe

    grade = _classify(total)

    return {
        "score": total,
        "grade": grade,
        "label": _short_label(grade),
        "components": {
            "mtf_confirmation": mtf,
            "rsi_conditions":   rsi,
            "trend_strength":   trend,
            "market_regime":    reg,
            "session_quality":  session,
            "volatility":       vol,
            "news_conditions":  news,
            "risk_conditions":  risk,
        },
    }


def score_emoji(grade: str) -> str:
    """Return a quick-glance emoji for the setup quality grade."""
    return {
        GRADE_HIGH:   "⭐",
        GRADE_MEDIUM: "🔶",
        GRADE_LOW:    "⚠️",
    }.get(grade, "❔")


def score_telegram_line(score_result: dict) -> str:
    """
    One-line summary suitable for appending to a Telegram alert.

    Example: "⭐ Setup Quality: 74/100 (High)"
    """
    emoji = score_emoji(score_result["grade"])
    score = score_result["score"]
    label = score_result["label"]
    return f"{emoji} Setup Quality: {score}/100 ({label})"


# ── CLI — manual test ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Sample high-quality BUY setup
    result = score_trade_setup(
        signal="BUY",
        bullish_1h=True, bullish_15m=True,
        rsi_5m=26.5,
        regime="Trending Up", volatility="Normal",
        trend_strength=1.2, consistency=75.0, atr_ratio=0.95,
        session_label="London + New York", session_active=True,
        news_blocked=False, minutes_to_news=None,
        risk_allowed=True,
    )

    print(f"\n{score_telegram_line(result)}")
    print(f"Score: {result['score']}/100  Grade: {result['grade']}")
    print("\nComponent breakdown:")
    for name, comp in result["components"].items():
        filled = int(comp["score"] / comp["max"] * 20) if comp["max"] else 0
        bar    = "█" * filled + "░" * (20 - filled)
        print(f"  {name:25s}  {comp['score']:2}/{comp['max']:2}  {bar}  {comp['detail']}")
