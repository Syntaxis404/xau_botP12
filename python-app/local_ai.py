"""
local_ai.py
───────────
AI-Assisted Trading Engine — fully local, sin APIs externas ni claves.

Subsistemas:
  1. Market Classifier  — clasifica mercado con scoring ponderado multi-factor
  2. Trade Filter       — probabilidad estadística de éxito del setup
  3. Anomaly Detector   — Z-score rolling para detectar condiciones fuera de patrón
  4. Performance Optimizer — análisis de historial para recomendaciones adaptativas
  5. Decision Logger    — registro JSONL de decisiones IA con contexto

Garantías de seguridad (no pueden ser anuladas por IA):
  ✅ La IA NO abre ni cierra operaciones
  ✅ La IA NO incrementa el tamaño del lote
  ✅ La IA NO elimina ni amplía el SL por debajo del mínimo configurado
  ✅ La IA NO bypasea safe_mode, adaptive engine ni protecciones existentes
  ✅ Todas las señales IA son advisory — los safety gates normales siguen activos
"""

import json
import math
import os
from datetime import datetime, timezone
from typing import Any

from config import (
    AI_ENABLED,
    AI_ANOMALY_ZSCORE_THRESHOLD,
    AI_ANOMALY_WINDOW_SIZE,
    AI_FILTER_PROBABILITY_GATE,
    AI_OPTIMIZE_MIN_TRADES,
    AI_LOG_DECISIONS,
    AI_LOG_FILE,
    AI_LOG_MAX_ENTRIES,
    AI_STATE_FILE,
)


# ── Helpers matemáticos ───────────────────────────────────────────────────────

def _mean(values: list) -> float:
    return sum(values) / len(values) if values else 0.0


def _std(values: list) -> float:
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    variance = sum((x - m) ** 2 for x in values) / (len(values) - 1)
    return math.sqrt(variance)


def _zscore(value: float, samples: list) -> float | None:
    """Z-score de `value` contra el baseline = samples[:-1] (el current es el último)."""
    baseline = samples[:-1]
    if len(baseline) < 3:
        return None
    m = _mean(baseline)
    s = _std(baseline)
    if s == 0:
        return None
    return (value - m) / s


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ── 1. Market Classifier ──────────────────────────────────────────────────────

def _classify_market(
    regime_info: dict,
    indicators: dict,
    session_label: str,
) -> dict:
    """
    Clasificador de mercado multi-factor con scoring ponderado tipo Bayesiano.
    Puntúa 5 categorías y devuelve la ganadora con mayor confianza.

    Categorías:
      trending  — tendencia clara con alineación multi-timeframe
      ranging   — mercado en rango lateral consolidado
      dangerous — volatilidad extrema o régimen peligroso
      unstable  — volatilidad elevada sin dirección clara
      favorable — condiciones óptimas para trading (sesión + ATR + tendencia)
    """
    atr_ratio   = float(regime_info.get("atr_ratio", 1.0) or 1.0)
    volatility  = str(regime_info.get("volatility", "Normal") or "Normal")
    consistency = float(regime_info.get("consistency", 50.0) or 50.0)
    regime      = str(regime_info.get("regime", "Unknown") or "Unknown")
    dangerous   = bool(regime_info.get("dangerous", False))

    rsi         = float(indicators.get("rsi_5m", 50.0) or 50.0)
    bullish_1h  = bool(indicators.get("trend_1h_bullish", False))
    bullish_15m = bool(indicators.get("trend_15m_bullish", False))
    trend_aligned = (bullish_1h == bullish_15m)

    scores: dict[str, float] = {
        "trending":  0.0,
        "ranging":   0.0,
        "dangerous": 0.0,
        "unstable":  0.0,
        "favorable": 0.0,
    }

    # ── Dangerous ─────────────────────────────────────────────────────────────
    if dangerous:
        scores["dangerous"] += 65
    if atr_ratio >= 2.5:
        scores["dangerous"] += _clamp((atr_ratio - 2.5) * 22, 0, 35)
    if volatility == "High" and consistency < 40:
        scores["dangerous"] += 22
    if atr_ratio >= 3.0:
        scores["dangerous"] += 15   # extremo absoluto

    # ── Unstable ──────────────────────────────────────────────────────────────
    if 1.7 <= atr_ratio < 2.5 and not dangerous:
        scores["unstable"] += _clamp((atr_ratio - 1.7) * 45, 0, 55)
    if volatility == "High" and not dangerous:
        scores["unstable"] += 22
    if consistency < 45 and not dangerous:
        scores["unstable"] += 15
    if abs(rsi - 50) > 30:
        scores["unstable"] += 8

    # ── Trending ──────────────────────────────────────────────────────────────
    if "Trend" in regime or "Momentum" in regime:
        scores["trending"] += 42
    if trend_aligned:
        scores["trending"] += 22
    if consistency >= 60:
        scores["trending"] += 16
    if volatility == "Normal" and atr_ratio <= 1.5:
        scores["trending"] += 10
    if 35 <= rsi <= 65:
        scores["trending"] += 8

    # ── Ranging ───────────────────────────────────────────────────────────────
    if "Range" in regime or "Ranging" in regime or "Consolidat" in regime:
        scores["ranging"] += 42
    if not trend_aligned:
        scores["ranging"] += 18
    if volatility == "Low":
        scores["ranging"] += 18
    if 40 <= consistency < 62:
        scores["ranging"] += 10
    if 42 <= rsi <= 58:
        scores["ranging"] += 8

    # ── Favorable ─────────────────────────────────────────────────────────────
    prime = ("london", "new york", "ny", "london+newyork")
    if any(s in session_label.lower() for s in prime):
        scores["favorable"] += 22
    if volatility == "Normal" and 0.8 <= atr_ratio <= 1.35:
        scores["favorable"] += 22
    if consistency >= 65:
        scores["favorable"] += 16
    if ("Trend" in regime or "Momentum" in regime) and trend_aligned:
        scores["favorable"] += 16
    if 45 <= rsi <= 60:
        scores["favorable"] += 8

    # Cap en 100
    for k in scores:
        scores[k] = int(_clamp(scores[k], 0, 100))

    # Ganador = mayor puntaje
    winner     = max(scores, key=lambda k: scores[k])
    confidence = scores[winner]

    # Bias de dirección
    if bullish_1h and bullish_15m:
        bias = "bullish"
    elif not bullish_1h and not bullish_15m:
        bias = "bearish"
    else:
        bias = "neutral"

    # Nivel de riesgo
    if winner == "dangerous" or atr_ratio >= 2.5:
        risk_level = "extreme"
    elif winner == "unstable" or atr_ratio >= 1.8:
        risk_level = "high"
    elif winner in ("ranging", "trending") and atr_ratio <= 1.3:
        risk_level = "low"
    else:
        risk_level = "medium"

    # Recomendación de trading
    rec_map = {
        "favorable": "aggressive",
        "trending":  "normal",
        "ranging":   "cautious",
        "unstable":  "avoid",
        "dangerous": "avoid",
    }
    trade_rec = rec_map.get(winner, "cautious")

    # Razonamiento legible
    parts = []
    if atr_ratio >= 1.8:
        parts.append(f"ATR {atr_ratio:.1f}× baseline")
    if dangerous:
        parts.append("régimen PELIGROSO")
    if consistency >= 65:
        parts.append(f"consistencia {consistency:.0f}%")
    elif consistency < 40:
        parts.append(f"consistencia baja {consistency:.0f}%")
    parts.append("1H+15M alineados" if trend_aligned else "1H/15M conflictivos")
    if volatility != "Normal":
        parts.append(f"volatilidad {volatility.lower()}")

    return {
        "classification":       winner,
        "confidence":           confidence,
        "bias":                 bias,
        "risk_level":           risk_level,
        "reasoning":            "; ".join(parts),
        "trade_recommendation": trade_rec,
        "scores":               scores,
    }


# ── 2. Trade Filter ───────────────────────────────────────────────────────────

def _filter_trade(
    signal: str,
    trade_score: float,
    market_class: dict,
    session_label: str,
    consecutive_losses: int,
    atr_ratio: float,
) -> dict:
    """
    Filtro de trades probabilístico multi-factor.
    Calcula la probabilidad de éxito del setup actual usando factores ponderados.
    La IA puede advertir pero NO bloquea trades por sí sola.
    """
    base = _clamp(trade_score / 100.0, 0.0, 1.0)

    # Factor de régimen de mercado
    regime_factors = {
        "favorable": 1.18,
        "trending":  1.12,
        "ranging":   0.88,
        "unstable":  0.58,
        "dangerous": 0.22,
    }
    classification = market_class.get("classification", "ranging")
    regime_f = regime_factors.get(classification, 0.85)

    # Factor de sesión
    sl = session_label.lower()
    if "london" in sl and ("new york" in sl or "ny" in sl):
        session_f = 1.18  # overlap = mejor liquidez
    elif "london" in sl or "new york" in sl or "ny" in sl:
        session_f = 1.08
    elif "asian" in sl or "asia" in sl:
        session_f = 0.82
    elif "closed" in sl:
        session_f = 0.45
    else:
        session_f = 0.78

    # Decaimiento por racha de pérdidas
    loss_f = _clamp(1.0 - consecutive_losses * 0.10, 0.28, 1.0)

    # Factor ATR (volatilidad actual vs baseline)
    if atr_ratio >= 2.5:
        atr_f = 0.30
    elif atr_ratio >= 1.8:
        atr_f = 0.62
    elif atr_ratio >= 1.4:
        atr_f = 0.85
    elif atr_ratio < 0.7:
        atr_f = 0.80   # mercado muerto
    else:
        atr_f = 1.0

    # Factor alineación de bias
    bias = market_class.get("bias", "neutral")
    if (signal == "BUY" and bias == "bullish") or (signal == "SELL" and bias == "bearish"):
        bias_f = 1.12   # con-tendencia
    elif bias == "neutral":
        bias_f = 1.0
    else:
        bias_f = 0.83   # contra-tendencia

    # Probabilidad compuesta
    prob = base * regime_f * session_f * loss_f * atr_f * bias_f
    prob_score = int(_clamp(prob * 100, 0, 100))

    # Enhancement de confianza (puede ser negativo)
    enhancement = int(_clamp((prob - base) * 100, -25, 25))

    # Razones de rechazo (hard) y advertencias (soft)
    rejection_reasons: list[str] = []
    risk_warnings: list[str] = []

    if classification == "dangerous":
        rejection_reasons.append("Mercado peligroso")
    if classification == "unstable" and prob_score < 30:
        rejection_reasons.append("Mercado muy inestable")
    if consecutive_losses >= 3:
        risk_warnings.append(f"{consecutive_losses} pérdidas consecutivas")
    if atr_ratio >= 2.0:
        risk_warnings.append(f"ATR spike {atr_ratio:.1f}× baseline")
    if bias_f < 0.9 and bias != "neutral":
        risk_warnings.append("Setup contra-tendencia")
    if "closed" in session_label.lower():
        risk_warnings.append("Mercado cerrado")
    if prob_score < 35 and not rejection_reasons:
        risk_warnings.append(f"Probabilidad baja ({prob_score}%)")

    approved = prob_score >= AI_FILTER_PROBABILITY_GATE and not rejection_reasons

    if approved and not risk_warnings:
        recommendation = "enter"
    elif prob_score >= 38:
        recommendation = "wait"
    else:
        recommendation = "skip"

    return {
        "signal":                  signal,
        "approved":                approved,
        "probability_score":       prob_score,
        "confidence_enhancement":  enhancement,
        "rejection_reasons":       rejection_reasons,
        "risk_warnings":           risk_warnings,
        "recommendation":          recommendation,
        "factors": {
            "base_score":  int(base * 100),
            "regime":      round(regime_f, 2),
            "session":     round(session_f, 2),
            "loss_streak": round(loss_f, 2),
            "atr":         round(atr_f, 2),
            "bias":        round(bias_f, 2),
        },
    }


# ── 3. Anomaly Detector ───────────────────────────────────────────────────────

def _detect_anomalies(
    spread_points,
    atr: float,
    regime_info: dict,
    rolling_stats: dict,
) -> dict:
    """
    Detector de anomalías basado en Z-score con ventana deslizante.
    Compara ATR y spread actuales contra su baseline histórico reciente.
    Actualiza rolling_stats in-place con las nuevas muestras.
    """
    window = AI_ANOMALY_WINDOW_SIZE

    def _update(key: str, value) -> list:
        samples = rolling_stats.get(key, [])
        if value is not None and value > 0:
            samples.append(round(float(value), 5))
        if len(samples) > window:
            samples = samples[-window:]
        rolling_stats[key] = samples
        return samples

    # ATR
    atr_samples = _update("atr_samples", atr)
    atr_z = _zscore(atr, atr_samples)
    atr_anomaly = atr_z is not None and atr_z > AI_ANOMALY_ZSCORE_THRESHOLD

    # Spread
    sp_samples  = _update("spread_samples", spread_points)
    spread_z: float | None = None
    spread_anomaly = False
    if spread_points is not None and len(sp_samples) >= 4:
        spread_z = _zscore(float(spread_points), sp_samples)
        spread_anomaly = spread_z is not None and spread_z > AI_ANOMALY_ZSCORE_THRESHOLD

    dangerous  = bool(regime_info.get("dangerous", False))
    atr_ratio  = float(regime_info.get("atr_ratio", 1.0) or 1.0)

    detected = spread_anomaly or atr_anomaly or dangerous

    # Tipo y severidad
    if dangerous or (atr_z is not None and atr_z > 3.8):
        anomaly_type = "volatility_explosion"
        severity     = "critical"
    elif atr_anomaly:
        anomaly_type = "atr_spike"
        severity     = "high" if (atr_z or 0) > 3.2 else "medium"
    elif spread_anomaly:
        anomaly_type = "spread_spike"
        severity     = "high" if (spread_z or 0) > 3.8 else "medium"
    elif atr_ratio > 1.5 and not dangerous:
        anomaly_type = "elevated_volatility"
        severity     = "low"
        detected     = True
    else:
        anomaly_type = "normal"
        severity     = "none"

    desc_parts = []
    if spread_anomaly and spread_z is not None:
        desc_parts.append(f"Spread Z={spread_z:.1f}σ")
    if atr_anomaly and atr_z is not None:
        desc_parts.append(f"ATR Z={atr_z:.1f}σ")
    if dangerous:
        desc_parts.append("Régimen peligroso")

    action_map = {
        "critical": "avoid",
        "high":     "wait",
        "medium":   "wait",
        "low":      "continue",
        "none":     "continue",
    }

    return {
        "detected":           detected,
        "type":               anomaly_type,
        "severity":           severity,
        "description":        "; ".join(desc_parts) if desc_parts else "Condiciones normales",
        "spread_zscore":      round(spread_z, 2)  if spread_z  is not None else None,
        "atr_zscore":         round(atr_z, 2)     if atr_z     is not None else None,
        "recommended_action": action_map.get(severity, "continue"),
        "window_size":        len(atr_samples),
    }


# ── 4. Performance Optimizer ──────────────────────────────────────────────────

def _detect_loss_cluster(loss_times: list) -> bool:
    """Detecta si 3+ pérdidas ocurrieron dentro de una ventana de 120 minutos."""
    if len(loss_times) < 3:
        return False
    timestamps = []
    for t in loss_times:
        try:
            dt = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
            timestamps.append(dt.timestamp())
        except Exception:
            pass
    timestamps.sort()
    for i in range(len(timestamps) - 2):
        if timestamps[i + 2] - timestamps[i] <= 7200:
            return True
    return False


def _optimize_performance(closed_trades: list) -> dict:
    """
    Analiza historial de trades cerrados para encontrar patrones estadísticos.
    Genera recomendaciones adaptativas basadas en datos reales del bot.
    """
    total = len(closed_trades)
    if total < AI_OPTIMIZE_MIN_TRADES:
        return {
            "available":       False,
            "message":         f"Se necesitan {AI_OPTIMIZE_MIN_TRADES}+ trades cerrados (hay {total})",
            "trades_analyzed": total,
        }

    by_hour: dict     = {}
    by_session: dict  = {}
    by_strategy: dict = {}
    score_wins:   list = []
    score_losses: list = []
    loss_times:   list = []

    for t in closed_trades:
        result = t.get("result", "")
        is_win = result == "WIN"

        # Análisis por hora UTC
        opened_at = t.get("opened_at", "")
        if opened_at:
            try:
                dt = datetime.fromisoformat(str(opened_at).replace("Z", "+00:00"))
                h  = dt.hour
                by_hour.setdefault(h, {"wins": 0, "total": 0})
                by_hour[h]["total"] += 1
                if is_win:
                    by_hour[h]["wins"] += 1
            except Exception:
                pass

        # Sesión
        session = str(t.get("session", "Unknown") or "Unknown")
        by_session.setdefault(session, {"wins": 0, "total": 0})
        by_session[session]["total"] += 1
        if is_win:
            by_session[session]["wins"] += 1

        # Estrategia
        strategy = str(t.get("strategy", "Unknown") or "Unknown")
        by_strategy.setdefault(strategy, {"wins": 0, "total": 0})
        by_strategy[strategy]["total"] += 1
        if is_win:
            by_strategy[strategy]["wins"] += 1

        # Correlación score / resultado
        score = t.get("score")
        if score is not None:
            (score_wins if is_win else score_losses).append(float(score))

        if not is_win and opened_at:
            loss_times.append(opened_at)

    def _wr(d: dict) -> float:
        return round(d["wins"] / d["total"] * 100, 1) if d["total"] else 0.0

    hour_wr     = {h: _wr(d) for h, d in by_hour.items()     if d["total"] >= 2}
    session_wr  = {s: _wr(d) for s, d in by_session.items()  if d["total"] >= 2}
    strategy_wr = {s: _wr(d) for s, d in by_strategy.items() if d["total"] >= 2}

    best_hours      = sorted(hour_wr,     key=lambda k: hour_wr[k],     reverse=True)[:4]
    worst_hours     = sorted(hour_wr,     key=lambda k: hour_wr[k])[:3]
    best_sessions   = sorted(session_wr,  key=lambda k: session_wr[k],  reverse=True)[:2]
    best_strategies = sorted(strategy_wr, key=lambda k: strategy_wr[k], reverse=True)[:2]

    avg_win_score  = round(_mean(score_wins),   1) if score_wins  else None
    avg_loss_score = round(_mean(score_losses), 1) if score_losses else None
    loss_cluster   = _detect_loss_cluster(loss_times)

    # Win rate global por señal (BUY/SELL)
    by_signal: dict = {}
    for t in closed_trades:
        sig = t.get("signal", "?") or "?"
        is_win = t.get("result", "") == "WIN"
        by_signal.setdefault(sig, {"wins": 0, "total": 0})
        by_signal[sig]["total"] += 1
        if is_win:
            by_signal[sig]["wins"] += 1
    signal_wr = {s: _wr(d) for s, d in by_signal.items() if d["total"] >= 2}

    # Recomendaciones adaptativas
    recs: list = []
    if best_sessions:
        best_s = best_sessions[0]
        recs.append(f"Sesión óptima: {best_s} ({session_wr.get(best_s, 0):.0f}% WR)")
    if worst_hours:
        recs.append(f"Evitar horas UTC: {worst_hours}")
    if best_hours:
        recs.append(f"Mejores horas UTC: {best_hours}")
    if avg_win_score and avg_loss_score and avg_win_score > avg_loss_score + 10:
        recs.append(
            f"Subir score gate (wins avg={avg_win_score:.0f} vs losses={avg_loss_score:.0f})"
        )
    if loss_cluster:
        recs.append("Clúster de pérdidas — considerar pausa breve")
    if best_strategies:
        best_strat = best_strategies[0]
        recs.append(
            f"Estrategia top: {best_strat} ({strategy_wr.get(best_strat, 0):.0f}% WR)"
        )

    return {
        "available":              True,
        "trades_analyzed":        total,
        "best_hours":             best_hours,
        "worst_hours":            worst_hours,
        "best_sessions":          best_sessions,
        "best_strategies":        best_strategies,
        "hour_win_rates":         {str(k): v for k, v in hour_wr.items()},
        "session_win_rates":      session_wr,
        "strategy_win_rates":     strategy_wr,
        "signal_win_rates":       signal_wr,
        "avg_win_score":          avg_win_score,
        "avg_loss_score":         avg_loss_score,
        "loss_cluster_detected":  loss_cluster,
        "recommendations":        recs,
    }


# ── 5. Decision Logger ────────────────────────────────────────────────────────

def _log_decision(entry: dict) -> None:
    """Agrega un registro al log de decisiones IA en formato JSONL (rotativo)."""
    if not AI_LOG_DECISIONS:
        return
    try:
        lines: list = []
        if os.path.isfile(AI_LOG_FILE):
            with open(AI_LOG_FILE) as f:
                lines = f.readlines()
        if len(lines) >= AI_LOG_MAX_ENTRIES:
            lines = lines[-(AI_LOG_MAX_ENTRIES - 1):]
        lines.append(json.dumps(entry, ensure_ascii=False) + "\n")
        with open(AI_LOG_FILE, "w") as f:
            f.writelines(lines)
    except Exception:
        pass


def _read_recent_decisions(n: int = 10) -> list:
    """Devuelve los últimos N registros del log de decisiones IA."""
    try:
        if not os.path.isfile(AI_LOG_FILE):
            return []
        with open(AI_LOG_FILE) as f:
            lines = f.readlines()
        result = []
        for line in reversed(lines[-(n):]):
            try:
                result.append(json.loads(line.strip()))
            except Exception:
                pass
        return result
    except Exception:
        return []


# ── LocalAI — Orchestrador principal ──────────────────────────────────────────

class LocalAI:
    """
    Motor IA local para el bot XAUUSD.
    Sin APIs externas, sin claves, sin latencia de red.
    Basado en modelos estadísticos, scoring heurístico y sistemas de reglas adaptativas.
    """

    def __init__(self) -> None:
        self._state = self._load_state()

    def _load_state(self) -> dict:
        try:
            if os.path.isfile(AI_STATE_FILE):
                with open(AI_STATE_FILE) as f:
                    return json.load(f)
        except Exception:
            pass
        return {
            "rolling_stats": {
                "atr_samples":    [],
                "spread_samples": [],
            },
            "cycle_count": 0,
        }

    def _save_state(self, result: dict) -> None:
        try:
            payload = {
                **result,
                "rolling_stats": self._state.get("rolling_stats", {}),
                "cycle_count":   self._state.get("cycle_count", 0),
            }
            with open(AI_STATE_FILE, "w") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def evaluate(
        self,
        regime_info: dict,
        indicators: dict,
        session_label: str,
        signal: str,
        trade_score: float,
        consecutive_losses: int,
        atr: float,
        price: float,
        spread_points=None,
        closed_trades=None,
    ) -> dict:
        """
        Ciclo completo de evaluación IA.
        Retorna el estado IA combinado y lo persiste en ai_state.json.
        """
        if not AI_ENABLED:
            return {"available": False, "disabled": True}

        self._state["cycle_count"] = self._state.get("cycle_count", 0) + 1
        rolling_stats = self._state.setdefault("rolling_stats", {})

        atr_ratio = float(regime_info.get("atr_ratio", 1.0) or 1.0)

        # ── 1. Clasificación de mercado ───────────────────────────────────────
        market = _classify_market(regime_info, indicators, session_label)

        # ── 2. Filtro de trade (sólo si hay señal activa) ─────────────────────
        if signal and signal != "NO TRADE":
            trade_filter = _filter_trade(
                signal, trade_score, market, session_label,
                consecutive_losses, atr_ratio,
            )
        else:
            trade_filter = {
                "signal":                  "NO TRADE",
                "approved":                None,
                "probability_score":       None,
                "confidence_enhancement":  0,
                "rejection_reasons":       [],
                "risk_warnings":           [],
                "recommendation":          "no_signal",
                "factors":                 {},
            }

        # ── 3. Detección de anomalías ─────────────────────────────────────────
        anomaly = _detect_anomalies(spread_points, atr, regime_info, rolling_stats)

        # ── 4. Optimización de rendimiento ────────────────────────────────────
        optimization = _optimize_performance(closed_trades or [])

        # ── 5. Componer resultado ─────────────────────────────────────────────
        now = _now_iso()
        result: dict[str, Any] = {
            "available":    True,
            "updated_at":   now,
            "cycle_count":  self._state["cycle_count"],
            "price":        price,
            "signal":       signal,
            "session":      session_label,
            "market":       market,
            "trade_filter": trade_filter,
            "anomaly":      anomaly,
            "optimization": optimization,
        }

        # ── 6. Log de decisión ────────────────────────────────────────────────
        _log_decision({
            "ts":              now,
            "cycle":           self._state["cycle_count"],
            "signal":          signal,
            "session":         session_label,
            "market_class":    market["classification"],
            "ai_confidence":   market["confidence"],
            "ai_bias":         market["bias"],
            "risk_level":      market["risk_level"],
            "trade_prob":      trade_filter.get("probability_score"),
            "approved":        trade_filter.get("approved"),
            "anomaly_type":    anomaly["type"],
            "anomaly_sev":     anomaly["severity"],
            "recommendation":  trade_filter.get("recommendation"),
            "score_input":     trade_score,
            "atr_ratio":       round(atr_ratio, 3),
        })

        # ── 7. Persistir estado ───────────────────────────────────────────────
        self._save_state(result)

        return result

    def get_recent_decisions(self, n: int = 10) -> list:
        return _read_recent_decisions(n)


# ── Formato Telegram ──────────────────────────────────────────────────────────

def format_telegram_block(ai_state: dict) -> str:
    """Bloque compacto de resumen IA para mensajes Telegram."""
    if not ai_state or not ai_state.get("available"):
        return "🤖 AI Engine: offline"

    market  = ai_state.get("market", {})
    anomaly = ai_state.get("anomaly", {})
    filt    = ai_state.get("trade_filter", {})

    class_icon = {
        "trending":  "📈",
        "ranging":   "↔️",
        "dangerous": "💀",
        "unstable":  "⚠️",
        "favorable": "✅",
    }.get(market.get("classification", ""), "❓")

    lines = [
        f"🤖 AI Engine — Ciclo #{ai_state.get('cycle_count', '?')}",
        f"{class_icon} Mercado:  {market.get('classification','?').upper()} "
        f"({market.get('confidence', 0)}% conf)",
        f"📊 Bias:    {market.get('bias','?').upper()}  "
        f"Risk: {market.get('risk_level','?').upper()}",
    ]
    if filt.get("probability_score") is not None:
        rec = filt.get("recommendation", "?").upper()
        lines.append(f"🎯 Prob:   {filt['probability_score']}%  ({rec})")

    if anomaly.get("detected"):
        sev = anomaly.get("severity", "?").upper()
        lines.append(f"⚠️ ANOMALÍA [{sev}]: {anomaly.get('description', '?')}")

    return "\n".join(lines)
