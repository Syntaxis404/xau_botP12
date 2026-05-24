import { Router, type IRouter } from "express";
import { execFile } from "child_process";
import { promisify } from "util";
import fs from "fs";
import path from "path";

const router: IRouter = Router();
const execFileAsync   = promisify(execFile);
const BOT_DIR         = path.resolve(process.cwd(), "../../python-app");

function readJson(file: string): Record<string, unknown> {
  try { return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>; }
  catch { return {}; }
}

type Cache = { data: unknown; ts: number } | null;
const TTL = 30_000;

function freshOrCache(cache: Cache, ttl = TTL): unknown | null {
  if (cache && Date.now() - cache.ts < ttl) return cache.data;
  return null;
}

// ── Caches ────────────────────────────────────────────────────────────────────
let _fwdCache: Cache       = null;
let _calCache: Cache       = null;
let _qualCache: Cache      = null;
let _overtCache: Cache     = null;
let _optCache: Cache       = null;
let _execCache: Cache      = null;

async function runPython(script: string, ttlMs = TTL): Promise<{ cache: Cache; fresh: unknown | null }> {
  return { cache: null, fresh: null }; // used inline below
}

// ── Helper: run Python script and cache result ────────────────────────────────
async function fetchPython(
  script: string,
  cacheRef: { value: Cache },
  ttlMs: number = TTL,
): Promise<unknown> {
  const cached = freshOrCache(cacheRef.value, ttlMs);
  if (cached !== null) return cached;

  try {
    const { stdout } = await execFileAsync(
      "python3", [script, "--json"],
      { cwd: BOT_DIR, timeout: 20_000 }
    );
    const data = JSON.parse(stdout.trim());
    cacheRef.value = { data, ts: Date.now() };
    return data;
  } catch {
    const stateFile = path.join(BOT_DIR, "trades", script.replace(".py", ".json").replace(/^.*\//, ""));
    const fallback = readJson(stateFile);
    if (Object.keys(fallback).length > 0) return { ...fallback, _stale: true };
    throw new Error(`${script} failed and no cached state available`);
  }
}

// ── GET /api/forward-testing ──────────────────────────────────────────────────
const _fwdRef = { value: _fwdCache };
router.get("/forward-testing", async (_req, res) => {
  // Fast path: read state file (updated by the watchdog loop)
  const file = path.join(BOT_DIR, "trades", "forward_testing.json");
  if (fs.existsSync(file)) {
    const data = readJson(file);
    if (Object.keys(data).length > 0) {
      return res.json(data);
    }
  }
  // Fallback: run the script on demand
  try {
    const data = await execFileAsync("python3", ["forward_testing.py", "--json"], {
      cwd: BOT_DIR, timeout: 15_000,
    });
    return res.json(JSON.parse(data.stdout.trim()));
  } catch {
    return res.json({
      mode: "forward_testing",
      phase: "Initializing",
      status: "unknown",
      stability: { score: null, label: "Unknown" },
      signals_7d: { total: 0, buy: 0, sell: 0, no_trade: 0, per_day: 0 },
      execution_7d: { total_trades: 0, wins: 0, losses: 0, win_rate: null, pnl_usd: 0 },
      data_quality: 0,
    });
  }
});

// ── POST /api/forward-testing/refresh ────────────────────────────────────────
router.post("/forward-testing/refresh", async (_req, res) => {
  try {
    const { stdout } = await execFileAsync("python3", ["forward_testing.py", "--json"], {
      cwd: BOT_DIR, timeout: 20_000,
    });
    const data = JSON.parse(stdout.trim());
    return res.json({ success: true, data });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ success: false, error: msg });
  }
});

// ── GET /api/calibration ──────────────────────────────────────────────────────
router.get("/calibration", async (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "ai_calibration.json");
  if (fs.existsSync(file)) {
    const cached = freshOrCache({ data: readJson(file), ts: fs.statSync(file).mtimeMs });
    if (cached) return res.json(cached);
  }
  try {
    const { stdout } = await execFileAsync("python3", ["ai_calibration.py", "--json"], {
      cwd: BOT_DIR, timeout: 25_000,
    });
    return res.json(JSON.parse(stdout.trim()));
  } catch {
    const fallback = readJson(path.join(BOT_DIR, "trades", "ai_calibration.json"));
    if (Object.keys(fallback).length > 0) return res.json({ ...fallback, _stale: true });
    return res.json({
      calibration_status: "No data",
      calibration_confidence: 0,
      data_points: 0,
      overall_accuracy: null,
      score_thresholds: { current_high: 70, current_medium: 40, suggested_min: 40 },
      filter_precision: [],
      strategy_effectiveness: [],
      recommendations: ["Collect more trade data to enable calibration"],
    });
  }
});

// ── POST /api/calibration/run ─────────────────────────────────────────────────
router.post("/calibration/run", (_req, res) => {
  execFile("python3", ["ai_calibration.py", "--json"], { cwd: BOT_DIR, timeout: 30_000 }, (err, stdout) => {
    if (err) return;
    try {
      const file = path.join(BOT_DIR, "trades", "ai_calibration.json");
      fs.writeFileSync(file, stdout.trim());
    } catch { /* non-fatal */ }
  });
  return res.json({ success: true, message: "Calibration started in background" });
});

// ── GET /api/trade-quality ────────────────────────────────────────────────────
router.get("/trade-quality", async (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "trade_quality.json");
  if (fs.existsSync(file)) {
    const data = readJson(file);
    if (Object.keys(data).length > 0) return res.json(data);
  }
  try {
    const { stdout } = await execFileAsync("python3", ["trade_quality.py", "--json"], {
      cwd: BOT_DIR, timeout: 20_000,
    });
    return res.json(JSON.parse(stdout.trim()));
  } catch {
    return res.json({
      total_trades: 0,
      quality_index: null,
      distribution: {},
      by_strategy: {},
      avoidable_losses_detail: [],
      quality_trend: [],
    });
  }
});

// ── GET /api/overtrading ──────────────────────────────────────────────────────
router.get("/overtrading", async (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "overtrading.json");
  if (fs.existsSync(file)) {
    const data = readJson(file);
    if (Object.keys(data).length > 0) return res.json(data);
  }
  try {
    const { stdout } = await execFileAsync("python3", ["overtrading_detector.py", "--json"], {
      cwd: BOT_DIR, timeout: 20_000,
    });
    return res.json(JSON.parse(stdout.trim()));
  } catch {
    return res.json({
      risk_score: 0,
      risk_label: "Low",
      excess_operations: { event_count: 0, events: [] },
      unnecessary_entries: { count: 0, recent: [] },
      repetitive_signals: { count: 0, recent: [] },
      bad_conditions: { count: 0, recent: [] },
      frequency: { avg_daily_trades: 0, max_daily_trades: 0, overtraded_days: 0 },
    });
  }
});

// ── GET /api/optimization ─────────────────────────────────────────────────────
router.get("/optimization", async (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "adaptive_optimization.json");
  if (fs.existsSync(file)) {
    const data = readJson(file);
    if (Object.keys(data).length > 0) return res.json(data);
  }
  try {
    const { stdout } = await execFileAsync("python3", ["adaptive_optimizer.py", "--json"], {
      cwd: BOT_DIR, timeout: 25_000,
    });
    return res.json(JSON.parse(stdout.trim()));
  } catch {
    return res.json({
      optimization_status: "Insufficient data",
      optimization_score: 0,
      data_points: 0,
      score_threshold: { current: 40, optimal: 40 },
      regime_analysis: [],
      session_analysis: [],
      suggested_actions: [],
    });
  }
});

// ── POST /api/optimization/run ────────────────────────────────────────────────
router.post("/optimization/run", (_req, res) => {
  execFile("python3", ["adaptive_optimizer.py", "--json"], { cwd: BOT_DIR, timeout: 30_000 }, () => {});
  return res.json({ success: true, message: "Optimization started in background" });
});

// ── GET /api/execution ────────────────────────────────────────────────────────
router.get("/execution", async (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "execution_analytics.json");
  if (fs.existsSync(file)) {
    const data = readJson(file);
    if (Object.keys(data).length > 0) return res.json(data);
  }
  try {
    const { stdout } = await execFileAsync("python3", ["execution_analytics.py", "--json"], {
      cwd: BOT_DIR, timeout: 20_000,
    });
    return res.json(JSON.parse(stdout.trim()));
  } catch {
    return res.json({
      quality_score: null,
      quality_label: "No data",
      total_trades: 0,
      latency: { avg_holding_min: null, min_holding_min: null, max_holding_min: null },
      slippage: { avg_pct_of_atr: null, quality: "No data", data_points: 0 },
      spread: { current_pts: null, avg_pts: null, cost_pct: null, quality: "No data" },
      execution_decisions: { total: 0, approved: 0, blocked: 0, block_rate: null },
      holding_analysis: [],
    });
  }
});

export default router;
