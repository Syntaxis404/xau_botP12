"""
ai_calibration.py
──────────────────
AI Calibration Engine — auto-adjusts confidence thresholds and evaluates
the precision of every signal filter and strategy using real execution data.

State file: trades/ai_calibration.json
Run:        python3 ai_calibration.py [--json]
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from typing import Any

TRADES_DIR     = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE     = os.path.join(TRADES_DIR, "ai_calibration.json")
PAPER_FILE     = os.path.join(TRADES_DIR, "paper_trades.json")
STRATEGY_FILE  = os.path.join(TRADES_DIR, "strategy_stats.json")
EXEC_STATE_FILE = os.path.join(TRADES_DIR, "execution_state.json")


def _read_json(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def _write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def _load_closed_trades(days: int = 30) -> list[dict]:
    paper = _read_json(PAPER_FILE)
    closed = paper.get("closed_trades", [])
    if days <= 0:
        return closed
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = []
    for t in closed:
        ct = t.get("close_time") or t.get("closed_at") or ""
        try:
            if "T" in ct:
                td = datetime.fromisoformat(ct.replace("Z", "+00:00"))
            else:
                from datetime import datetime as _dt
                td = _dt.strptime(ct, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
            if td >= cutoff:
                result.append(t)
        except Exception:
            result.append(t)
    return result


def _win(t: dict) -> bool:
    return (t.get("outcome") or t.get("result", "")).lower() == "win"


def _score(t: dict) -> float | None:
    v = t.get("score") or t.get("quality_score")
    try:
        return float(v)
    except Exception:
        return None


def compute_calibration() -> dict:
    """Calibrate confidence thresholds using closed trade data."""
    now    = datetime.now(timezone.utc)
    closed = _load_closed_trades(days=30)
    stats  = _read_json(STRATEGY_FILE)
    exec_s = _read_json(EXEC_STATE_FILE)

    # ── Score-based calibration ───────────────────────────────────────────────
    scored_wins  = [t for t in closed if _win(t) and _score(t) is not None]
    scored_loss  = [t for t in closed if not _win(t) and _score(t) is not None]

    avg_score_wins   = round(sum(_score(t) for t in scored_wins) / len(scored_wins), 1) if scored_wins else None
    avg_score_losses = round(sum(_score(t) for t in scored_loss) / len(scored_loss), 1) if scored_loss else None

    # Suggested threshold: midpoint between avg win/loss score, clamped
    if avg_score_wins and avg_score_losses:
        suggested_min_score = round((avg_score_wins + avg_score_losses) / 2)
        suggested_min_score = max(30, min(75, suggested_min_score))
    elif avg_score_wins:
        suggested_min_score = max(30, round(avg_score_wins * 0.7))
    else:
        suggested_min_score = 40  # default

    # ── Filter precision analysis ─────────────────────────────────────────────
    # Score buckets: High (70+), Medium (40-69), Low (<40)
    bucket_data: dict[str, dict] = {"high": {}, "medium": {}, "low": {}}
    for t in closed:
        s = _score(t)
        if s is None:
            continue
        if s >= 70:
            bucket = "high"
        elif s >= 40:
            bucket = "medium"
        else:
            bucket = "low"
        w = _win(t)
        bucket_data[bucket]["trades"] = bucket_data[bucket].get("trades", 0) + 1
        bucket_data[bucket]["wins"]   = bucket_data[bucket].get("wins",   0) + (1 if w else 0)

    filter_precision: list[dict] = []
    for bucket, d in bucket_data.items():
        n = d.get("trades", 0)
        w = d.get("wins", 0)
        wr = round(w / n * 100, 1) if n else None
        filter_precision.append({
            "bucket":     bucket,
            "trades":     n,
            "wins":       w,
            "win_rate":   wr,
            "precision":  _precision_label(wr),
        })

    # ── Strategy effectiveness ────────────────────────────────────────────────
    strategy_effectiveness: list[dict] = []
    strategies_raw = stats.get("strategies", stats)  # handle both shapes
    for name, data in strategies_raw.items():
        if not isinstance(data, dict):
            continue
        n     = data.get("total_trades") or (data.get("wins", 0) + data.get("losses", 0))
        wins  = data.get("wins", 0)
        wr    = round(wins / n * 100, 1) if n else None
        pnl   = data.get("total_pnl_usd", 0)
        eff   = _effectiveness_label(wr, pnl, n)
        strategy_effectiveness.append({
            "name":          name,
            "display_name":  data.get("display_name", name.replace("_", " ").title()),
            "trades":        n,
            "wins":          wins,
            "win_rate":      wr,
            "pnl_usd":       round(float(pnl), 2),
            "effectiveness": eff,
            "auto_disabled": data.get("auto_disabled", False),
            "recommendation": _strategy_recommendation(wr, n, pnl),
        })

    # ── Execution decisions analysis ──────────────────────────────────────────
    decisions = exec_s.get("recent_decisions", [])
    approved  = sum(1 for d in decisions if d.get("approved"))
    blocked   = len(decisions) - approved
    block_rate = round(blocked / len(decisions) * 100, 1) if decisions else None

    # ── Calibration confidence score ──────────────────────────────────────────
    data_points = len(closed)
    calibration_confidence = min(100, int(data_points / 50 * 60) + 40) if data_points else 10
    calibration_status     = _calibration_status(calibration_confidence, data_points)

    # ── Overall system accuracy ───────────────────────────────────────────────
    all_wins   = sum(1 for t in closed if _win(t))
    all_trades = len(closed)
    overall_accuracy = round(all_wins / all_trades * 100, 1) if all_trades else None

    result = {
        "updated_at":             now.isoformat(),
        "calibration_confidence": calibration_confidence,
        "calibration_status":     calibration_status,
        "data_points":            data_points,
        "overall_accuracy":       overall_accuracy,

        "score_thresholds": {
            "current_high":     70,
            "current_medium":   40,
            "suggested_min":    suggested_min_score,
            "avg_score_wins":   avg_score_wins,
            "avg_score_losses": avg_score_losses,
            "score_separation": round(avg_score_wins - avg_score_losses, 1) if (avg_score_wins and avg_score_losses) else None,
        },

        "filter_precision": filter_precision,

        "strategy_effectiveness": strategy_effectiveness,

        "execution_decisions": {
            "total":      len(decisions),
            "approved":   approved,
            "blocked":    blocked,
            "block_rate": block_rate,
        },

        "recommendations": _build_recommendations(
            overall_accuracy, suggested_min_score, filter_precision, strategy_effectiveness
        ),
    }

    _write_json(STATE_FILE, result)
    return result


def _precision_label(wr: float | None) -> str:
    if wr is None:    return "No data"
    if wr >= 65:      return "High precision"
    if wr >= 50:      return "Adequate"
    if wr >= 35:      return "Low precision"
    return "Poor — review filter"


def _effectiveness_label(wr: float | None, pnl: float, n: int) -> str:
    if n < 3:         return "Insufficient data"
    if wr is None:    return "No data"
    if wr >= 60 and pnl > 0:  return "Effective"
    if wr >= 50:              return "Moderate"
    if wr >= 40:              return "Underperforming"
    return "Ineffective"


def _strategy_recommendation(wr: float | None, n: int, pnl: float) -> str:
    if n < 5:                       return "Collect more data"
    if wr is None:                  return "No data"
    if wr >= 60 and pnl > 0:        return "Continue — performing well"
    if wr >= 50:                    return "Monitor — marginal performance"
    if wr >= 40:                    return "Caution — consider reducing exposure"
    return "Review — consider disabling"


def _calibration_status(confidence: int, data_points: int) -> str:
    if data_points == 0:     return "No data"
    if confidence < 30:      return "Initializing"
    if confidence < 60:      return "Calibrating"
    if confidence < 80:      return "Calibrated"
    return "Well calibrated"


def _build_recommendations(
    accuracy: float | None,
    suggested_score: int,
    precision: list[dict],
    strategies: list[dict],
) -> list[str]:
    recs: list[str] = []

    if accuracy is not None:
        if accuracy < 45:
            recs.append("Overall win rate below 45% — consider tightening entry filters")
        elif accuracy >= 60:
            recs.append("Strong win rate — current filter configuration is effective")

    if suggested_score > 45:
        recs.append(f"Raise minimum score threshold to {suggested_score} to improve precision")

    for p in precision:
        if p["bucket"] == "low" and p.get("trades", 0) > 5:
            recs.append("Low-quality trades are being executed — enforce score blocking")
        if p["bucket"] == "high" and p.get("win_rate") and p["win_rate"] < 50:
            recs.append("High-score trades underperforming — re-evaluate scoring weights")

    for s in strategies:
        if s["effectiveness"] in ("Ineffective", "Underperforming") and s["trades"] >= 5:
            recs.append(f"Strategy '{s['display_name']}' underperforming — monitor or disable")

    if not recs:
        recs.append("System calibration nominal — no immediate action required")

    return recs


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_calibration()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Calibration:     {data['calibration_status']} ({data['calibration_confidence']}%)")
        print(f"Data points:     {data['data_points']}")
        print(f"Overall accuracy:{data['overall_accuracy']}%")
        print(f"Suggested score: {data['score_thresholds']['suggested_min']}")
        print("\nFilter precision:")
        for fp in data["filter_precision"]:
            print(f"  {fp['bucket']:8s}  {fp['trades']:3} trades  WR {fp.get('win_rate', '--')}%  {fp['precision']}")
        print("\nRecommendations:")
        for r in data["recommendations"]:
            print(f"  • {r}")
