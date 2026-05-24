"""
trade_quality.py
────────────────
Trade Quality Analytics — classifies closed trades as:
  High Quality    — score ≥70, good conditions
  Medium Quality  — score 40-69, acceptable conditions
  Low Quality     — score <40, poor conditions
  Avoidable Loss  — loss trade that should have been blocked by filters

State file: trades/trade_quality.json
Run:        python3 trade_quality.py [--json]
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta

TRADES_DIR = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE = os.path.join(TRADES_DIR, "trade_quality.json")
PAPER_FILE = os.path.join(TRADES_DIR, "paper_trades.json")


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


def _classify_trade(t: dict) -> str:
    """Classify a single trade into a quality category."""
    s = _score(t)
    is_win = _is_win(t)

    if s is None:
        return "unscored"

    if s >= 70:
        if is_win:
            return "high_quality"
        else:
            return "avoidable_loss" if s >= 65 else "high_quality_loss"
    elif s >= 40:
        return "medium_quality"
    else:
        return "low_quality"


def _avoidable_loss(t: dict) -> bool:
    """True if a loss trade had sufficient score to be expected to win."""
    s = _score(t)
    return not _is_win(t) and s is not None and s >= 65


def compute_trade_quality() -> dict:
    now    = datetime.now(timezone.utc)
    paper  = _read_json(PAPER_FILE)
    closed = paper.get("closed_trades", [])

    # ── Classify all trades ───────────────────────────────────────────────────
    categories: dict[str, list] = {
        "high_quality":      [],
        "medium_quality":    [],
        "low_quality":       [],
        "avoidable_loss":    [],
        "high_quality_loss": [],
        "unscored":          [],
    }

    for t in closed:
        cat = _classify_trade(t)
        categories[cat].append(t)

    # ── Summary stats per category ────────────────────────────────────────────
    def _summary(trades: list) -> dict:
        n     = len(trades)
        wins  = sum(1 for t in trades if _is_win(t))
        total_pnl = sum(_pnl(t) for t in trades)
        wr    = round(wins / n * 100, 1) if n else None
        avg_s = None
        scored = [_score(t) for t in trades if _score(t) is not None]
        if scored:
            avg_s = round(sum(scored) / len(scored), 1)
        return {
            "count":    n,
            "wins":     wins,
            "losses":   n - wins,
            "win_rate": wr,
            "pnl_usd":  round(total_pnl, 2),
            "avg_score": avg_s,
        }

    distribution = {cat: _summary(trades) for cat, trades in categories.items()}

    # ── Quality score over time (last 30 trades) ──────────────────────────────
    recent = closed[-30:] if len(closed) > 30 else closed
    quality_trend: list[dict] = []
    for t in recent:
        s  = _score(t)
        ct = t.get("close_time") or t.get("closed_at") or ""
        quality_trend.append({
            "date":       ct[:10] if ct else "unknown",
            "score":      s,
            "category":   _classify_trade(t),
            "is_win":     _is_win(t),
            "pnl_usd":    _pnl(t),
            "strategy":   t.get("strategy", "unknown"),
        })

    # ── Avoidable losses detail ───────────────────────────────────────────────
    avoidable = [
        {
            "date":     (t.get("close_time") or t.get("closed_at") or "")[:10],
            "score":    _score(t),
            "pnl_usd":  _pnl(t),
            "strategy": t.get("strategy", "unknown"),
            "signal":   t.get("signal") or t.get("direction", "unknown"),
        }
        for t in categories["avoidable_loss"][-10:]  # last 10
    ]

    # ── Aggregate quality index (0-100) ──────────────────────────────────────
    total = len(closed)
    if total == 0:
        quality_index = None
    else:
        high_w = distribution["high_quality"]["count"] * 1.0
        med_w  = distribution["medium_quality"]["count"] * 0.6
        low_w  = distribution["low_quality"]["count"] * 0.2
        qual_w = high_w + med_w + low_w
        penalty = distribution["avoidable_loss"]["count"] * 0.5
        quality_index = round(min(100, max(0, (qual_w / total * 100) - penalty)), 1)

    # ── Strategy quality breakdown ────────────────────────────────────────────
    by_strategy: dict[str, dict] = {}
    for t in closed:
        strat = t.get("strategy", "unknown")
        if strat not in by_strategy:
            by_strategy[strat] = {"trades": 0, "high": 0, "medium": 0, "low": 0, "avoidable": 0}
        by_strategy[strat]["trades"] += 1
        cat = _classify_trade(t)
        if cat == "high_quality":                       by_strategy[strat]["high"]      += 1
        elif cat in ("medium_quality",):                by_strategy[strat]["medium"]    += 1
        elif cat in ("low_quality",):                   by_strategy[strat]["low"]       += 1
        elif cat in ("avoidable_loss", "high_quality_loss"): by_strategy[strat]["avoidable"] += 1

    result = {
        "updated_at":     now.isoformat(),
        "total_trades":   total,
        "quality_index":  quality_index,
        "distribution":   distribution,
        "by_strategy":    by_strategy,
        "avoidable_losses_detail": avoidable,
        "quality_trend":  quality_trend[-20:],  # last 20 for chart
    }

    _write_json(STATE_FILE, result)
    return result


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_trade_quality()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Total trades:  {data['total_trades']}")
        print(f"Quality index: {data['quality_index']}/100")
        print("\nDistribution:")
        for cat, stats in data["distribution"].items():
            if stats["count"] > 0:
                print(f"  {cat:22s}  {stats['count']:3} trades  WR {stats.get('win_rate') or '--'}%  ${stats['pnl_usd']:+.2f}")
