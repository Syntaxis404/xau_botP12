"""
adaptive_optimizer.py
──────────────────────
Adaptive Optimization — uses recent historical data to suggest adjustments to:
  - Score thresholds (min score to allow trade entry)
  - Filter settings (RSI, regime, volatility weights)
  - Risk mode recalibration

Does NOT modify config directly — produces recommendations that require
human approval or automated acceptance via the dashboard.

State file: trades/adaptive_optimization.json
Run:        python3 adaptive_optimizer.py [--json]
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from collections import defaultdict

TRADES_DIR    = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE    = os.path.join(TRADES_DIR, "adaptive_optimization.json")
PAPER_FILE    = os.path.join(TRADES_DIR, "paper_trades.json")
STRATEGY_FILE = os.path.join(TRADES_DIR, "strategy_stats.json")
RISK_ADV_FILE = os.path.join(TRADES_DIR, "risk_advanced.json")
ADAPTIVE_FILE = os.path.join(TRADES_DIR, "adaptive_state.json")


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


def _score(t: dict) -> float | None:
    v = t.get("score") or t.get("quality_score")
    try:
        return float(v)
    except Exception:
        return None


def _is_win(t: dict) -> bool:
    return (t.get("outcome") or t.get("result", "")).lower() == "win"


def _pnl(t: dict) -> float:
    try:
        return float(t.get("pnl_usd") or t.get("total_pnl_usd") or 0)
    except Exception:
        return 0.0


def _recent_trades(days: int = 30) -> list[dict]:
    paper  = _read_json(PAPER_FILE)
    closed = paper.get("closed_trades", [])
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = []
    for t in closed:
        ct = t.get("close_time") or t.get("closed_at") or ""
        try:
            if "T" in ct:
                td = datetime.fromisoformat(ct.replace("Z", "+00:00"))
            else:
                td = datetime.strptime(ct, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
            if td >= cutoff:
                result.append(t)
        except Exception:
            result.append(t)
    return result


def compute_optimization() -> dict:
    now    = datetime.now(timezone.utc)
    recent = _recent_trades(days=30)
    all_trades_paper = _read_json(PAPER_FILE).get("closed_trades", [])
    strategy_stats   = _read_json(STRATEGY_FILE)
    risk_adv         = _read_json(RISK_ADV_FILE)
    adaptive_state   = _read_json(ADAPTIVE_FILE)

    # ── 1. Score threshold optimization ──────────────────────────────────────
    scored_wins  = [_score(t) for t in recent if _is_win(t)  and _score(t) is not None]
    scored_loss  = [_score(t) for t in recent if not _is_win(t) and _score(t) is not None]

    avg_win_score  = round(sum(scored_wins)  / len(scored_wins),  1) if scored_wins  else None
    avg_loss_score = round(sum(scored_loss) / len(scored_loss), 1) if scored_loss else None

    # Optimal threshold: midpoint + 5% bias toward wins
    if avg_win_score and avg_loss_score:
        optimal_threshold = round(avg_loss_score + (avg_win_score - avg_loss_score) * 0.55)
        optimal_threshold = max(35, min(70, optimal_threshold))
    else:
        optimal_threshold = 40

    score_separation = round(avg_win_score - avg_loss_score, 1) if (avg_win_score and avg_loss_score) else None
    threshold_confidence = (
        "High"   if score_separation and score_separation >= 20 else
        "Medium" if score_separation and score_separation >= 10 else
        "Low"
    )

    # ── 2. Regime filter analysis ─────────────────────────────────────────────
    regime_stats: dict[str, dict] = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for t in recent:
        r = t.get("regime", "Unknown")
        regime_stats[r]["trades"] += 1
        regime_stats[r]["wins"]   += 1 if _is_win(t) else 0
        regime_stats[r]["pnl"]    += _pnl(t)

    regime_recs: list[dict] = []
    for regime, stats in regime_stats.items():
        n  = stats["trades"]
        wr = round(stats["wins"] / n * 100, 1) if n else None
        regime_recs.append({
            "regime":   regime,
            "trades":   n,
            "win_rate": wr,
            "pnl_usd":  round(stats["pnl"], 2),
            "verdict":  _regime_verdict(regime, wr, n),
        })
    regime_recs.sort(key=lambda x: x.get("win_rate") or 0, reverse=True)

    # ── 3. Session filter analysis ────────────────────────────────────────────
    session_stats: dict[str, dict] = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for t in recent:
        s = t.get("session", "Unknown")
        session_stats[s]["trades"] += 1
        session_stats[s]["wins"]   += 1 if _is_win(t) else 0
        session_stats[s]["pnl"]    += _pnl(t)

    session_recs: list[dict] = []
    for sess, stats in session_stats.items():
        n  = stats["trades"]
        wr = round(stats["wins"] / n * 100, 1) if n else None
        session_recs.append({
            "session":  sess,
            "trades":   n,
            "win_rate": wr,
            "pnl_usd":  round(stats["pnl"], 2),
            "verdict":  _session_verdict(wr, n),
        })
    session_recs.sort(key=lambda x: x.get("win_rate") or 0, reverse=True)

    # ── 4. Volatility filter calibration ─────────────────────────────────────
    vol_stats: dict[str, dict] = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for t in recent:
        v = t.get("volatility", "Unknown")
        vol_stats[v]["trades"] += 1
        vol_stats[v]["wins"]   += 1 if _is_win(t) else 0
        vol_stats[v]["pnl"]    += _pnl(t)

    vol_analysis: list[dict] = []
    for vol, stats in vol_stats.items():
        n  = stats["trades"]
        wr = round(stats["wins"] / n * 100, 1) if n else None
        vol_analysis.append({
            "volatility": vol,
            "trades":     n,
            "win_rate":   wr,
            "pnl_usd":    round(stats["pnl"], 2),
        })

    # ── 5. Risk mode optimization ─────────────────────────────────────────────
    current_risk_mode    = adaptive_state.get("risk_mode",     "Normal")
    current_lot_mult     = adaptive_state.get("lot_multiplier", 1.0)
    current_sl_mult      = adaptive_state.get("sl_multiplier",  1.5)
    recent_win_rate      = None
    if recent:
        wins = sum(1 for t in recent if _is_win(t))
        recent_win_rate = round(wins / len(recent) * 100, 1)

    risk_mode_rec = _recommend_risk_mode(recent_win_rate, risk_adv)

    # ── 6. Build optimization actions ─────────────────────────────────────────
    actions: list[dict] = []

    if optimal_threshold != 40:
        actions.append({
            "type":        "score_threshold",
            "parameter":   "EXEC_BLOCK_LOW_QUALITY threshold",
            "current":     40,
            "suggested":   optimal_threshold,
            "confidence":  threshold_confidence,
            "reason":      f"Score separation: {score_separation or 'N/A'} pts between wins/losses",
            "impact":      "High",
        })

    worst_regime = next((r for r in regime_recs if r.get("win_rate") is not None and r["win_rate"] < 40 and r["trades"] >= 5), None)
    if worst_regime:
        actions.append({
            "type":      "regime_filter",
            "parameter": f"Block regime: {worst_regime['regime']}",
            "current":   "allowed",
            "suggested": "block or raise min score",
            "confidence": "Medium",
            "reason":    f"Win rate {worst_regime['win_rate']}% in {worst_regime['regime']} regime",
            "impact":    "Medium",
        })

    if risk_mode_rec and risk_mode_rec != current_risk_mode:
        actions.append({
            "type":      "risk_mode",
            "parameter": "Adaptive risk mode",
            "current":   current_risk_mode,
            "suggested": risk_mode_rec,
            "confidence": "Medium",
            "reason":    f"Recent win rate: {recent_win_rate}%",
            "impact":    "Medium",
        })

    # ── 7. Overall optimization score ─────────────────────────────────────────
    opt_readiness = min(100, len(recent) * 3)  # needs ~33 trades for full confidence
    opt_status    = (
        "Ready for optimization"     if opt_readiness >= 80 else
        "Accumulating data"          if opt_readiness >= 40 else
        "Insufficient data"
    )

    result = {
        "updated_at":         now.isoformat(),
        "data_points":        len(recent),
        "optimization_score": opt_readiness,
        "optimization_status": opt_status,
        "recent_win_rate":    recent_win_rate,

        "score_threshold": {
            "current":    40,
            "optimal":    optimal_threshold,
            "confidence": threshold_confidence,
            "avg_win_score":  avg_win_score,
            "avg_loss_score": avg_loss_score,
            "separation": score_separation,
        },

        "regime_analysis":   regime_recs,
        "session_analysis":  session_recs,
        "volatility_analysis": vol_analysis,

        "risk_mode": {
            "current":   current_risk_mode,
            "suggested": risk_mode_rec,
            "lot_multiplier": current_lot_mult,
            "sl_multiplier":  current_sl_mult,
        },

        "suggested_actions": actions,
    }

    _write_json(STATE_FILE, result)
    return result


def _regime_verdict(regime: str, wr: float | None, n: int) -> str:
    if n < 3:          return "Insufficient data"
    if wr is None:     return "No data"
    if wr >= 60:       return "Favourable — keep enabled"
    if wr >= 45:       return "Neutral — monitor"
    if wr >= 35:       return "Weak — consider raising min score"
    return "Avoid — block or require higher score"


def _session_verdict(wr: float | None, n: int) -> str:
    if n < 3:      return "Insufficient data"
    if wr is None: return "No data"
    if wr >= 60:   return "Optimal session"
    if wr >= 45:   return "Acceptable"
    return "Underperforming session"


def _recommend_risk_mode(win_rate: float | None, risk_adv: dict) -> str | None:
    if win_rate is None:   return None
    safe_mode = risk_adv.get("safe_mode", False)
    if safe_mode:          return "Conservative"
    if win_rate >= 60:     return "Normal"
    if win_rate >= 45:     return "Conservative"
    return "Defensive"


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_optimization()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Optimization:    {data['optimization_status']} ({data['optimization_score']}/100)")
        print(f"Data points:     {data['data_points']}")
        print(f"Recent WR:       {data['recent_win_rate']}%")
        print(f"Score threshold: current=40  optimal={data['score_threshold']['optimal']}")
        print(f"\nSuggested actions: {len(data['suggested_actions'])}")
        for a in data["suggested_actions"]:
            print(f"  [{a['impact']}] {a['parameter']}: {a['current']} → {a['suggested']}")
