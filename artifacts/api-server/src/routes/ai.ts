import { Router } from "express";
import fs from "fs";
import path from "path";

const router = Router();

const AI_STATE_FILE = path.resolve(
  __dirname,
  "../../../../python-app/trades/ai_state.json",
);

const AI_LOG_FILE = path.resolve(
  __dirname,
  "../../../../python-app/logs/ai_decisions.jsonl",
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

function readRecentDecisions(n: number): unknown[] {
  try {
    if (!fs.existsSync(AI_LOG_FILE)) return [];
    const raw = fs.readFileSync(AI_LOG_FILE, "utf8");
    const lines = raw.trim().split("\n").filter(Boolean);
    const recent = lines.slice(-n).reverse();
    return recent.map((line) => {
      try {
        return JSON.parse(line);
      } catch {
        return null;
      }
    }).filter(Boolean);
  } catch {
    return [];
  }
}

const EMPTY_RESPONSE = {
  available: false,
  updated_at: null,
  cycle_count: 0,
  price: null,
  signal: null,
  session: null,
  market: {
    classification: null,
    confidence: null,
    bias: null,
    risk_level: null,
    reasoning: null,
    trade_recommendation: null,
    scores: null,
  },
  trade_filter: {
    signal: null,
    approved: null,
    probability_score: null,
    confidence_enhancement: null,
    rejection_reasons: [],
    risk_warnings: [],
    recommendation: null,
    factors: null,
  },
  anomaly: {
    detected: false,
    type: "normal",
    severity: "none",
    description: null,
    spread_zscore: null,
    atr_zscore: null,
    recommended_action: "continue",
    window_size: 0,
  },
  optimization: {
    available: false,
    message: null,
    trades_analyzed: 0,
    recommendations: [],
  },
  _stale: true,
};

router.get("/ai", (req, res) => {
  const data = readJson(AI_STATE_FILE);

  if (!data) {
    return res.json(EMPTY_RESPONSE);
  }

  const state = data as Record<string, unknown>;

  const updatedAt = state["updated_at"] as string | null;
  const isStale =
    updatedAt
      ? Date.now() - new Date(updatedAt).getTime() > 15 * 60 * 1000
      : true;

  return res.json({
    available: true,
    ...state,
    _stale: isStale,
  });
});

router.get("/ai/decisions", (req, res) => {
  const n = Math.min(50, Math.max(1, Number(req.query["n"] ?? 20)));
  const decisions = readRecentDecisions(n);
  return res.json({ decisions, count: decisions.length });
});

export default router;
