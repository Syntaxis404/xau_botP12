import { Router } from "express";
import fs from "fs";
import path from "path";

const router = Router();

const ADAPTIVE_STATE_FILE = path.resolve(
  __dirname,
  "../../../../python-app/trades/adaptive_state.json",
);

function readJson(filePath: string): unknown | null {
  try {
    if (!fs.existsSync(filePath)) return null;
    const raw = fs.readFileSync(filePath, "utf8");
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

router.get("/adaptive", (req, res) => {
  const data = readJson(ADAPTIVE_STATE_FILE);

  if (!data) {
    return res.json({
      available: false,
      risk_mode: "UNKNOWN",
      lot_multiplier: 1.0,
      sl_multiplier: 1.5,
      tp_multiplier: 2.5,
      dangerous: false,
      danger_reason: null,
      regime: null,
      volatility: null,
      atr_ratio: null,
      consistency: null,
      min_score_required: 40,
      trade_score: null,
      score_gate_passed: null,
      consecutive_losses: null,
      daily_loss_pct: null,
      safe_mode: false,
      updated_at: null,
      _stale: true,
    });
  }

  const state = data as Record<string, unknown>;

  const updatedAt = state["updated_at"] as string | null;
  const isStale =
    updatedAt
      ? Date.now() - new Date(updatedAt).getTime() > 10 * 60 * 1000
      : true;

  return res.json({
    available: true,
    ...state,
    _stale: isStale,
  });
});

export default router;
