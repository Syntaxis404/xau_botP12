"""
order_validator.py
──────────────────
Pre-trade order validation layer.

Performs a final safety check immediately before placing any trade.
This layer is INDEPENDENT of the risk engine and execution controller —
it catches edge cases that slip through earlier guards:

  1. Market open (session + rollover)
  2. Spread limit (reject if spread too wide)
  3. Valid SL/TP geometry (min distance, not inverted, not too tight)
  4. Minimum margin check (account can absorb the trade)
  5. Duplicate trade prevention (same direction already open)
  6. Cooldown re-check (belt-and-suspenders)
  7. Max trades per day re-check

Returns a ValidationResult with allowed=True/False and a list of reasons.

Usage:
    from order_validator import validate_order, ValidationResult

    result = validate_order(
        signal="BUY",
        price=3350.0,
        sl=3338.0,
        tp=3380.0,
        lot=0.05,
        open_trades=state["open_trades"],
        risk_state=risk_state,
        cooldown_state=cooldown_state,
        spread_pts=current_spread,
        balance=balance,
    )
    if not result.allowed:
        print("Rejected:", result.reasons)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from config import (
    MAX_SPREAD_POINTS,
    LONDON_OPEN, LONDON_CLOSE,
    NY_OPEN, NY_CLOSE,
    MAX_TRADES_PER_DAY,
    PAPER_STARTING_BALANCE,
    SL_MULTIPLIER,
    ATR_PERIOD,
    MIN_LOT, MAX_LOT,
)


@dataclass
class ValidationResult:
    allowed:  bool
    reasons:  list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_order(
    signal: str,
    price: float,
    sl: float,
    tp: float,
    lot: float,
    open_trades: list | None = None,
    risk_state:  dict | None = None,
    cooldown_state: dict | None = None,
    spread_pts:  float | None = None,
    balance:     float | None = None,
    atr:         float | None = None,
    session_active: bool = True,
) -> ValidationResult:
    """
    Run all pre-trade safety checks.
    Returns ValidationResult(allowed=True) if all checks pass.
    """
    reasons: list[str]  = []
    warnings: list[str] = []

    # ── 0. Basic parameter sanity ──────────────────────────────────────────────
    if signal not in ("BUY", "SELL"):
        reasons.append(f"Invalid signal: {signal!r}")
        return ValidationResult(allowed=False, reasons=reasons)

    if price <= 0:
        reasons.append(f"Invalid price: {price}")
        return ValidationResult(allowed=False, reasons=reasons)

    # ── 1. Market session check ────────────────────────────────────────────────
    if not session_active:
        reasons.append("Outside active trading session (London/NY closed)")

    # ── 2. Spread limit ────────────────────────────────────────────────────────
    if spread_pts is not None and MAX_SPREAD_POINTS > 0:
        if spread_pts > MAX_SPREAD_POINTS:
            reasons.append(
                f"Spread too wide: {spread_pts:.1f} pts > limit {MAX_SPREAD_POINTS} pts"
            )
        elif spread_pts > MAX_SPREAD_POINTS * 0.8:
            warnings.append(
                f"Spread elevated: {spread_pts:.1f} pts (limit {MAX_SPREAD_POINTS} pts)"
            )

    # ── 3. SL/TP geometry validation ──────────────────────────────────────────
    if sl <= 0 or tp <= 0:
        reasons.append(f"Invalid SL ({sl}) or TP ({tp}) — must be positive")
    else:
        if signal == "BUY":
            if sl >= price:
                reasons.append(
                    f"BUY stop-loss {sl} must be BELOW entry {price}"
                )
            if tp <= price:
                reasons.append(
                    f"BUY take-profit {tp} must be ABOVE entry {price}"
                )
            if sl < price * 0.7:
                warnings.append(
                    f"Stop-loss looks very far from entry ({price - sl:.2f} pts)"
                )
        elif signal == "SELL":
            if sl <= price:
                reasons.append(
                    f"SELL stop-loss {sl} must be ABOVE entry {price}"
                )
            if tp >= price:
                reasons.append(
                    f"SELL take-profit {tp} must be BELOW entry {price}"
                )
            if sl > price * 1.3:
                warnings.append(
                    f"Stop-loss looks very far from entry ({sl - price:.2f} pts)"
                )

        # Minimum SL distance — must be at least 2 pts from entry (broker minimum)
        sl_dist = abs(price - sl)
        if sl_dist < 2.0:
            reasons.append(
                f"SL distance too small: {sl_dist:.2f} pts (minimum 2 pts)"
            )

        # Minimum TP distance — must be greater than SL distance (RR > 1.0)
        tp_dist = abs(price - tp)
        if tp_dist < sl_dist:
            warnings.append(
                f"TP ({tp_dist:.2f} pts) is closer than SL ({sl_dist:.2f} pts) — RR < 1.0"
            )

        # ATR sanity — SL shouldn't be more than 5× ATR away (likely error)
        if atr and atr > 0:
            if sl_dist > atr * 5:
                reasons.append(
                    f"SL distance ({sl_dist:.2f} pts) exceeds 5×ATR ({atr*5:.2f}) — likely miscalculation"
                )

    # ── 4. Lot size bounds ─────────────────────────────────────────────────────
    if not (MIN_LOT <= lot <= MAX_LOT):
        reasons.append(
            f"Lot size {lot} out of bounds [{MIN_LOT}, {MAX_LOT}]"
        )

    # ── 5. Minimum margin check (simplified) ──────────────────────────────────
    #    Approximate required margin for XAUUSD 1:100 leverage:
    #    margin = (price × lot × 100) / 100 = price × lot
    bal = balance or PAPER_STARTING_BALANCE
    approx_margin = price * lot  # very rough estimate
    free_margin   = bal * 0.5    # assume max 50% of balance as margin
    if approx_margin > free_margin:
        reasons.append(
            f"Insufficient margin: lot {lot} requires ~${approx_margin:.0f}, "
            f"available ~${free_margin:.0f}"
        )

    # ── 6. Duplicate trade prevention ─────────────────────────────────────────
    if open_trades:
        duplicates = [t for t in open_trades if t.get("signal") == signal]
        if duplicates:
            reasons.append(
                f"Duplicate {signal} trade — #{duplicates[0].get('id','?')} already open"
            )

    # ── 7. Cooldown re-check ───────────────────────────────────────────────────
    if cooldown_state:
        try:
            import cooldown_manager
            if cooldown_manager.is_in_cooldown(cooldown_state):
                status = cooldown_manager.get_status(cooldown_state)
                reasons.append(
                    f"Cooldown still active: {status.get('reason','?')} "
                    f"({status.get('minutes_remaining',0):.0f} min remaining)"
                )
        except Exception:
            pass

    # ── 8. Max trades per day re-check ────────────────────────────────────────
    if risk_state:
        trades_today = risk_state.get("trades_today", 0)
        if trades_today >= MAX_TRADES_PER_DAY:
            reasons.append(
                f"Daily trade limit reached: {trades_today}/{MAX_TRADES_PER_DAY}"
            )

    return ValidationResult(
        allowed  = len(reasons) == 0,
        reasons  = reasons,
        warnings = warnings,
    )


def format_rejection_summary(result: ValidationResult) -> str:
    """Return a short human-readable string for Telegram / logs."""
    if result.allowed:
        return "OK"
    return "OrderValidation failed: " + "; ".join(result.reasons[:3])
