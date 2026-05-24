import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import { getBotStartedAt } from "./bot.js";

const router: IRouter = Router();

const BOT_DIR              = path.resolve(process.cwd(), "../../python-app");
const RUNTIME_STATE_FILE   = path.join(BOT_DIR, "trades/runtime_state.json");
const HEARTBEAT_FILE       = path.join(BOT_DIR, "trades/heartbeat.json");
const CRASH_LOG_FILE       = path.join(BOT_DIR, "logs/crash_log.jsonl");
const RUNTIME_CRASH_LOG    = path.join(BOT_DIR, "logs/runtime_crash.log");

// ── Helpers ───────────────────────────────────────────────────────────────────

function readRuntimeState(): Record<string, unknown> {
  try {
    const raw = fs.readFileSync(RUNTIME_STATE_FILE, "utf-8");
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return { status: "unknown", error: "state file not found" };
  }
}

function readHeartbeat(): { bot_alive?: boolean; updated_at?: string; watchdog_alive?: boolean } {
  try {
    const raw = fs.readFileSync(HEARTBEAT_FILE, "utf-8");
    return JSON.parse(raw) as { bot_alive?: boolean; updated_at?: string; watchdog_alive?: boolean };
  } catch {
    return {};
  }
}

function getRecentCrashes(n = 5): { timestamp: string; reason: string }[] {
  try {
    const raw   = fs.readFileSync(CRASH_LOG_FILE, "utf-8");
    const lines = raw.split("\n").filter((l) => l.trim()).slice(-200);
    const entries: { timestamp: string; reason: string }[] = [];
    for (let i = lines.length - 1; i >= 0 && entries.length < n; i--) {
      try {
        const parsed = JSON.parse(lines[i]) as Record<string, unknown>;
        entries.push({
          timestamp: (parsed.time as string) ?? (parsed.timestamp as string) ?? "",
          reason:    (parsed.message as string) ?? (parsed.reason as string) ?? "",
        });
      } catch { /* skip malformed */ }
    }
    return entries;
  } catch {
    return [];
  }
}

function getLastRuntimeCrashSnippet(): string | null {
  try {
    const content = fs.readFileSync(RUNTIME_CRASH_LOG, "utf-8");
    if (!content.trim()) return null;
    // Return last crash block (after the last "=====..." line pair)
    const lines = content.split("\n");
    let start = lines.length - 1;
    let equalsCount = 0;
    for (let i = lines.length - 1; i >= 0; i--) {
      if (lines[i].startsWith("=".repeat(30))) {
        equalsCount++;
        if (equalsCount === 2) { start = i; break; }
      }
    }
    return lines.slice(start).join("\n").slice(0, 2000) || null;
  } catch {
    return null;
  }
}

function normaliseEvents(events: unknown[]): { timestamp: string; type: string; message: string }[] {
  if (!Array.isArray(events)) return [];
  return events.map((ev) => {
    const e = ev as Record<string, unknown>;
    return {
      timestamp: (e.timestamp as string) ?? (e.time as string) ?? "",
      type:      ((e.type as string) ?? "INFO").toUpperCase(),
      message:   (e.message as string) ?? "",
    };
  });
}

function formatUptime(startTs: number | null, stopTs: number | null, status: string): string {
  if (!startTs) return "unknown";
  const endTs = (status === "stopped" && stopTs) ? stopTs : Date.now() / 1000;
  const secs  = Math.max(0, Math.floor(endTs - startTs));
  const days  = Math.floor(secs / 86400);
  const hrs   = Math.floor((secs % 86400) / 3600);
  const mins  = Math.floor((secs % 3600) / 60);
  const sec   = secs % 60;
  if (days > 0) return `${days}d ${hrs}h ${mins}m`;
  if (hrs  > 0) return `${hrs}h ${mins}m`;
  return `${mins}m ${sec}s`;
}

/**
 * Derive health from runtime state + heartbeat signals.
 *
 * Priority:
 *   1. "starting"  — explicit or inferred from bot start grace period
 *   2. "crashed"   — startup failure with traceback
 *   3. "stopped"   — explicit or stale file with no heartbeat
 *   4. "paused"    — explicit
 *   5. "critical/degraded/recovering/healthy" — based on failure counters
 */
function deriveHealth(
  state: Record<string, unknown>,
  fileAgeMs: number,
  hbAlive: boolean,
  isStarting: boolean,
): string {
  const status   = (state.status as string) || "unknown";
  const failures = (state.consecutive_failures as number) || 0;

  if (isStarting || status === "starting") return "starting";
  if (status === "crashed")               return "crashed";
  if (status === "stopped")               return "stopped";
  if (status === "paused")               return "paused";

  const ZOMBIE_THRESHOLD_MS = 3 * 60 * 1000;
  const isAlive = hbAlive || fileAgeMs < ZOMBIE_THRESHOLD_MS;

  if ((status === "running" || status === "recovering") && !isAlive) {
    return "stopped";
  }

  if (failures >= 5)           return "critical";
  if (failures >= 2)           return "degraded";
  if (status === "recovering") return "recovering";
  return "healthy";
}

// ── Route ─────────────────────────────────────────────────────────────────────

router.get("/runtime", (_req, res) => {
  const state   = readRuntimeState();
  const startTs = (state.start_timestamp as number) ?? null;
  const stopTs  = (state.stop_timestamp  as number) ?? null;
  const rawEvents = (state.recovery_events as unknown[]) ?? [];

  // ── File age
  let fileAgeMs = Infinity;
  try {
    const stat = fs.statSync(RUNTIME_STATE_FILE);
    fileAgeMs  = Date.now() - stat.mtimeMs;
  } catch { /* file might not exist */ }

  // ── Heartbeat
  const hb      = readHeartbeat();
  let hbAgeMs   = Infinity;
  if (hb.updated_at) {
    try { hbAgeMs = Date.now() - new Date(hb.updated_at).getTime(); } catch { /* ignore */ }
  }
  const HB_MAX_AGE_MS = 3 * 60 * 1000;
  const hbAlive       = hb.bot_alive === true && hbAgeMs < HB_MAX_AGE_MS;

  // ── Grace period check
  const botStartedAt  = getBotStartedAt();
  const inGracePeriod = botStartedAt !== null && Date.now() - botStartedAt < 90_000;
  const isStarting    = inGracePeriod || (state.status as string) === "starting";

  const health    = deriveHealth(state, fileAgeMs, hbAlive, isStarting);
  const isStopped = health === "stopped";
  const isCrashed = health === "crashed";

  const realStatus: string = (() => {
    if (isStarting) return "starting";
    if (isCrashed)  return "crashed";
    if (isStopped)  return "stopped";
    return (state.status as string) ?? "unknown";
  })();

  const uptimeSeconds = (() => {
    if (!startTs) return 0;
    const endTs = ((isStopped || isCrashed) && stopTs) ? stopTs : Date.now() / 1000;
    return Math.max(0, endTs - startTs);
  })();

  const loopAlive = !isStopped && !isCrashed && !isStarting && (
    hbAlive || fileAgeMs < 3 * 60 * 1000
  );

  // Startup diagnostics fields
  const startupPhase     = (state.startup_phase as string) ?? null;
  const startupError     = (state.startup_error as string) ?? null;
  const startupTraceback = (state.startup_traceback as string) ?? null;
  const startupLog       = (state.startup_log as unknown[]) ?? [];

  // If crashed but no explicit error in state, try runtime_crash.log
  const crashSnippet = isCrashed && !startupError
    ? getLastRuntimeCrashSnippet()
    : null;

  const summary = {
    health,
    status:               realStatus,
    startup_phase:        startupPhase,
    startup_error:        startupError ?? crashSnippet,
    startup_traceback:    startupTraceback,
    startup_log:          startupLog.slice(-20),
    uptime:               formatUptime(startTs, stopTs, realStatus),
    uptime_seconds:       uptimeSeconds,
    loop_alive:           loopAlive,
    restart_count:        (state.restart_count        as number) ?? 0,
    total_crashes:        (state.total_crashes         as number) ?? 0,
    consecutive_failures: (state.consecutive_failures  as number) ?? 0,
    last_healthy_at:      (state.last_healthy_at       as string) ?? null,
    last_crash_at:        (state.last_crash_at         as string) ?? null,
    last_crash_reason:    (state.last_crash_reason     as string) ?? null,
    last_cycle_at:        (state.last_cycle_at         as string) ?? null,
    paused_at:            (state.paused_at             as string) ?? null,
    recent_events:        normaliseEvents(rawEvents.slice(-10)),
    recent_crashes:       getRecentCrashes(5),
    _heartbeat: {
      alive:     hbAlive,
      age_ms:    hbAgeMs === Infinity ? null : hbAgeMs,
      bot_alive: hb.bot_alive  ?? null,
      watchdog:  hb.watchdog_alive ?? null,
    },
    _file_age_ms: fileAgeMs === Infinity ? null : fileAgeMs,
    _in_grace:    inGracePeriod,
  };

  res.json(summary);
});

export default router;
