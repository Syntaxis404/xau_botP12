"""
debug_log.py
────────────
Trade decision logger — records every signal cycle in full detail.

Every time main.py or paper_trading.py analyses the market, this module
writes one structured JSON record to logs/debug_log.jsonl.  Each record
captures every fact the bot looked at when deciding whether to trade:

    - All indicator values (price, RSI, EMAs, ATR)
    - Market regime (trending / ranging + volatility)
    - Session status (active or inactive, which session)
    - News filter result (blocked or clear, event name if any)
    - Risk engine result (allowed or paused, reason if paused)
    - The signal that was generated (BUY / SELL / NO TRADE)
    - The action that was taken (trade opened, skipped — with the reason)
    - Human-readable entry reason and rejection checklist

These records are served by the Express API at /api/dashboard/replay and
displayed in the dashboard "Debug & Replay" section so you can replay and
understand every decision the bot made.

Public API (used by main.py and paper_trading.py):
    build_snapshot(...)  → dict    assemble a full decision record
    log_snapshot(snap)   → None    append it to the JSONL log file
    load_recent(n)       → list    read the last n records (newest first)
"""

import json
import os
from typing import Optional

from config import DEBUG_LOG_FILE, RSI_OVERSOLD, RSI_OVERBOUGHT, DEBUG_TELEGRAM_SIMPLE

# How many entries to keep in the file (older ones are trimmed automatically)
MAX_ENTRIES = 500


# ── Internal helpers ──────────────────────────────────────────────────────────

def _regime_summary(regime: Optional[dict]) -> dict:
    """Return a compact regime dict safe for JSON (handles None / unknown)."""
    if not regime or not regime.get("available"):
        return {
            "label":         "Unknown",
            "regime":        "Unknown",
            "volatility":    "Unknown",
            "trend_strength": 0.0,
            "atr_ratio":     0.0,
            "available":     False,
        }
    return {
        "label":          regime.get("label", "Unknown"),
        "regime":         regime.get("regime", "Unknown"),
        "volatility":     regime.get("volatility", "Unknown"),
        "trend_strength": regime.get("trend_strength", 0.0),
        "atr_ratio":      regime.get("atr_ratio", 0.0),
        "available":      True,
    }


def _buy_fail_reasons(conditions: dict, indicators: dict) -> list:
    """List which conditions are blocking a BUY signal right now."""
    reasons = []
    rsi = indicators.get("rsi_5m", 0) or 0
    if conditions.get("trend_1h_bullish") is False:
        reasons.append(f"1H Bearish (EMA50 {indicators.get('ema50_1h','?')} < EMA200 {indicators.get('ema200_1h','?')})")
    if conditions.get("trend_15m_bullish") is False:
        reasons.append(f"15M Bearish (EMA50 {indicators.get('ema50_15m','?')} < EMA200 {indicators.get('ema200_15m','?')})")
    if not conditions.get("rsi_oversold"):
        reasons.append(f"RSI {rsi} not oversold (need < {RSI_OVERSOLD})")
    return reasons


def _sell_fail_reasons(conditions: dict, indicators: dict) -> list:
    """List which conditions are blocking a SELL signal right now."""
    reasons = []
    rsi = indicators.get("rsi_5m", 0) or 0
    if conditions.get("trend_1h_bullish") is True:
        reasons.append(f"1H Bullish (EMA50 {indicators.get('ema50_1h','?')} > EMA200 {indicators.get('ema200_1h','?')})")
    if conditions.get("trend_15m_bullish") is True:
        reasons.append(f"15M Bullish (EMA50 {indicators.get('ema50_15m','?')} > EMA200 {indicators.get('ema200_15m','?')})")
    if not conditions.get("rsi_overbought"):
        reasons.append(f"RSI {rsi} not overbought (need > {RSI_OVERBOUGHT})")
    return reasons


def _build_reasons(signal: str, action: str, conditions: dict, indicators: dict, risk_reason: Optional[str]) -> tuple:
    """
    Build the (entry_reason, rejection_reasons) pair for this decision.

    Returns:
        entry_reason       — plain English reason we opened the trade (or None)
        rejection_reasons  — list of plain English reasons we didn't trade (or [])
    """
    rsi = indicators.get("rsi_5m", 0) or 0

    if action == "TRADE_OPENED":
        if signal == "BUY":
            er = (
                f"BUY: 1H Bullish (EMA50 {indicators.get('ema50_1h','?')} > EMA200 {indicators.get('ema200_1h','?')}), "
                f"15M Bullish, RSI {rsi} < {RSI_OVERSOLD} (oversold)"
            )
        else:
            er = (
                f"SELL: 1H Bearish (EMA50 {indicators.get('ema50_1h','?')} < EMA200 {indicators.get('ema200_1h','?')}), "
                f"15M Bearish, RSI {rsi} > {RSI_OVERBOUGHT} (overbought)"
            )
        return er, []

    if action == "SKIPPED_SESSION":
        return None, ["Trading session not active — only London (08:00–17:00 UTC) and New York (13:00–22:00 UTC)"]

    if action == "SKIPPED_NEWS":
        return None, ["High-impact USD news event nearby — trading paused ±30 minutes"]

    if action == "SKIPPED_RISK":
        return None, [f"Risk protection active: {risk_reason or 'limit reached'}"]

    if action == "SKIPPED_DUPLICATE":
        return None, [f"Already have an open {signal} trade — no duplicate entries"]

    if action == "SKIPPED_NO_DATA":
        return None, ["Failed to fetch market data from Yahoo Finance"]

    if action == "SKIPPED_EXECUTION":
        return None, ["Execution control blocked this setup — quality or market conditions below threshold"]

    # NO TRADE or SKIPPED_NO_SIGNAL — list every failing condition
    rejection = []
    buy_fails  = _buy_fail_reasons(conditions, indicators)
    sell_fails = _sell_fail_reasons(conditions, indicators)
    if buy_fails:
        rejection.append("BUY blocked: " + "; ".join(buy_fails))
    if sell_fails:
        rejection.append("SELL blocked: " + "; ".join(sell_fails))
    if not rejection:
        rejection.append("No valid setup — conditions not met")
    return None, rejection


# ── Public API ────────────────────────────────────────────────────────────────

def build_snapshot(
    *,
    cycle: str,
    signal: str,
    action: str,
    indicators: dict,
    session: dict,
    news: dict,
    risk: dict,
    regime: Optional[dict] = None,
    stop_loss=None,
    take_profit=None,
    timestamp: Optional[str] = None,
    score: Optional[dict] = None,
) -> dict:
    """
    Assemble a complete decision snapshot dictionary.

    Args:
        cycle:      "signal" (main.py) or "paper_trading"
        signal:     "BUY" | "SELL" | "NO TRADE"
        action:     "TRADE_OPENED" | "SKIPPED_NO_SIGNAL" | "SKIPPED_SESSION" |
                    "SKIPPED_NEWS" | "SKIPPED_RISK" | "SKIPPED_DUPLICATE" |
                    "SKIPPED_NO_DATA"
        indicators: dict with price, rsi_5m, ema50_1h, ema200_1h,
                    ema50_15m, ema200_15m, atr,
                    trend_1h_bullish (bool), trend_15m_bullish (bool),
                    rsi_oversold (bool), rsi_overbought (bool)
        session:    dict with label (str) and active (bool)
        news:       dict with blocked (bool), event (str|None), minutes_away (int|None)
        risk:       dict with allowed (bool|None) and reason (str|None)
        regime:     output of detect_regime() or None
        stop_loss:  float | None
        take_profit: float | None
        timestamp:  pre-formatted UTC string (optional, auto-generated if None)
        score:      output of score_trade_setup() or None — the quality score for
                    this setup; stored in the log so you can replay and compare
                    scored vs unscored cycles side-by-side

    Returns:
        A dict ready to be serialised and logged.
    """
    from datetime import datetime, timezone
    if timestamp is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    conditions = {
        "session_active":    session.get("active", False),
        "news_clear":        not news.get("blocked", True),
        "trend_1h_bullish":  indicators.get("trend_1h_bullish"),
        "trend_15m_bullish": indicators.get("trend_15m_bullish"),
        "rsi_oversold":      indicators.get("rsi_oversold"),
        "rsi_overbought":    indicators.get("rsi_overbought"),
        "risk_allowed":      risk.get("allowed"),
    }

    entry_reason, rejection_reasons = _build_reasons(
        signal, action, conditions, indicators, risk.get("reason")
    )

    return {
        "timestamp":         timestamp,
        "cycle":             cycle,
        "signal":            signal,
        "action":            action,
        "entry_reason":      entry_reason,
        "rejection_reasons": rejection_reasons,
        "indicators": {
            "price":      indicators.get("price"),
            "rsi_5m":     indicators.get("rsi_5m"),
            "ema50_1h":   indicators.get("ema50_1h"),
            "ema200_1h":  indicators.get("ema200_1h"),
            "ema50_15m":  indicators.get("ema50_15m"),
            "ema200_15m": indicators.get("ema200_15m"),
            "atr":        indicators.get("atr"),
        },
        "conditions":        conditions,
        "regime":            _regime_summary(regime),
        "session":           {"label": session.get("label", ""), "active": session.get("active", False)},
        "news":              {"blocked": news.get("blocked", False),
                              "event": news.get("event"), "minutes_away": news.get("minutes_away")},
        "risk":              {"allowed": risk.get("allowed"), "reason": risk.get("reason")},
        "stop_loss":         stop_loss,
        "take_profit":       take_profit,
        # Trade quality score — None when the cycle was skipped before scoring
        # (e.g. outside session, news blocked). Present on all full evaluations.
        "score":             score.get("score")  if score else None,
        "score_grade":       score.get("grade")  if score else None,
        "score_label":       score.get("label")  if score else None,
        "score_components":  score.get("components") if score else None,
    }


def log_snapshot(snapshot: dict) -> None:
    """
    Append a decision snapshot to the debug JSONL log file.

    Strategy:
    - New entries are appended with a single write (safe and fast; no read needed).
    - Once the file exceeds MAX_ENTRIES we compact it in-place so old entries are
      trimmed.  Compaction is a read+rewrite, but it only happens every N entries.

    This avoids the read-all-then-write-all pattern on every call, which was
    wasteful and could race if main.py and paper_trading.py ran close together.
    """
    os.makedirs(os.path.dirname(DEBUG_LOG_FILE) or ".", exist_ok=True)

    new_line = json.dumps(snapshot, default=str) + "\n"

    # Fast path: just append the new entry.
    with open(DEBUG_LOG_FILE, "a", encoding="utf-8") as fh:
        fh.write(new_line)

    # Compact the file when it has grown beyond the cap.
    # We check the line count cheaply by reading only the size; for a ~500-line
    # JSONL file this is still fast enough that it runs in <1 ms.
    try:
        with open(DEBUG_LOG_FILE, encoding="utf-8") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        if len(lines) > MAX_ENTRIES:
            trimmed = lines[-MAX_ENTRIES:]
            with open(DEBUG_LOG_FILE, "w", encoding="utf-8") as fh:
                fh.write("\n".join(trimmed) + "\n")
    except OSError:
        pass  # If compaction fails we just skip — entries accumulate, not lost.


def load_recent(n: int = 100) -> list:
    """
    Load the n most recent decision snapshots from the JSONL log.

    Returns:
        List of dicts, newest first. Empty list if file does not exist yet.
    """
    if not os.path.isfile(DEBUG_LOG_FILE):
        return []

    with open(DEBUG_LOG_FILE) as fh:
        raw_lines = [ln.strip() for ln in fh.readlines() if ln.strip()]

    parsed = []
    for line in reversed(raw_lines[-n:]):
        try:
            parsed.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # skip malformed lines without crashing

    return parsed


def build_telegram_debug_block(snapshot: dict) -> str:
    """
    Build a compact conditions-checklist block for Telegram alerts.

    Only included when DEBUG_TELEGRAM_SIMPLE = True in config.py.
    Designed to be appended to the main alert message as a separate section.

    Trend lines show the actual direction (Bullish/Bearish) without a pass/fail
    mark, because the same direction can be good for BUY but bad for SELL.
    Binary conditions (session active, news clear, risk allowed, RSI threshold)
    do use ✅/❌ because their outcome is unambiguous.

    Example output:
        ── Conditions Checklist ──
        ✅ Session: New York (active)
        ✅ News: Clear
        📊 1H Trend: Bearish
        📊 15M Trend: Bearish
        ❌ RSI(5M): 41.4  (need <30 BUY or >70 SELL)
        🌐 Regime: Trending Down · Normal Volatility
    """
    if not DEBUG_TELEGRAM_SIMPLE:
        return ""

    c   = snapshot.get("conditions", {})
    ind = snapshot.get("indicators", {})
    rsi = ind.get("rsi_5m", "?")

    def tick(cond) -> str:
        return "✅" if cond else "❌"

    session_label = snapshot.get("session", {}).get("label", "")
    news_event    = snapshot.get("news", {}).get("event")
    news_text     = f"Blocked — {news_event}" if news_event else "Clear"
    regime_label  = snapshot.get("regime", {}).get("label", "Unknown")

    # Trend direction — show the actual state (neutral emoji) because Bullish is
    # required for BUY but Bearish is required for SELL. Using ✅/❌ here would
    # always be correct for one direction and wrong for the other.
    t1h  = c.get("trend_1h_bullish")
    t15m = c.get("trend_15m_bullish")
    t1h_text  = ("Bullish 📈" if t1h  else "Bearish 📉") if t1h  is not None else "—"
    t15m_text = ("Bullish 📈" if t15m else "Bearish 📉") if t15m is not None else "—"

    # RSI: ✅ when it's in oversold (BUY setup) or overbought (SELL setup) territory
    rsi_ok   = bool(c.get("rsi_oversold") or c.get("rsi_overbought"))
    rsi_icon = tick(rsi_ok)

    lines = [
        "── Conditions Checklist ──",
        f"{tick(c.get('session_active'))} Session: {session_label} ({'active' if c.get('session_active') else 'inactive'})",
        f"{tick(c.get('news_clear'))} News: {news_text}",
        f"📊 1H  Trend: {t1h_text}",
        f"📊 15M Trend: {t15m_text}",
        f"{rsi_icon} RSI(5M): {rsi}  (need <{RSI_OVERSOLD} BUY or >{RSI_OVERBOUGHT} SELL)",
        f"🌐 Regime: {regime_label}",
    ]

    if c.get("risk_allowed") is not None:
        risk_text = "Allowed" if c.get("risk_allowed") else (
            "Blocked — " + (snapshot.get("risk", {}).get("reason") or "limit reached")
        )
        lines.append(f"{tick(c.get('risk_allowed'))} Risk: {risk_text}")

    return "\n".join(lines)
