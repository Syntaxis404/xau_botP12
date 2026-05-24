"""
adaptive_engine.py
──────────────────
Sistema Adaptativo Inteligente para el bot XAUUSD.

Coordina todos los sistemas adaptativos en un único punto de control:

  1. Clasificación de Regime mejorada — detecta estado "Peligroso"
  2. Risk Mode — NORMAL / CAUTIOUS / REDUCED / MINIMAL / SAFE
  3. Multiplicador de Lotaje Dinámico — 0.25x a 1.0x según condiciones
  4. Multiplicadores SL/TP Adaptativos — ajustados por volatilidad y regime
  5. Persistencia de estado para visibilidad en el dashboard

Estado: trades/adaptive_state.json
Actualizado cada ciclo desde paper_trading.py

Uso típico en paper_trading.py:
    from adaptive_engine import AdaptiveEngine
    engine = AdaptiveEngine()
    state = engine.evaluate(
        regime_info=regime_info,
        consecutive_losses=risk_state["consecutive_losses"],
        daily_pnl=risk_state["daily_pnl"],
        balance=balance,
        spread_points=None,          # None = leer del bridge
        trade_score=score_result["score"],
        atr=atr,
        price=price,
    )
    # state["lot_multiplier"]  → float  0.25-1.0
    # state["sl_multiplier"]   → float  adaptativo
    # state["tp_multiplier"]   → float  adaptativo
    # state["risk_mode"]       → str    "NORMAL"|"CAUTIOUS"|"REDUCED"|"MINIMAL"|"SAFE"
    # state["dangerous"]       → bool   True cuando el mercado es peligroso
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Optional

from config import (
    TRADES_DIR,
    SL_MULTIPLIER,
    TP_MULTIPLIER,
    ADAPTIVE_STATE_FILE,
    ADAPTIVE_DANGEROUS_ATR_RATIO,
    ADAPTIVE_DANGEROUS_CONSISTENCY,
    ADAPTIVE_LOT_NORMAL,
    ADAPTIVE_LOT_CAUTIOUS,
    ADAPTIVE_LOT_REDUCED,
    ADAPTIVE_LOT_MINIMAL,
    ADAPTIVE_SL_LOW_VOL,
    ADAPTIVE_TP_LOW_VOL,
    ADAPTIVE_SL_HIGH_VOL,
    ADAPTIVE_TP_HIGH_VOL,
    ADAPTIVE_SL_DANGEROUS,
    ADAPTIVE_TP_DANGEROUS,
    ADAPTIVE_CAUTIOUS_LOSSES,
    ADAPTIVE_REDUCED_LOSSES,
    ADAPTIVE_MINIMAL_LOSSES,
    ADAPTIVE_TELEGRAM_ALERTS,
)


# ── Risk Mode constants ────────────────────────────────────────────────────────

RISK_NORMAL   = "NORMAL"
RISK_CAUTIOUS = "CAUTIOUS"
RISK_REDUCED  = "REDUCED"
RISK_MINIMAL  = "MINIMAL"
RISK_SAFE     = "SAFE"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_state() -> dict:
    try:
        if os.path.isfile(ADAPTIVE_STATE_FILE):
            with open(ADAPTIVE_STATE_FILE) as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_state(state: dict) -> None:
    try:
        os.makedirs(os.path.dirname(ADAPTIVE_STATE_FILE) or ".", exist_ok=True)
        with open(ADAPTIVE_STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


# ── Dangerous Regime Detection ─────────────────────────────────────────────────

def is_dangerous_regime(
    regime: str,
    volatility: str,
    atr_ratio: float,
    consistency: float,
) -> tuple[bool, str]:
    """
    Detecta si el mercado está en estado peligroso/inestable.

    Condiciones que activan el estado peligroso:
      1. ATR ratio extremadamente alto (crisis, noticias, gaps)
      2. Alta volatilidad con baja consistencia direccional
      3. Combinación de ranging + alta volatilidad (chop peligroso)

    Returns:
        (is_dangerous: bool, reason: str)
    """
    reasons = []

    if atr_ratio >= ADAPTIVE_DANGEROUS_ATR_RATIO:
        reasons.append(
            f"ATR ratio {atr_ratio:.2f}× extremo (umbral: {ADAPTIVE_DANGEROUS_ATR_RATIO}×)"
        )

    if volatility == "High" and consistency < ADAPTIVE_DANGEROUS_CONSISTENCY:
        reasons.append(
            f"Alta volatilidad + baja consistencia ({consistency:.0f}% < {ADAPTIVE_DANGEROUS_CONSISTENCY}%)"
        )

    if regime == "Ranging" and volatility == "High":
        reasons.append("Chop peligroso: mercado en rango con alta volatilidad")

    if reasons:
        return True, " | ".join(reasons)
    return False, ""


# ── Risk Mode Determination ────────────────────────────────────────────────────

def _determine_risk_mode(
    dangerous: bool,
    volatility: str,
    regime: str,
    consecutive_losses: int,
    safe_mode: bool,
    daily_loss_pct: float,
) -> tuple[str, str]:
    """
    Determina el Risk Mode actual basado en condiciones del mercado y rendimiento.

    Jerarquía (primero que coincide gana):
      SAFE     → safe mode activo (pérdida diaria excedida)
      MINIMAL  → mercado peligroso O 3+ pérdidas consecutivas O pérdida >3%
      REDUCED  → alta volatilidad O 2 pérdidas consecutivas O pérdida >1.5%
      CAUTIOUS → 1 pérdida consecutiva O volatilidad alta O regime ranging
      NORMAL   → condiciones óptimas

    Returns:
        (risk_mode: str, reason: str)
    """
    if safe_mode:
        return RISK_SAFE, "Safe mode activo — pérdida diaria excedida"

    if dangerous:
        return RISK_MINIMAL, "Mercado peligroso — régimen inestable"

    if consecutive_losses >= ADAPTIVE_MINIMAL_LOSSES:
        return RISK_MINIMAL, f"{consecutive_losses} pérdidas consecutivas — pausa máxima"

    if daily_loss_pct >= 3.0:
        return RISK_MINIMAL, f"Pérdida diaria {daily_loss_pct:.1f}% — modo mínimo"

    if consecutive_losses >= ADAPTIVE_REDUCED_LOSSES:
        return RISK_REDUCED, f"{consecutive_losses} pérdidas consecutivas — reducción de riesgo"

    if volatility == "High" and daily_loss_pct >= 1.0:
        return RISK_REDUCED, f"Alta volatilidad + pérdida {daily_loss_pct:.1f}%"

    if daily_loss_pct >= 2.0:
        return RISK_REDUCED, f"Pérdida diaria {daily_loss_pct:.1f}% — riesgo reducido"

    if consecutive_losses >= ADAPTIVE_CAUTIOUS_LOSSES:
        return RISK_CAUTIOUS, f"{consecutive_losses} pérdida(s) consecutiva(s) — precaución"

    if volatility == "High":
        return RISK_CAUTIOUS, "Alta volatilidad — modo cauteloso"

    if regime == "Ranging":
        return RISK_CAUTIOUS, "Mercado en rango — modo cauteloso"

    return RISK_NORMAL, "Condiciones normales"


# ── Lot Multiplier ─────────────────────────────────────────────────────────────

def _lot_multiplier(risk_mode: str, trade_score: int) -> float:
    """
    Calcula el multiplicador de lotaje según el Risk Mode y el score del trade.

    Un score alto puede mejorar el multiplicador (max +0.10) dentro del mismo modo.
    """
    base = {
        RISK_SAFE:     0.0,
        RISK_MINIMAL:  ADAPTIVE_LOT_MINIMAL,
        RISK_REDUCED:  ADAPTIVE_LOT_REDUCED,
        RISK_CAUTIOUS: ADAPTIVE_LOT_CAUTIOUS,
        RISK_NORMAL:   ADAPTIVE_LOT_NORMAL,
    }.get(risk_mode, ADAPTIVE_LOT_NORMAL)

    if base == 0.0:
        return 0.0

    # Bonus por score alto (solo aplica en modos CAUTIOUS o NORMAL)
    score_bonus = 0.0
    if risk_mode in (RISK_CAUTIOUS, RISK_NORMAL) and trade_score >= 75:
        score_bonus = 0.10

    return round(min(1.0, base + score_bonus), 2)


# ── Adaptive SL/TP Multipliers ─────────────────────────────────────────────────

def _adaptive_sl_tp(
    volatility: str,
    dangerous: bool,
    risk_mode: str,
    atr_ratio: float,
) -> tuple[float, float]:
    """
    Calcula multiplicadores SL/TP adaptativos.

    En mercados peligrosos: stops más amplios, objetivo conservador.
    En alta volatilidad:    stops más amplios para evitar ruido.
    En baja volatilidad:    stops más ajustados, objetivos menores.
    En modo reducido/mínimal: stops extras para proteger el capital.

    Returns:
        (sl_multiplier: float, tp_multiplier: float)
    """
    if dangerous or risk_mode in (RISK_MINIMAL, RISK_SAFE):
        return ADAPTIVE_SL_DANGEROUS, ADAPTIVE_TP_DANGEROUS

    if volatility == "High":
        # Escalar con ATR ratio para condiciones extremas
        scale = min(atr_ratio / 1.4, 1.5)  # cap at 1.5x the high_vol default
        sl = round(ADAPTIVE_SL_HIGH_VOL * scale, 2)
        tp = round(ADAPTIVE_TP_HIGH_VOL * scale, 2)
        return sl, tp

    if volatility == "Low":
        return ADAPTIVE_SL_LOW_VOL, ADAPTIVE_TP_LOW_VOL

    # Normal — usar defaults de config con pequeño ajuste por risk mode
    sl = SL_MULTIPLIER
    tp = TP_MULTIPLIER
    if risk_mode == RISK_REDUCED:
        sl = round(SL_MULTIPLIER * 1.2, 2)  # 20% más amplio en modo reducido
        tp = round(TP_MULTIPLIER * 1.1, 2)
    elif risk_mode == RISK_CAUTIOUS:
        sl = round(SL_MULTIPLIER * 1.1, 2)  # 10% más amplio en modo cauteloso
        tp = round(TP_MULTIPLIER * 1.05, 2)
    return sl, tp


# ── Confidence Gate ────────────────────────────────────────────────────────────

def _min_score_for_mode(risk_mode: str, regime: str, volatility: str) -> int:
    """
    Score mínimo requerido para abrir un trade según el modo de riesgo actual.

    Más estricto = más condiciones para permitir operar.
    """
    base = {
        RISK_SAFE:     101,  # never trade
        RISK_MINIMAL:  85,
        RISK_REDUCED:  70,
        RISK_CAUTIOUS: 55,
        RISK_NORMAL:   40,
    }.get(risk_mode, 40)

    # Bonus de requerimiento en condiciones adversas adicionales
    if volatility == "High" and risk_mode == RISK_NORMAL:
        base = max(base, 60)
    if regime == "Ranging" and risk_mode == RISK_NORMAL:
        base = max(base, 55)

    return base


# ── Telegram Alert ─────────────────────────────────────────────────────────────

def _send_mode_change_alert(
    old_mode: str,
    new_mode: str,
    reason: str,
    lot_mult: float,
    sl_mult: float,
    tp_mult: float,
) -> None:
    """Notifica por Telegram cuando el Risk Mode cambia."""
    if not ADAPTIVE_TELEGRAM_ALERTS:
        return
    if old_mode == new_mode:
        return
    try:
        from telegram_bot import send_message

        icons = {
            RISK_NORMAL:   "🟢",
            RISK_CAUTIOUS: "🟡",
            RISK_REDUCED:  "🟠",
            RISK_MINIMAL:  "🔴",
            RISK_SAFE:     "⛔",
        }
        icon = icons.get(new_mode, "⚪")
        old_icon = icons.get(old_mode, "⚪")

        msg = (
            f"{icon} Adaptive Engine — Risk Mode Cambió\n\n"
            f"  {old_icon} {old_mode}  →  {icon} {new_mode}\n\n"
            f"📋 Razón:          {reason}\n"
            f"📦 Lotaje:         ×{lot_mult:.2f}\n"
            f"🛑 SL Multiplicador: ×{sl_mult:.2f}\n"
            f"🎯 TP Multiplicador: ×{tp_mult:.2f}\n\n"
            f"⏰ {_now_iso()} UTC"
        )
        send_message(msg)
    except Exception:
        pass


# ── Public API ─────────────────────────────────────────────────────────────────

class AdaptiveEngine:
    """
    Motor Adaptativo del bot XAUUSD.

    Centraliza toda la lógica adaptativa y genera el estado completo
    que paper_trading.py necesita para ajustar su comportamiento.
    """

    def evaluate(
        self,
        regime_info: dict,
        consecutive_losses: int,
        daily_pnl: float,
        balance: float,
        trade_score: int = 50,
        spread_points: Optional[float] = None,
        atr: float = 0.0,
        price: float = 0.0,
        safe_mode: bool = False,
    ) -> dict:
        """
        Evalúa las condiciones actuales y genera el estado adaptativo completo.

        Args:
            regime_info:        Resultado de detect_regime() — dict con regime, volatility,
                                atr_ratio, consistency, trend_strength, etc.
            consecutive_losses: Streak de pérdidas consecutivas actual.
            daily_pnl:          P&L del día en USD (negativo = pérdida).
            balance:            Balance de la cuenta.
            trade_score:        Score de calidad del setup actual (0-100).
            spread_points:      Spread actual en puntos (None = usar bridge).
            atr:                ATR actual (para logging).
            price:              Precio actual (para logging).
            safe_mode:          True si advanced_risk ha activado safe mode.

        Returns:
            dict con todos los parámetros adaptativos + estado para dashboard.
        """
        regime      = regime_info.get("regime",      "Unknown")
        volatility  = regime_info.get("volatility",  "Normal")
        atr_ratio   = regime_info.get("atr_ratio",   1.0)
        consistency = regime_info.get("consistency", 50.0)
        ts = _now_iso()

        # ── 1. Dangerous regime ───────────────────────────────────────────────
        dangerous, danger_reason = is_dangerous_regime(
            regime, volatility, atr_ratio, consistency,
        )

        # ── 2. Daily loss percentage ───────────────────────────────────────────
        daily_loss_usd = max(0.0, -daily_pnl)
        daily_loss_pct = (daily_loss_usd / max(balance, 1.0)) * 100.0

        # ── 3. Risk mode ───────────────────────────────────────────────────────
        risk_mode, mode_reason = _determine_risk_mode(
            dangerous=dangerous,
            volatility=volatility,
            regime=regime,
            consecutive_losses=consecutive_losses,
            safe_mode=safe_mode,
            daily_loss_pct=daily_loss_pct,
        )

        # ── 4. Lot multiplier ──────────────────────────────────────────────────
        lot_mult = _lot_multiplier(risk_mode, trade_score)

        # ── 5. Adaptive SL/TP ─────────────────────────────────────────────────
        sl_mult, tp_mult = _adaptive_sl_tp(volatility, dangerous, risk_mode, atr_ratio)

        # ── 6. Minimum score gate ──────────────────────────────────────────────
        min_score = _min_score_for_mode(risk_mode, regime, volatility)
        score_gate_passed = (trade_score >= min_score) if risk_mode != RISK_SAFE else False

        # ── 7. Telegram alert on mode change ──────────────────────────────────
        prev = _load_state()
        old_mode = prev.get("risk_mode", RISK_NORMAL)
        _send_mode_change_alert(
            old_mode, risk_mode, mode_reason,
            lot_mult, sl_mult, tp_mult,
        )

        # ── 8. Build + save state ──────────────────────────────────────────────
        regime_enhanced = regime
        if dangerous:
            regime_enhanced = f"Dangerous ({regime})"

        state = {
            # ── Regime enhanced ────────────────────────────────────────────
            "regime":              regime,
            "regime_enhanced":     regime_enhanced,
            "volatility":          volatility,
            "atr_ratio":           round(atr_ratio, 3),
            "consistency":         round(consistency, 1),
            "trend_strength":      round(regime_info.get("trend_strength", 0.0), 3),
            "dangerous":           dangerous,
            "danger_reason":       danger_reason if dangerous else None,

            # ── Risk mode ─────────────────────────────────────────────────
            "risk_mode":           risk_mode,
            "risk_mode_reason":    mode_reason,
            "previous_risk_mode":  old_mode,

            # ── Lot sizing ────────────────────────────────────────────────
            "lot_multiplier":      lot_mult,

            # ── Adaptive SL/TP ────────────────────────────────────────────
            "sl_multiplier":       sl_mult,
            "tp_multiplier":       tp_mult,
            "sl_multiplier_base":  SL_MULTIPLIER,
            "tp_multiplier_base":  TP_MULTIPLIER,

            # ── Confidence gate ───────────────────────────────────────────
            "min_score_required":  min_score,
            "trade_score":         trade_score,
            "score_gate_passed":   score_gate_passed,

            # ── Context ───────────────────────────────────────────────────
            "consecutive_losses":  consecutive_losses,
            "daily_loss_pct":      round(daily_loss_pct, 2),
            "daily_loss_usd":      round(daily_loss_usd, 2),
            "safe_mode":           safe_mode,
            "spread_points":       spread_points,

            # ── Metadata ──────────────────────────────────────────────────
            "updated_at":          ts,
            "atr":                 round(atr, 4) if atr else None,
            "price":               round(price, 2) if price else None,
        }
        _save_state(state)
        return state

    def apply_lot_multiplier(self, base_lot: float, state: dict) -> float:
        """
        Aplica el multiplicador de lotaje al lot_size calculado por el risk engine.

        Args:
            base_lot: Lot size calculado por risk_engine.calculate_lot_size()
            state:    Resultado de evaluate()

        Returns:
            float: lot ajustado, nunca menor que 0.01
        """
        multiplier = state.get("lot_multiplier", 1.0)
        if multiplier <= 0:
            return 0.0
        from config import MIN_LOT, MAX_LOT, LOT_STEP
        adjusted = round(base_lot * multiplier / LOT_STEP) * LOT_STEP
        return max(MIN_LOT, min(MAX_LOT, round(adjusted, 2)))

    def apply_sl_tp(
        self,
        signal: str,
        price: float,
        atr: float,
        state: dict,
    ) -> tuple[float, float]:
        """
        Calcula SL/TP usando los multiplicadores adaptativos del estado actual.

        Args:
            signal: "BUY" o "SELL"
            price:  Precio de entrada
            atr:    ATR actual
            state:  Resultado de evaluate()

        Returns:
            (stop_loss, take_profit)
        """
        sl_mult = state.get("sl_multiplier", SL_MULTIPLIER)
        tp_mult = state.get("tp_multiplier", TP_MULTIPLIER)

        if signal == "BUY":
            stop_loss   = round(price - sl_mult * atr, 2)
            take_profit = round(price + tp_mult * atr, 2)
        else:
            stop_loss   = round(price + sl_mult * atr, 2)
            take_profit = round(price - tp_mult * atr, 2)

        return stop_loss, take_profit

    def should_skip_trade(self, state: dict) -> tuple[bool, str]:
        """
        Verifica si el adaptive engine bloquea un trade.

        Returns:
            (should_skip: bool, reason: str)
        """
        risk_mode = state.get("risk_mode", RISK_NORMAL)
        if risk_mode == RISK_SAFE:
            return True, "Adaptive Engine: SAFE mode activo"

        if state.get("lot_multiplier", 1.0) <= 0:
            return True, "Adaptive Engine: lotaje = 0 (condiciones de mercado extremas)"

        if not state.get("score_gate_passed", True):
            min_score = state.get("min_score_required", 40)
            actual    = state.get("trade_score", 0)
            return True, (
                f"Adaptive Engine: score {actual}/100 < mínimo {min_score} "
                f"para modo {risk_mode}"
            )

        return False, ""


def format_telegram_block(state: dict) -> str:
    """Bloque de resumen del adaptive engine para alertas Telegram."""
    if not state:
        return "── Adaptive Engine ──\n❔ Estado no disponible"

    mode    = state.get("risk_mode", "?")
    lot_m   = state.get("lot_multiplier", 1.0)
    sl_m    = state.get("sl_multiplier",  1.5)
    tp_m    = state.get("tp_multiplier",  2.5)
    danger  = state.get("dangerous",      False)
    vol     = state.get("volatility",     "?")
    regime  = state.get("regime",         "?")
    score   = state.get("trade_score",    0)
    min_s   = state.get("min_score_required", 40)

    mode_icons = {
        RISK_NORMAL:   "🟢",
        RISK_CAUTIOUS: "🟡",
        RISK_REDUCED:  "🟠",
        RISK_MINIMAL:  "🔴",
        RISK_SAFE:     "⛔",
    }
    icon = mode_icons.get(mode, "⚪")

    danger_line = f"⚠️ PELIGROSO: {state['danger_reason']}\n" if danger else ""

    return (
        f"── Adaptive Engine ──\n"
        f"{icon} Modo:       {mode}\n"
        f"📦 Lotaje:    ×{lot_m:.2f}\n"
        f"🛑 SL:        ×{sl_m:.2f}  |  🎯 TP: ×{tp_m:.2f}\n"
        f"🌐 Regime:    {regime} · {vol}\n"
        f"⭐ Score:     {score}/100 (mín {min_s})\n"
        f"{danger_line}"
    )


if __name__ == "__main__":
    engine = AdaptiveEngine()
    test_regime = {
        "regime":         "Trending Up",
        "volatility":     "High",
        "atr_ratio":      1.8,
        "consistency":    55.0,
        "trend_strength": 0.8,
        "available":      True,
    }
    result = engine.evaluate(
        regime_info=test_regime,
        consecutive_losses=2,
        daily_pnl=-150.0,
        balance=10000.0,
        trade_score=72,
    )
    print(format_telegram_block(result))
    for k, v in result.items():
        print(f"  {k}: {v}")
