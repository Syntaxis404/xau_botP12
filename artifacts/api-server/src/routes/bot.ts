import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import { execFile, spawn } from "child_process";
import { promisify } from "util";
import type { ChildProcess } from "child_process";
import { appendEvent } from "../lib/activityLog.js";

const router: IRouter = Router();
const execFileAsync = promisify(execFile);

const BOT_DIR = path.resolve(process.cwd(), "../../python-app");

// ── File I/O helpers ───────────────────────────────────────────────────────────

function readJson(file: string): Record<string, unknown> {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

/** Atomic write: tmp file then rename — prevents partial reads during writes. */
function writeJsonAtomic(file: string, data: unknown): void {
  const tmp = file + ".tmp";
  try {
    fs.writeFileSync(tmp, JSON.stringify(data, null, 2));
    fs.renameSync(tmp, file);
  } catch {
    // Fallback to direct write if rename fails (cross-device)
    try { fs.writeFileSync(file, JSON.stringify(data, null, 2)); } catch { /* ignore */ }
    try { fs.unlinkSync(tmp); } catch { /* ignore */ }
  }
}

/** Legacy alias for callers that don't need atomic guarantee. */
function writeJson(file: string, data: unknown): void {
  writeJsonAtomic(file, data);
}

// ── Process state ─────────────────────────────────────────────────────────────

let _botProcess: ChildProcess | null = null;

/**
 * Timestamp set when we spawn the bot process.
 * During the grace period (90s) isBotRunning() returns true so the
 * dashboard shows "starting" instead of incorrectly flipping to stopped.
 */
let _botStartedAt: number | null = null;
const BOT_GRACE_PERIOD_MS = 90_000;

export function getBotStartedAt(): number | null {
  return _botStartedAt;
}

function isBotRunning(): boolean {
  // Grace period: treat as running while watchdog initialises
  if (_botStartedAt !== null && Date.now() - _botStartedAt < BOT_GRACE_PERIOD_MS) {
    return true;
  }

  if (_botProcess !== null && _botProcess.exitCode === null) {
    return true;
  }

  try {
    const runtimeFile = path.join(BOT_DIR, "trades/runtime_state.json");
    const stat        = fs.statSync(runtimeFile);
    const ageMs       = Date.now() - stat.mtimeMs;
    const state       = readJson(runtimeFile);
    const status      = (state.status as string) ?? "";

    if (status === "stopped")   return false;
    if (status === "starting")  return true;           // explicit starting state
    if (ageMs >= 3 * 60 * 1000) return false;          // no heartbeat in 3 min → dead

    const ctrl = readJson(path.join(BOT_DIR, "trades/bot_control.json"));
    const cmd  = (ctrl.command as string) ?? "running";
    if (cmd === "stop" || cmd === "emergency_stop") return false;

    return status !== "";
  } catch {
    // runtime_state.json doesn't exist — bot has never run
  }
  return false;
}

// ── Minimal default runtime state (written before Python starts) ───────────────
function _defaultRuntimeState(): Record<string, unknown> {
  return {
    status:               "starting",
    start_time:           null,
    start_timestamp:      Date.now() / 1000,
    stop_timestamp:       null,
    restart_count:        0,
    total_crashes:        0,
    last_crash_at:        null,
    last_crash_reason:    null,
    consecutive_failures: 0,
    last_healthy_at:      null,
    last_cycle_at:        null,
    paused_at:            null,
    recovery_events:      [],
    health_checks:        [],
  };
}

/**
 * Patch the status field in runtime_state.json.
 * Creates a minimal default state if the file is missing (first run).
 * Uses atomic write to prevent partial reads.
 */
function _patchRuntimeStatus(status: string): void {
  const runtimeFile = path.join(BOT_DIR, "trades/runtime_state.json");
  try {
    let state = readJson(runtimeFile);

    if (Object.keys(state).length === 0) {
      // File missing or empty — create a minimal default so the dashboard can show state
      state = _defaultRuntimeState();
    }

    state.status = status;

    if (status === "stopped") {
      state.stop_timestamp        = Date.now() / 1000;
      state.consecutive_failures  = 0;
    }
    if (status === "paused") {
      state.paused_at = new Date().toISOString();
    }
    if (status === "starting" || status === "running") {
      state.paused_at = null;
    }

    // Ensure trades directory exists
    fs.mkdirSync(path.join(BOT_DIR, "trades"), { recursive: true });
    writeJsonAtomic(runtimeFile, state);
  } catch { /* non-fatal — Python will overwrite on startup */ }
}

// ── Routes ────────────────────────────────────────────────────────────────────

router.post("/bot/start", (_req, res) => {
  if (isBotRunning()) {
    return res.json({ success: false, message: "Bot is already running" });
  }

  // ── 1. Write "starting" to runtime_state.json immediately.
  //       This ensures the dashboard sees "Starting…" rather than the stale
  //       "stopped" state during the 5–30s before Python writes its own state.
  _patchRuntimeStatus("starting");

  // ── 2. Write bot_control.json
  try {
    const controlFile = path.join(BOT_DIR, "trades/bot_control.json");
    writeJson(controlFile, {
      command:      "running",
      requested_at: new Date().toISOString(),
      source:       "dashboard_start",
    });
  } catch {
    // non-fatal
  }

  // ── 3. Spawn Python watchdog
  _botProcess = spawn("python3", ["watchdog.py"], {
    cwd:      BOT_DIR,
    detached: false,
    stdio:    "ignore",
  });

  _botStartedAt = Date.now();

  _botProcess.on("exit", (code) => {
    _botProcess    = null;
    _botStartedAt  = null;
    // Patch status to stopped if Python exits unexpectedly
    const rfile = path.join(BOT_DIR, "trades/runtime_state.json");
    try {
      const st = readJson(rfile);
      if (st.status === "starting" || st.status === "running" || st.status === "recovering") {
        _patchRuntimeStatus("stopped");
        appendEvent({
          type:     "bot_exit",
          label:    "Bot process exited",
          detail:   `Exit code: ${code ?? "unknown"}`,
          severity: code === 0 ? "info" : "error",
        });
      }
    } catch { /* ignore */ }
  });

  appendEvent({
    type: "bot_start", label: "Bot started",
    detail: "Started via dashboard", severity: "success",
  });

  return res.json({ success: true, message: "Bot starting" });
});

router.get("/bot/control", (_req, res) => {
  const ctrl = readJson(path.join(BOT_DIR, "trades/bot_control.json"));
  res.json(
    Object.keys(ctrl).length > 0
      ? ctrl
      : { command: "running", source: "auto", requested_at: null }
  );
});

router.post("/bot/control", (req, res) => {
  const { command } = req.body as { command: string };
  const valid = ["running", "paused", "stop", "emergency_stop"];

  if (!valid.includes(command)) {
    return res.status(400).json({ error: `Invalid command. Must be one of: ${valid.join(", ")}` });
  }

  const state = {
    command,
    requested_at: new Date().toISOString(),
    source:       "dashboard",
  };

  try {
    writeJson(path.join(BOT_DIR, "trades/bot_control.json"), state);
  } catch {
    return res.status(500).json({ error: "Failed to write control file" });
  }

  const isStop = command === "stop" || command === "emergency_stop";

  if (isStop && _botProcess !== null) {
    try { _botProcess.kill("SIGTERM"); } catch { /* ignore */ }
  }

  if (isStop) {
    try {
      execFile("pkill", ["-f", "watchdog.py"], () => { /* fire-and-forget */ });
    } catch { /* ignore */ }
    // Clear grace period so isBotRunning() won't report true anymore
    _botStartedAt = null;
  }

  if (isStop)                    _patchRuntimeStatus("stopped");
  else if (command === "paused") _patchRuntimeStatus("paused");
  else if (command === "running") _patchRuntimeStatus("running");

  const eventMap: Record<string, { label: string; detail: string; severity: "info" | "success" | "warning" | "error" }> = {
    running:        { label: "Bot resumed",   detail: "Resume command sent from dashboard",      severity: "success" },
    paused:         { label: "Bot paused",    detail: "Pause command sent from dashboard",       severity: "warning" },
    stop:           { label: "Bot stopped",   detail: "Stop command sent from dashboard",        severity: "info"    },
    emergency_stop: { label: "Emergency stop",detail: "Emergency stop triggered from dashboard", severity: "error"   },
  };
  const ev = eventMap[command];
  if (ev) appendEvent({ type: command, ...ev });

  return res.json({ success: true, ...state });
});

// ── Trade / strategy / cooldown / risk routes ─────────────────────────────────

router.get("/trades", (_req, res) => {
  const state  = readJson(path.join(BOT_DIR, "trades/paper_trades.json"));
  const wins   = (state.wins   as number) ?? 0;
  const losses = (state.losses as number) ?? 0;
  const total  = wins + losses;
  res.json({
    open_trades:   state.open_trades   ?? [],
    closed_trades: state.closed_trades ?? [],
    wins,
    losses,
    win_rate:      total > 0 ? Math.round((wins / total) * 1000) / 10 : 0,
    total_pnl:     state.total_pnl     ?? 0,
    total_pnl_usd: state.total_pnl_usd ?? 0,
  });
});

router.get("/strategy", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/strategy_stats.json"));
  res.json(state);
});

router.get("/cooldown", (_req, res) => {
  const state = readJson(path.join(BOT_DIR, "trades/cooldown_state.json"));
  res.json(
    Object.keys(state).length > 0
      ? state
      : { active: false, reason: null, expires_at: null }
  );
});

router.get("/risk", (_req, res) => {
  const base = readJson(path.join(BOT_DIR, "trades/risk_state.json"));
  const adv  = readJson(path.join(BOT_DIR, "trades/risk_advanced.json"));

  const basicAllowed = (() => {
    const b = base as Record<string, unknown>;
    if (!Object.keys(b).length) return true;
    const dailyLoss  = -(b.daily_pnl as number ?? 0);
    const startBal   = (b.starting_balance as number) || 1;
    if (dailyLoss >= startBal * 0.05) return false;
    return true;
  })();

  const advAllowed  = adv.trading_allowed !== undefined ? Boolean(adv.trading_allowed) : basicAllowed;
  const blocked     = !advAllowed || !basicAllowed;
  const blockReason = (adv.block_reason as string | null)
    ?? (blocked ? "Protection limit reached" : null);

  res.json({
    ...base,
    blocked,
    block_reason:                     blockReason,
    safe_mode:                        adv.safe_mode                        ?? false,
    safe_mode_reason:                 adv.safe_mode_reason                 ?? null,
    safe_mode_activated_at:           adv.safe_mode_activated_at           ?? null,
    daily_loss_usd:                   adv.daily_loss_usd                   ?? null,
    daily_loss_limit_usd:             adv.daily_loss_limit_usd             ?? 0,
    daily_loss_limit_pct:             adv.daily_loss_limit_pct             ?? 5,
    consecutive_loss_cooldown_until:  adv.consecutive_loss_cooldown_until  ?? null,
    consecutive_loss_cooldown_active: adv.consecutive_loss_cooldown_active ?? false,
    last_spread:                      adv.last_spread                      ?? null,
    max_spread_points:                adv.max_spread_points                ?? 50,
    spread_blocked:                   adv.spread_blocked                   ?? false,
    session_name:                     adv.session_name                     ?? null,
    session_blocked:                  adv.session_blocked                  ?? false,
    session_block_reason:             adv.session_block_reason             ?? null,
    is_rollover:                      adv.is_rollover                      ?? false,
    adv_updated_at:                   adv.updated_at                       ?? null,
  });
});

router.get("/risk/config", (_req, res) => {
  const configFile = path.join(BOT_DIR, "trades/risk_config.json");
  const saved      = readJson(configFile);
  const defaults: Record<string, unknown> = {
    daily_loss_limit_usd:              0,
    consecutive_loss_cooldown_minutes: 60,
    max_spread_points:                 50,
    session_protect_enable:            true,
    rollover_protect_enable:           true,
    rollover_hour_utc:                 22,
    rollover_window_minutes:           15,
    max_consecutive_losses:            3,
    max_daily_drawdown_pct:            0.05,
    max_trades_per_day:                5,
    risk_per_trade_pct:                0.01,
  };
  res.json({ ...defaults, ...saved });
});

router.post("/risk/config", (req, res) => {
  const body    = req.body as Record<string, unknown>;
  const allowed = new Set([
    "daily_loss_limit_usd", "consecutive_loss_cooldown_minutes",
    "max_spread_points", "session_protect_enable", "rollover_protect_enable",
    "rollover_hour_utc", "rollover_window_minutes", "max_consecutive_losses",
    "max_daily_drawdown_pct", "max_trades_per_day", "risk_per_trade_pct",
  ]);

  const filtered: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(body)) {
    if (allowed.has(k)) filtered[k] = v;
  }

  if (Object.keys(filtered).length === 0) {
    return res.status(400).json({ error: "No valid config fields provided" });
  }

  const configFile = path.join(BOT_DIR, "trades/risk_config.json");
  const existing   = readJson(configFile);
  const merged     = { ...existing, ...filtered };

  try {
    writeJson(configFile, merged);
  } catch {
    return res.status(500).json({ error: "Failed to write risk_config.json" });
  }

  appendEvent({
    type: "risk_config_update", label: "Risk config updated",
    detail: `Updated: ${Object.keys(filtered).join(", ")}`, severity: "info",
  });

  const defaults2: Record<string, unknown> = {
    daily_loss_limit_usd: 0, consecutive_loss_cooldown_minutes: 60,
    max_spread_points: 50, session_protect_enable: true, rollover_protect_enable: true,
    rollover_hour_utc: 22, rollover_window_minutes: 15, max_consecutive_losses: 3,
    max_daily_drawdown_pct: 0.05, max_trades_per_day: 5, risk_per_trade_pct: 0.01,
  };
  return res.json({ success: true, config: { ...defaults2, ...merged } });
});

// ── Telegram ──────────────────────────────────────────────────────────────────

router.get("/telegram/status", (_req, res) => {
  const statusFile = path.join(BOT_DIR, "trades/telegram_status.json");
  const status     = readJson(statusFile);
  if (Object.keys(status).length === 0) {
    return res.json({
      connected: false, token_configured: false, chat_id_configured: false,
      last_alert_at: null, last_alert_type: null,
      error: "Status file not found — bot has not started yet.", checked_at: null,
    });
  }
  return res.json(status);
});

router.post("/telegram/test", async (_req, res) => {
  try {
    const { stdout } = await execFileAsync(
      "python3", ["telegram_test.py"], { cwd: BOT_DIR, timeout: 15_000 }
    );
    const result = JSON.parse(stdout.trim()) as { success: boolean; error?: string };
    appendEvent({
      type: "telegram_test",
      label: result.success ? "Telegram test passed" : "Telegram test failed",
      detail: result.success ? "Test message delivered successfully" : (result.error ?? "Could not send test message"),
      severity: result.success ? "success" : "error",
    });
    return res.json(result);
  } catch (err: unknown) {
    const e = err as { stdout?: string; message?: string };
    if (e.stdout) {
      try {
        const result = JSON.parse(e.stdout.trim()) as { success: boolean; error?: string };
        appendEvent({
          type: "telegram_test",
          label: result.success ? "Telegram test passed" : "Telegram test failed",
          detail: result.success ? "Test message delivered successfully" : (result.error ?? "Could not send test message"),
          severity: result.success ? "success" : "error",
        });
        return res.json(result);
      } catch { /* fall through */ }
    }
    appendEvent({ type: "telegram_test", label: "Telegram test failed", detail: e.message ?? "Telegram test failed", severity: "error" });
    return res.json({ success: false, error: e.message ?? "Telegram test failed" });
  }
});

// ── Signal quality & market ───────────────────────────────────────────────────

router.get("/signal-quality", (_req, res) => {
  const data = readJson(path.join(BOT_DIR, "trades/signal_quality.json"));
  if (!data || Object.keys(data).length === 0) {
    return res.json({
      signal: null, allowed: null, block_reasons: [],
      composite_score: null, strategy: null, filters: {}, updated_at: null,
    });
  }
  return res.json(data);
});

let _marketCache: { data: unknown; ts: number } | null = null;
const MARKET_TTL_MS = 55_000;

router.get("/market", async (_req, res) => {
  if (_marketCache && Date.now() - _marketCache.ts < MARKET_TTL_MS) {
    return res.json(_marketCache.data);
  }
  try {
    const { stdout } = await execFileAsync(
      "python3", ["dashboard.py"], { cwd: BOT_DIR, timeout: 30_000 }
    );
    const data = JSON.parse(stdout.trim()) as unknown;
    _marketCache = { data, ts: Date.now() };
    return res.json(data);
  } catch {
    if (_marketCache) {
      return res.json({ ...(_marketCache.data as object), _stale: true });
    }
    return res.status(503).json({ error: "market data unavailable" });
  }
});

export default router;
