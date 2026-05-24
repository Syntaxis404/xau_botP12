"""
signal_filter.py
────────────────
Advanced signal quality filters for the XAUUSD bot.

Evaluates each potential trade signal against 6 quality criteria before
it reaches the execution gate. Every filter is independently togglable
from config.py (section 18 — Signal Entry Filters).

Filters
───────
1. M1 Multi-Timeframe Confirmation
   Last N consecutive 1-minute candles must align (≥ 67%) with the
   trade direction. Ensures micro-structure momentum matches the signal.

2. Trend Strength Filter
   EMA50/EMA200 separation on the 1H chart must exceed a minimum
   percentage. Avoids trading in flat, compressed environments where
   EMAs are tangled and trend signals are noisy.

3. Range Market Detection
   Blocks trend-following signals when ATR ratio and the regime
   classifier agree the market is ranging / sideways.

4. Volatility Filter (ATR min / max)
   Skips entries when ATR/price is below a minimum (market too quiet,
   spread dominates) or above a maximum (market too wild, SL unreliable).

5. Session Priority Scoring
   Scores the current hour: peak (London+NY overlap) / active / low /
   dead. Does NOT hard-block — reduces the composite score for dead hours.

6. Fake Breakout Protection
   Active only for BreakoutMomentum signals. Requires the last N M5
   candles to have CLOSED beyond the breakout level, confirming the move.

State
─────
  Every cycle writes python-app/trades/signal_quality.json so the
  API server and dashboard can display the live filter status.

Usage
─────
    from signal_filter import evaluate_signal
    result = evaluate_signal(
        signal="BUY",
        bullish_1h=True, bullish_15m=True,
        ema50_1h=2480.0, ema200_1h=2420.0,
        ema50_15m=2478.0, ema200_15m=2450.0,
        atr=18.5, price=2490.0,
        regime="Trending Up", volatility="Normal", atr_ratio=1.1,
        session_label="London + New York",
        strategy_name="trend_following",
        data_m1=df_1m,
        data_5m=df_5m,
    )
    if not result["allowed"]:
        for reason in result["block_reasons"]:
            print("Blocked:", reason)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from config import (
    SIGNAL_QUALITY_FILE,
    MTF_M1_ENABLE,
    MTF_M1_CANDLES,
    TREND_FILTER_ENABLE,
    TREND_MIN_EMA_SEP_PCT,
    RANGE_BLOCK_TREND_SIGNALS,
    RANGE_ATR_RATIO_THRESHOLD,
    VOLATILITY_FILTER_ENABLE,
    VOLATILITY_ATR_MIN_PCT,
    VOLATILITY_ATR_MAX_PCT,
    SESSION_PRIORITY_ENABLE,
    FAKEOUT_PROTECT_ENABLE,
    FAKEOUT_CONFIRM_CANDLES,
    SIGNAL_FILTER_MIN_SCORE,
    LONDON_OPEN,
    LONDON_CLOSE,
    NY_OPEN,
    NY_CLOSE,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ── Filter 1: M1 Multi-Timeframe Confirmation ──────────────────────────────────

def _check_m1_confirmation(
    signal: str,
    data_m1: Optional[pd.DataFrame],
    n_candles: int,
) -> dict:
    """Check if the last N M1 candles confirm the trade direction (≥ 67%)."""
    if not MTF_M1_ENABLE:
        return {
            "enabled": False, "pass": True, "aligned": None,
            "detail": "M1 confirmation disabled",
        }

    if data_m1 is None or len(data_m1) < n_candles + 1:
        return {
            "enabled": True, "pass": True, "aligned": None,
            "detail": "M1 data unavailable — confirmation skipped",
        }

    closes = data_m1["Close"].values
    recent = closes[-(n_candles + 1):]
    threshold = max(1, int(n_candles * 0.67))

    if signal == "BUY":
        aligned_count = sum(
            1 for i in range(n_candles) if recent[i + 1] >= recent[i]
        )
        direction_word = "bullish"
    elif signal == "SELL":
        aligned_count = sum(
            1 for i in range(n_candles) if recent[i + 1] <= recent[i]
        )
        direction_word = "bearish"
    else:
        return {
            "enabled": True, "pass": True, "aligned": None,
            "detail": "NO TRADE — M1 check skipped",
        }

    passed = aligned_count >= threshold
    detail = (
        f"{aligned_count}/{n_candles} M1 candles {direction_word} "
        f"(need ≥ {threshold})"
    )
    return {
        "enabled": True,
        "pass": passed,
        "aligned": passed,
        "aligned_count": aligned_count,
        "total": n_candles,
        "detail": detail,
    }


# ── Filter 2: Trend Strength ───────────────────────────────────────────────────

def _check_trend_strength(
    signal: str,
    ema50_1h: float,
    ema200_1h: float,
    ema50_15m: float,
    ema200_15m: float,
    min_sep_pct: float,
) -> dict:
    """EMA50/EMA200 spread must be meaningful; signal must match trend direction."""
    if not TREND_FILTER_ENABLE:
        return {"enabled": False, "pass": True, "detail": "Trend strength filter disabled"}

    if ema200_1h <= 0:
        return {"enabled": True, "pass": True, "detail": "EMA data unavailable — skipped"}

    sep_1h_pct  = abs(ema50_1h  - ema200_1h)  / ema200_1h  * 100
    sep_15m_pct = abs(ema50_15m - ema200_15m) / ema200_15m * 100 if ema200_15m > 0 else 0.0

    strong_enough = sep_1h_pct >= min_sep_pct

    if signal == "BUY":
        trend_aligned = ema50_1h > ema200_1h
        direction = "Bullish 1H"
    elif signal == "SELL":
        trend_aligned = ema50_1h < ema200_1h
        direction = "Bearish 1H"
    else:
        trend_aligned = True
        direction = "N/A"

    passed = strong_enough and trend_aligned
    detail = (
        f"1H sep: {sep_1h_pct:.3f}% (min {min_sep_pct}%), "
        f"15M sep: {sep_15m_pct:.3f}%, "
        f"direction: {direction} {'✓' if trend_aligned else '✗'}"
    )
    return {
        "enabled": True,
        "pass": passed,
        "ema_sep_pct_1h":  round(sep_1h_pct,  4),
        "ema_sep_pct_15m": round(sep_15m_pct, 4),
        "trend_aligned":   trend_aligned,
        "strong_enough":   strong_enough,
        "detail": detail,
    }


# ── Filter 3: Range Market Detection ──────────────────────────────────────────

def _check_range_detection(
    signal: str,
    regime: str,
    atr_ratio: float,
    threshold: float,
) -> dict:
    """Detect ranging conditions and block trend signals accordingly."""
    if not RANGE_BLOCK_TREND_SIGNALS or signal == "NO TRADE":
        return {
            "enabled": RANGE_BLOCK_TREND_SIGNALS,
            "pass": True, "is_ranging": False,
            "detail": "Range filter skipped",
        }

    is_ranging_regime = regime == "Ranging"
    is_low_atr        = atr_ratio < threshold
    is_ranging        = is_ranging_regime or is_low_atr

    passed = not is_ranging

    if is_ranging:
        reasons = []
        if is_ranging_regime:
            reasons.append(f"regime={regime}")
        if is_low_atr:
            reasons.append(f"ATR ratio={atr_ratio:.2f} < {threshold}")
        detail = "Range detected: " + ", ".join(reasons)
    else:
        detail = f"Trending market — regime={regime}, ATR ratio={atr_ratio:.2f}"

    return {
        "enabled": True,
        "pass": passed,
        "is_ranging": is_ranging,
        "regime": regime,
        "atr_ratio": round(atr_ratio, 3),
        "detail": detail,
    }


# ── Filter 4: Volatility Filter ───────────────────────────────────────────────

def _check_volatility(
    atr: float,
    price: float,
    volatility: str,
    min_pct: float,
    max_pct: float,
) -> dict:
    """Block entries when ATR/price is outside the acceptable range."""
    if not VOLATILITY_FILTER_ENABLE:
        return {
            "enabled": False, "pass": True, "state": "ok",
            "detail": "Volatility filter disabled",
        }

    if price <= 0:
        return {
            "enabled": True, "pass": True, "state": "ok",
            "detail": "Price unavailable — volatility check skipped",
        }

    atr_pct = atr / price

    if atr_pct < min_pct:
        state  = "too_low"
        passed = False
        detail = (
            f"ATR {atr_pct * 100:.4f}% < min {min_pct * 100:.4f}% "
            f"— market too quiet"
        )
    elif atr_pct > max_pct:
        state  = "too_high"
        passed = False
        detail = (
            f"ATR {atr_pct * 100:.4f}% > max {max_pct * 100:.4f}% "
            f"— market too wild"
        )
    else:
        state  = "ok"
        passed = True
        detail = (
            f"ATR {atr_pct * 100:.4f}% within "
            f"[{min_pct * 100:.4f}%, {max_pct * 100:.4f}%] — {volatility}"
        )

    return {
        "enabled": True,
        "pass": passed,
        "state": state,
        "atr_pct": round(atr_pct * 100, 5),
        "atr_value": round(atr, 4),
        "detail": detail,
    }


# ── Filter 5: Session Priority ─────────────────────────────────────────────────

def _check_session_priority() -> dict:
    """Score the current trading hour: peak > active > low > dead."""
    now_h    = datetime.now(timezone.utc).hour
    in_london = LONDON_OPEN <= now_h < LONDON_CLOSE
    in_ny     = NY_OPEN     <= now_h < NY_CLOSE

    if in_london and in_ny:
        priority = "peak"
        score    = 100
        detail   = f"London + New York overlap ({LONDON_OPEN}:00-{LONDON_CLOSE}:00 UTC)"
    elif in_london:
        priority = "active"
        score    = 75
        detail   = f"London session ({LONDON_OPEN}:00-{LONDON_CLOSE}:00 UTC)"
    elif in_ny:
        priority = "active"
        score    = 70
        detail   = f"New York session ({NY_OPEN}:00-{NY_CLOSE}:00 UTC)"
    elif NY_CLOSE <= now_h or now_h < LONDON_OPEN:
        near_boundary = (
            (NY_CLOSE <= now_h <= NY_CLOSE + 2)
            or (max(0, LONDON_OPEN - 2) <= now_h < LONDON_OPEN)
        )
        if near_boundary:
            priority = "low"
            score    = 35
            detail   = "Near session boundary — reduced liquidity"
        else:
            priority = "dead"
            score    = 5
            detail   = "Off-hours (00:00-07:00 UTC) — minimal liquidity"
    else:
        priority = "low"
        score    = 25
        detail   = "Outside active sessions"

    return {
        "enabled":  SESSION_PRIORITY_ENABLE,
        "priority": priority,
        "score":    score,
        "detail":   detail,
    }


# ── Filter 6: Fake Breakout Protection ────────────────────────────────────────

def _check_fake_breakout(
    signal: str,
    strategy_name: Optional[str],
    data_5m: Optional[pd.DataFrame],
    confirm_candles: int,
) -> dict:
    """
    For BreakoutMomentum signals: verify recent M5 candles hold beyond
    the breakout level. If price has already snapped back, it's a fakeout.
    """
    if not FAKEOUT_PROTECT_ENABLE or strategy_name != "breakout_momentum":
        return {
            "enabled": FAKEOUT_PROTECT_ENABLE,
            "pass": True, "detected": False,
            "detail": "Fakeout check not applicable for this strategy",
        }

    if signal == "NO TRADE":
        return {
            "enabled": True, "pass": True, "detected": False,
            "detail": "NO TRADE — fakeout check skipped",
        }

    lookback = 5
    min_bars = confirm_candles + lookback + 1

    if data_5m is None or len(data_5m) < min_bars:
        return {
            "enabled": True, "pass": True, "detected": False,
            "detail": "Insufficient M5 data — fakeout check skipped",
        }

    highs  = data_5m["High"].values
    lows   = data_5m["Low"].values
    closes = data_5m["Close"].values

    if signal == "BUY":
        ref_start  = -(confirm_candles + lookback)
        ref_end    = -confirm_candles if confirm_candles else None
        level      = float(max(highs[ref_start:ref_end]))
        recent     = closes[-confirm_candles:]
        confirmed  = bool(all(c > level for c in recent))
        verb       = "above"
    else:  # SELL
        ref_start  = -(confirm_candles + lookback)
        ref_end    = -confirm_candles if confirm_candles else None
        level      = float(min(lows[ref_start:ref_end]))
        recent     = closes[-confirm_candles:]
        confirmed  = bool(all(c < level for c in recent))
        verb       = "below"

    if confirmed:
        detail = (
            f"Breakout confirmed: {confirm_candles} M5 candles "
            f"closed {verb} {level:.2f}"
        )
    else:
        failed = sum(
            1 for c in recent
            if (c <= level if signal == "BUY" else c >= level)
        )
        detail = (
            f"Fakeout suspected: {failed}/{confirm_candles} candles "
            f"failed to hold {verb} {level:.2f}"
        )

    return {
        "enabled": True,
        "pass": confirmed,
        "detected": not confirmed,
        "level": round(level, 2),
        "detail": detail,
    }


# ── Composite Evaluation ──────────────────────────────────────────────────────

def evaluate_signal(
    signal: str,
    bullish_1h: bool,
    bullish_15m: bool,
    ema50_1h: float,
    ema200_1h: float,
    ema50_15m: float,
    ema200_15m: float,
    atr: float,
    price: float,
    regime: str,
    volatility: str,
    atr_ratio: float,
    session_label: str,
    strategy_name: Optional[str] = None,
    data_m1: Optional[pd.DataFrame] = None,
    data_5m: Optional[pd.DataFrame] = None,
) -> dict:
    """
    Run all 6 signal quality filters and return a combined result dict.
    State is persisted to trades/signal_quality.json every call.

    Returns
    ───────
    {
        signal          str       echoed back
        allowed         bool      True = trade may proceed
        block_reasons   list[str] human-readable block reasons
        composite_score int       0-100
        strategy        str|None
        filters         dict      per-filter detail dicts
        updated_at      str
    }
    """
    # ── Run all filters ──────────────────────────────────────────────────────
    f_m1     = _check_m1_confirmation(signal, data_m1, MTF_M1_CANDLES)
    f_trend  = _check_trend_strength(
        signal, ema50_1h, ema200_1h, ema50_15m, ema200_15m,
        TREND_MIN_EMA_SEP_PCT,
    )
    f_range  = _check_range_detection(signal, regime, atr_ratio, RANGE_ATR_RATIO_THRESHOLD)
    f_vol    = _check_volatility(atr, price, volatility, VOLATILITY_ATR_MIN_PCT, VOLATILITY_ATR_MAX_PCT)
    f_sess   = _check_session_priority()
    f_fakeout = _check_fake_breakout(signal, strategy_name, data_5m, FAKEOUT_CONFIRM_CANDLES)

    # ── Collect hard-block reasons ────────────────────────────────────────────
    block_reasons: list[str] = []
    if not f_m1["pass"]:
        block_reasons.append(f"M1 desalineado: {f_m1['detail']}")
    if not f_trend["pass"]:
        block_reasons.append(f"Tendencia débil: {f_trend['detail']}")
    if not f_range["pass"]:
        block_reasons.append(f"Mercado en rango: {f_range['detail']}")
    if not f_vol["pass"]:
        block_reasons.append(f"Volatilidad: {f_vol['detail']}")
    if not f_fakeout["pass"]:
        block_reasons.append(f"Fakeout detectado: {f_fakeout['detail']}")

    # ── Composite score (0-100) ───────────────────────────────────────────────
    # Binary filters contribute 80 pts, session priority contributes 20 pts.
    hard_filters = [f_m1, f_trend, f_range, f_vol, f_fakeout]
    pass_count   = sum(1 for f in hard_filters if f["pass"])
    binary_score   = round(pass_count / len(hard_filters) * 80)
    session_score  = round(f_sess["score"] * 0.20)
    composite_score = binary_score + session_score

    allowed = (len(block_reasons) == 0) and (composite_score >= SIGNAL_FILTER_MIN_SCORE)

    # Low composite score blocks even when individual filters pass
    if not allowed and len(block_reasons) == 0:
        block_reasons.append(
            f"Puntuación compuesta demasiado baja: {composite_score}/100 "
            f"(mínimo {SIGNAL_FILTER_MIN_SCORE})"
        )

    result = {
        "signal":          signal,
        "allowed":         allowed,
        "block_reasons":   block_reasons,
        "composite_score": composite_score,
        "strategy":        strategy_name,
        "filters": {
            "m1_confirmation": f_m1,
            "trend_strength":  f_trend,
            "range_detection": f_range,
            "volatility":      f_vol,
            "session_priority": f_sess,
            "fake_breakout":   f_fakeout,
        },
        "updated_at": _now_iso(),
    }

    # ── Persist state ─────────────────────────────────────────────────────────
    try:
        with open(SIGNAL_QUALITY_FILE, "w") as fh:
            json.dump(result, fh, indent=2)
    except Exception:
        pass

    return result
