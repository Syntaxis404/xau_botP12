import { Router, type IRouter } from "express";
import { execFile } from "child_process";
import { promisify } from "util";
import fs from "fs";
import path from "path";

const router: IRouter   = Router();
const execFileAsync     = promisify(execFile);
const BOT_DIR           = path.resolve(process.cwd(), "../../python-app");
const BACKTEST_FILE     = path.join(BOT_DIR, "trades", "backtest_result.json");

// ── Analytics cache (60 s TTL) ────────────────────────────────────────────────

let _analyticsCache: { data: unknown; ts: number } | null = null;
const ANALYTICS_TTL_MS = 60_000;

function readJson(file: string): Record<string, unknown> {
  try { return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>; }
  catch { return {}; }
}

// ── GET /api/analytics ────────────────────────────────────────────────────────
router.get("/analytics", async (_req, res) => {
  if (_analyticsCache && Date.now() - _analyticsCache.ts < ANALYTICS_TTL_MS) {
    return res.json(_analyticsCache.data);
  }

  try {
    const { stdout } = await execFileAsync(
      "python3", ["analytics.py", "--json"],
      { cwd: BOT_DIR, timeout: 20_000 }
    );
    const data = JSON.parse(stdout.trim()) as unknown;
    _analyticsCache = { data, ts: Date.now() };
    return res.json(data);
  } catch (err: unknown) {
    if (_analyticsCache) {
      return res.json({ ..._analyticsCache.data as object, _stale: true });
    }
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(503).json({ error: "Analytics unavailable", detail: msg });
  }
});

// ── GET /api/analytics/backtest ───────────────────────────────────────────────
router.get("/analytics/backtest", (_req, res) => {
  if (!fs.existsSync(BACKTEST_FILE)) {
    return res.json({
      status:  "idle",
      message: "No backtest run yet. POST /api/analytics/backtest to start one.",
      result:  null,
    });
  }
  return res.json(readJson(BACKTEST_FILE));
});

// ── POST /api/analytics/backtest ──────────────────────────────────────────────
// Body (all optional):
//   { interval, period, rsi_oversold, rsi_overbought, sl_mult, tp_mult, ema_fast, ema_slow }
router.post("/analytics/backtest", (req, res) => {
  const body = (req.body ?? {}) as Record<string, unknown>;

  const params: Record<string, unknown> = {};
  const numKeys = ["rsi_oversold", "rsi_overbought", "sl_mult", "tp_mult", "ema_fast", "ema_slow"];
  for (const k of numKeys) {
    const v = Number(body[k]);
    if (body[k] !== undefined && !isNaN(v)) params[k] = v;
  }
  const interval = typeof body.interval === "string" ? body.interval : "1h";
  const period   = typeof body.period   === "string" ? body.period   : "6mo";

  const allParams = JSON.stringify({ interval, period, ...params });

  // Mark as running on disk immediately
  try {
    fs.mkdirSync(path.dirname(BACKTEST_FILE), { recursive: true });
    fs.writeFileSync(BACKTEST_FILE, JSON.stringify({
      status: "running",
      started_at: new Date().toISOString(),
      result: null,
    }, null, 2));
  } catch { /* non-fatal */ }

  // Fire-and-forget the Python runner
  execFile(
    "python3",
    ["backtest_api.py", "--params", allParams, "--out", "trades/backtest_result.json"],
    { cwd: BOT_DIR, timeout: 120_000 },
    (err) => {
      if (err) {
        try {
          fs.writeFileSync(BACKTEST_FILE, JSON.stringify({
            status:       "error",
            error:        err.message,
            completed_at: new Date().toISOString(),
            result:       null,
          }, null, 2));
        } catch { /* ignore */ }
      }
      // Invalidate analytics cache so next GET picks up backtest data
      _analyticsCache = null;
    }
  );

  return res.json({
    success: true,
    message: "Backtest started. Poll GET /api/analytics/backtest for results.",
    params:  { interval, period, ...params },
  });
});

export default router;
