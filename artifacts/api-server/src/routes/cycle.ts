import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import readline from "readline";

const router: IRouter = Router();
const BOT_DIR = path.resolve(process.cwd(), "../../python-app");

function readJson(file: string): Record<string, unknown> {
  try { return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>; }
  catch { return {}; }
}

function safeReadLines(file: string, tail: number): string[] {
  if (!fs.existsSync(file)) return [];
  try {
    const content = fs.readFileSync(file, "utf-8");
    const lines = content.trim().split("\n").filter(Boolean);
    return lines.slice(-tail);
  } catch { return []; }
}

function parseJsonLines(lines: string[]): Record<string, unknown>[] {
  const results: Record<string, unknown>[] = [];
  for (const line of lines) {
    try { results.push(JSON.parse(line) as Record<string, unknown>); }
    catch { /* skip malformed lines */ }
  }
  return results;
}

// ── GET /cycle-log/last-decision ──────────────────────────────────────────────
// Returns the most recent cycle snapshot from trades/last_cycle.json.
// This is the primary feed for the dashboard's live decision panel.
router.get("/cycle-log/last-decision", (_req, res) => {
  const file = path.join(BOT_DIR, "trades", "last_cycle.json");
  const data = readJson(file);
  if (!Object.keys(data).length) {
    return res.json({ available: false });
  }
  return res.json({ available: true, ...data });
});

// ── GET /cycle-log/recent ─────────────────────────────────────────────────────
// Returns the last N cycle records from today's JSONL log.
// Query: ?n=50  (default 50, max 200)
router.get("/cycle-log/recent", (req, res) => {
  const n = Math.min(parseInt(String(req.query["n"] ?? "50"), 10) || 50, 200);
  const today = new Date().toISOString().slice(0, 10);
  const file = path.join(BOT_DIR, "logs", "cycles", `${today}.jsonl`);
  const lines = safeReadLines(file, n);
  const records = parseJsonLines(lines).reverse();
  return res.json({ count: records.length, cycles: records });
});

// ── GET /cycle-log/stats ──────────────────────────────────────────────────────
// Returns today's action summary (count by action type).
router.get("/cycle-log/stats", (_req, res) => {
  const today = new Date().toISOString().slice(0, 10);
  const file = path.join(BOT_DIR, "logs", "cycles", `${today}.jsonl`);
  const lines = safeReadLines(file, 500);
  const records = parseJsonLines(lines);

  const byAction: Record<string, number> = {};
  let total = 0;
  let trades = 0;
  let blocked = 0;
  let noSignal = 0;
  let lastTs: string | null = null;
  let lastSignal: string | null = null;
  let lastScore: number | null = null;
  let lastRejection: string | null = null;

  for (const r of records) {
    const action = String(r["action"] ?? "UNKNOWN");
    byAction[action] = (byAction[action] ?? 0) + 1;
    total++;
    if (action === "TRADE_OPENED") trades++;
    if (action.startsWith("SKIPPED_") && action !== "SKIPPED_SESSION") blocked++;
    if (action === "SKIPPED_NO_SIGNAL") noSignal++;
    lastTs = String(r["ts"] ?? lastTs ?? "");
    lastSignal = String(r["signal"] ?? lastSignal ?? "");
    if (r["setup_score"] != null) lastScore = r["setup_score"] as number;
    if (r["rejection_reason"] != null) lastRejection = String(r["rejection_reason"]);
  }

  return res.json({
    date: today,
    total_cycles: total,
    trade_opened: trades,
    blocked: blocked,
    no_signal: noSignal,
    by_action: byAction,
    last_ts: lastTs,
    last_signal: lastSignal,
    last_score: lastScore,
    last_rejection: lastRejection,
  });
});

// ── GET /cycle-log/events ─────────────────────────────────────────────────────
// Returns today's runtime events from logs/events/YYYY-MM-DD.jsonl.
// Falls back to trades/activity_log.json (rolling ring-buffer).
router.get("/cycle-log/events", (req, res) => {
  const n = Math.min(parseInt(String(req.query["n"] ?? "100"), 10) || 100, 500);
  const today = new Date().toISOString().slice(0, 10);
  const dailyFile = path.join(BOT_DIR, "logs", "events", `${today}.jsonl`);
  const fallbackFile = path.join(BOT_DIR, "trades", "activity_log.json");

  let events: Record<string, unknown>[] = [];

  if (fs.existsSync(dailyFile)) {
    const lines = safeReadLines(dailyFile, n);
    events = parseJsonLines(lines).reverse();
  } else if (fs.existsSync(fallbackFile)) {
    try {
      const all = JSON.parse(fs.readFileSync(fallbackFile, "utf-8")) as Record<string, unknown>[];
      events = all.slice(-n).reverse();
    } catch { /* ignore */ }
  }

  return res.json({ count: events.length, events });
});

// ── GET /cycle-log/shadow-stats ───────────────────────────────────────────────
// Returns shadow analysis stats (virtual win/loss, missed wins/losses).
router.get("/cycle-log/shadow-stats", (_req, res) => {
  const statsFile = path.join(BOT_DIR, "analytics", "shadow_stats.json");
  const activeFile = path.join(BOT_DIR, "analytics", "shadow_active.json");
  const stats = readJson(statsFile);
  let activeCount = 0;
  try {
    const active = JSON.parse(fs.readFileSync(activeFile, "utf-8")) as unknown[];
    activeCount = active.length;
  } catch { /* ignore */ }
  return res.json({ ...stats, virtual_open: activeCount, available: Object.keys(stats).length > 0 });
});

export default router;
