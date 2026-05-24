import { Router, type IRouter } from "express";
import fs from "fs";
import os from "os";
import path from "path";
import { execFile } from "child_process";
import { promisify } from "util";

const router: IRouter = Router();
const execFileAsync    = promisify(execFile);

const BOT_DIR     = path.resolve(process.cwd(), "../../python-app");
const STATUS_FILE = path.join(BOT_DIR, "trades/mt5_status.json");
const BRIDGE_FILE = path.join(BOT_DIR, "trades/mt5_bridge.json");

function readJson(file: string): Record<string, unknown> {
  try { return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>; }
  catch { return {}; }
}

function isLinux(): boolean {
  return os.platform() !== "win32";
}

function defaultStatus(): Record<string, unknown> {
  const platform = os.type();
  if (isLinux()) {
    return {
      available:        true,
      initialized:      true,
      connected:        false,
      account_detected: false,
      symbol_detected:  false,
      mode:             "external_windows",
      reason:           "External MT5 (Windows bridge) — click Run Diagnostics to sync",
      detail:           "",
      limitation:       "",
      account:          null,
      symbol_info:      null,
      response_ms:      null,
      checked_at:       null,
      platform,
      steps:            [],
    };
  }
  return {
    available:        false,
    initialized:      false,
    connected:        false,
    account_detected: false,
    symbol_detected:  false,
    mode:             "unknown",
    reason:           "Not yet checked — click 'Run Diagnostics' to test MT5 connectivity.",
    detail:           "",
    limitation:       "",
    account:          null,
    symbol_info:      null,
    response_ms:      null,
    checked_at:       null,
    platform,
    steps:            [],
  };
}

/**
 * Return the best available status:
 * 1. mt5_bridge.json  — written by Windows bot via POST /api/mt5/bridge
 *                       (never overwritten by Linux diagnostics)
 * 2. mt5_status.json  — written by Linux diagnostics script
 * 3. defaultStatus()  — fallback when neither file exists
 */
function getBestStatus(): Record<string, unknown> {
  if (fs.existsSync(BRIDGE_FILE)) {
    const bridge = readJson(BRIDGE_FILE);
    if (bridge.account && Object.keys(bridge).length > 0) {
      return bridge;
    }
  }
  if (fs.existsSync(STATUS_FILE)) {
    const data = readJson(STATUS_FILE);
    if (Object.keys(data).length > 0) return data;
  }
  return defaultStatus();
}

// ── GET /api/mt5/status ───────────────────────────────────────────────────────
router.get("/mt5/status", (_req, res) => {
  res.json(getBestStatus());
});

// ── POST /api/mt5/bridge ──────────────────────────────────────────────────────
// Windows bot calls this endpoint to push its live MT5 status.
// Accepts either:
//   { status: { ...mt5Status } }   — wrapped
//   { ...mt5Status }               — direct object
//
// The pushed data is saved to mt5_bridge.json which GET /api/mt5/status
// prefers over the Linux-diagnostics mt5_status.json.  This keeps the two
// data streams separate so a Linux "Run Diagnostics" never wipes Windows data.
router.post("/mt5/bridge", (req, res) => {
  const body = req.body as Record<string, unknown>;
  const raw  = (body.status ?? body) as Record<string, unknown>;

  if (!raw || typeof raw !== "object") {
    res.status(400).json({ error: "Invalid body — expected MT5 status object" });
    return;
  }

  // Normalize mode: a Windows "demo_live" result becomes "external_windows"
  // so the dashboard recognises it as a bridge result.
  const mode = raw.mode === "demo_live" ? "external_windows" : (raw.mode ?? "external_windows");

  const bridgeData: Record<string, unknown> = {
    ...raw,
    mode,
    pushed_at: new Date().toISOString(),
  };

  try {
    fs.mkdirSync(path.dirname(BRIDGE_FILE), { recursive: true });
    fs.writeFileSync(BRIDGE_FILE, JSON.stringify(bridgeData, null, 2));
    res.json({ success: true, result: bridgeData });
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
});

// ── POST /api/mt5/check ───────────────────────────────────────────────────────
router.post("/mt5/check", async (_req, res) => {
  try {
    const { stdout, stderr } = await execFileAsync(
      "python3",
      ["mt5_diagnostics.py"],
      {
        cwd:     BOT_DIR,
        timeout: 25_000,
        env:     { ...process.env },
      }
    );

    let result: Record<string, unknown>;
    try {
      result = JSON.parse(stdout.trim()) as Record<string, unknown>;
    } catch {
      result = {
        ...defaultStatus(),
        available: false,
        reason:    "Diagnostics script returned non-JSON output",
        detail:    stdout.slice(0, 500) + (stderr ? `\n${stderr.slice(0, 200)}` : ""),
        checked_at: new Date().toISOString(),
      };
    }

    try {
      fs.mkdirSync(path.dirname(STATUS_FILE), { recursive: true });
      fs.writeFileSync(STATUS_FILE, JSON.stringify(result, null, 2));
    } catch { /* non-fatal */ }

    res.json({ success: true, result });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    const timedOut = msg.includes("ETIMEDOUT") || msg.includes("timed out");
    const onLinux  = isLinux();

    const result: Record<string, unknown> = {
      ...defaultStatus(),
      available:  onLinux ? true : false,
      mode:       onLinux ? "external_windows" : "unavailable",
      reason:     timedOut
        ? (onLinux
            ? "External MT5 (Windows bridge) — diagnostics timed out waiting for Windows bot"
            : "Diagnostics timed out (25 s) — MT5 terminal may be unreachable")
        : (onLinux
            ? "External MT5 (Windows bridge) — MetaTrader5 package is Windows-only on this server"
            : "Diagnostics script failed to run"),
      detail:     msg,
      limitation: onLinux
        ? ""
        : "On Linux/Replit the MetaTrader5 package is unavailable (Windows-only). Paper trading continues normally.",
      checked_at: new Date().toISOString(),
    };

    try {
      fs.mkdirSync(path.dirname(STATUS_FILE), { recursive: true });
      fs.writeFileSync(STATUS_FILE, JSON.stringify(result, null, 2));
    } catch { /* non-fatal */ }

    res.json({ success: onLinux, result });
  }
});

export default router;
