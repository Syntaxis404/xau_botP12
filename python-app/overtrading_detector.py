"""
overtrading_detector.py
───────────────────────
Overtrading Detection — identifies:
  - Excess operations (too many trades in short windows)
  - Unnecessary entries (low-score trades that shouldn't have been opened)
  - Repetitive signals (same signal on consecutive candles)
  - Bad condition entries (trading in poor regime/session/volatility)

State file: trades/overtrading.json
Run:        python3 overtrading_detector.py [--json]
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from collections import defaultdict

TRADES_DIR  = os.path.join(os.path.dirname(__file__), "trades")
STATE_FILE  = os.path.join(TRADES_DIR, "overtrading.json")
PAPER_FILE  = os.path.join(TRADES_DIR, "paper_trades.json")
COOLDOWN_F  = os.path.join(TRADES_DIR, "cooldown_state.json")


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


def _open_ts(t: dict) -> datetime | None:
    ots = t.get("open_time") or t.get("opened_at") or ""
    try:
        if "T" in ots:
            return datetime.fromisoformat(ots.replace("Z", "+00:00"))
        return datetime.strptime(ots, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def compute_overtrading() -> dict:
    now    = datetime.now(timezone.utc)
    paper  = _read_json(PAPER_FILE)
    cooldown = _read_json(COOLDOWN_F)

    all_trades: list[dict] = (
        paper.get("open_trades", []) + paper.get("closed_trades", [])
    )

    # Sort by open time
    timed_trades = []
    for t in all_trades:
        ts = _open_ts(t)
        if ts:
            timed_trades.append((ts, t))
    timed_trades.sort(key=lambda x: x[0])

    # ── 1. Excess operations detection ───────────────────────────────────────
    # Rolling 1-hour windows
    window_minutes = 60
    overtrading_events: list[dict] = []
    max_per_window   = 5  # matches config.py COOLDOWN_MAX_TRADES_PER_WINDOW

    for i, (ts_i, t_i) in enumerate(timed_trades):
        window_start = ts_i
        window_end   = ts_i + timedelta(minutes=window_minutes)
        count = sum(1 for ts_j, _ in timed_trades if window_start <= ts_j <= window_end)
        if count > max_per_window:
            overtrading_events.append({
                "window_start": ts_i.isoformat(),
                "trades_in_window": count,
                "limit":           max_per_window,
            })

    # Deduplicate nearby events (within 30 min)
    deduped_events: list[dict] = []
    prev_ts: datetime | None = None
    for ev in overtrading_events:
        ev_ts = datetime.fromisoformat(ev["window_start"])
        if prev_ts is None or (ev_ts - prev_ts).total_seconds() > 1800:
            deduped_events.append(ev)
            prev_ts = ev_ts

    # ── 2. Unnecessary entries (low score) ───────────────────────────────────
    low_score_threshold = 40
    unnecessary: list[dict] = []
    for _, t in timed_trades:
        s = _score(t)
        if s is not None and s < low_score_threshold:
            unnecessary.append({
                "open_time": (t.get("open_time") or t.get("opened_at") or "")[:16],
                "score":     s,
                "signal":    t.get("signal") or t.get("direction", "?"),
                "strategy":  t.get("strategy", "unknown"),
                "outcome":   t.get("outcome") or t.get("result", "open"),
            })

    # ── 3. Repetitive signals (same direction within 30 min) ─────────────────
    repetitive: list[dict] = []
    for i in range(1, len(timed_trades)):
        ts_prev, t_prev = timed_trades[i - 1]
        ts_curr, t_curr = timed_trades[i]
        gap_min = (ts_curr - ts_prev).total_seconds() / 60
        dir_prev = t_prev.get("signal") or t_prev.get("direction", "")
        dir_curr = t_curr.get("signal") or t_curr.get("direction", "")
        if gap_min <= 30 and dir_prev and dir_curr and dir_prev == dir_curr:
            repetitive.append({
                "time":      ts_curr.isoformat(),
                "signal":    dir_curr,
                "gap_min":   round(gap_min, 1),
                "strategy1": t_prev.get("strategy", "?"),
                "strategy2": t_curr.get("strategy", "?"),
            })

    # ── 4. Bad condition entries ──────────────────────────────────────────────
    BAD_REGIMES   = {"Ranging", "Unknown"}
    BAD_VOL       = {"High"}
    bad_condition: list[dict] = []
    for _, t in timed_trades:
        reasons: list[str] = []
        regime = t.get("regime", "")
        vol    = t.get("volatility", "")
        sess   = t.get("session", "")
        s      = _score(t)

        if regime in BAD_REGIMES:
            reasons.append(f"poor regime: {regime}")
        if vol in BAD_VOL:
            reasons.append(f"extreme volatility: {vol}")
        if s is not None and s < 40:
            reasons.append(f"low score: {s}")

        if reasons:
            bad_condition.append({
                "open_time": (t.get("open_time") or t.get("opened_at") or "")[:16],
                "reasons":   reasons,
                "signal":    t.get("signal") or t.get("direction", "?"),
                "outcome":   t.get("outcome") or t.get("result", "open"),
                "pnl_usd":   float(t.get("pnl_usd") or 0),
            })

    # ── 5. Frequency analysis (trades per day) ────────────────────────────────
    trades_per_day: dict[str, int] = defaultdict(int)
    for ts, _ in timed_trades:
        day = ts.strftime("%Y-%m-%d")
        trades_per_day[day] += 1

    daily_counts = list(trades_per_day.values())
    avg_daily    = round(sum(daily_counts) / len(daily_counts), 1) if daily_counts else 0.0
    max_daily    = max(daily_counts) if daily_counts else 0
    overtraded_days = sum(1 for c in daily_counts if c > max_per_window)

    # ── 6. Overall overtrading risk score (0=low, 100=high) ──────────────────
    risk_score = 0
    if len(deduped_events) > 0:  risk_score += min(40, len(deduped_events) * 10)
    if len(unnecessary) > 0:     risk_score += min(25, len(unnecessary) * 5)
    if len(repetitive) > 0:      risk_score += min(20, len(repetitive) * 5)
    if len(bad_condition) > 3:   risk_score += min(15, (len(bad_condition) - 3) * 3)
    risk_score = min(100, risk_score)

    risk_label = (
        "Critical" if risk_score >= 70 else
        "High"     if risk_score >= 50 else
        "Moderate" if risk_score >= 25 else
        "Low"
    )

    result = {
        "updated_at":    now.isoformat(),
        "risk_score":    risk_score,
        "risk_label":    risk_label,

        "excess_operations": {
            "event_count":      len(deduped_events),
            "events":           deduped_events[-5:],  # last 5
            "window_minutes":   window_minutes,
            "max_per_window":   max_per_window,
        },

        "unnecessary_entries": {
            "count":            len(unnecessary),
            "threshold":        low_score_threshold,
            "recent":           unnecessary[-10:],
        },

        "repetitive_signals": {
            "count":            len(repetitive),
            "recent":           repetitive[-5:],
        },

        "bad_conditions": {
            "count":            len(bad_condition),
            "recent":           bad_condition[-10:],
        },

        "frequency": {
            "avg_daily_trades":  avg_daily,
            "max_daily_trades":  max_daily,
            "overtraded_days":   overtraded_days,
            "total_days":        len(trades_per_day),
        },

        "cooldown_active":   cooldown.get("active", False),
        "cooldown_reason":   cooldown.get("reason"),
    }

    _write_json(STATE_FILE, result)
    return result


def load_state() -> dict:
    return _read_json(STATE_FILE)


if __name__ == "__main__":
    data = compute_overtrading()
    if "--json" in sys.argv:
        print(json.dumps(data, default=str))
    else:
        print(f"Overtrading risk:    {data['risk_label']} ({data['risk_score']}/100)")
        print(f"Excess op events:    {data['excess_operations']['event_count']}")
        print(f"Unnecessary entries: {data['unnecessary_entries']['count']}")
        print(f"Repetitive signals:  {data['repetitive_signals']['count']}")
        print(f"Bad condition trades:{data['bad_conditions']['count']}")
        print(f"Avg trades/day:      {data['frequency']['avg_daily_trades']}")
