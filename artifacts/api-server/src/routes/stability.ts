import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import { appendEvent } from "../lib/activityLog.js";

const router: IRouter = Router();

const BOT_DIR        = path.resolve(process.cwd(), "../../python-app");
const STABILITY_FILE = path.join(BOT_DIR, "trades/stability.json");
const HEARTBEAT_FILE = path.join(BOT_DIR, "trades/heartbeat.json");

function readJson(file: string): Record<string, unknown> {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function writeJson(file: string, data: unknown): void {
  fs.writeFileSync(file, JSON.stringify(data, null, 2));
}

// ── GET /api/stability ────────────────────────────────────────────────────────
// Returns merged stability + heartbeat state for the dashboard.
router.get("/stability", (_req, res) => {
  const stability  = readJson(STABILITY_FILE);
  const heartbeat  = readJson(HEARTBEAT_FILE);

  // Supplement bridge component with live mt5_bridge.json data when bot is stopped
  const bridgeFile = path.join(BOT_DIR, "trades/mt5_bridge.json");
  const liveBridge = fs.existsSync(bridgeFile) ? readJson(bridgeFile) : {};

  // Compute derived fields
  const lastHeartbeat = (heartbeat.last_heartbeat ?? null) as string | null;
  const heartbeatAgeMs = lastHeartbeat
    ? Date.now() - new Date(lastHeartbeat).getTime()
    : null;
  const heartbeatStale = heartbeatAgeMs !== null && heartbeatAgeMs > 120_000; // 2 min

  const components = (stability.components ?? {}) as Record<string, Record<string, unknown>>;

  // Bridge component — prefer live bridge file data over stability.json
  // so the dashboard shows latency/sync time even when the bot isn't running.
  const bridgeComp  = (components.bridge ?? {}) as Record<string, unknown>;
  const livePushedAt = (liveBridge.pushed_at ?? liveBridge.checked_at ?? null) as string | null;
  const bridgeSync  = (livePushedAt ?? bridgeComp.last_sync_at ?? null) as string | null;
  const liveLatencyMs = (liveBridge.response_ms ?? bridgeComp.latency_ms ?? null) as number | null;
  const bridgeSyncAgeMs = bridgeSync
    ? Date.now() - new Date(bridgeSync).getTime()
    : null;

  const payload = {
    // Safe mode
    safe_mode:              stability.safe_mode              ?? false,
    safe_mode_reason:       stability.safe_mode_reason       ?? null,
    safe_mode_activated_at: stability.safe_mode_activated_at ?? null,
    safe_mode_auto_clear_at: stability.safe_mode_auto_clear_at ?? null,

    // Components
    components: {
      watchdog: {
        status:      components.watchdog?.status     ?? "unknown",
        last_ok_at:  components.watchdog?.last_ok_at ?? null,
        failures:    components.watchdog?.failures   ?? 0,
        detail:      components.watchdog?.detail     ?? "",
      },
      mt5: {
        status:             components.mt5?.status             ?? "unknown",
        last_ok_at:         components.mt5?.last_ok_at         ?? null,
        reconnect_attempts: components.mt5?.reconnect_attempts ?? 0,
        last_reconnect_at:  components.mt5?.last_reconnect_at  ?? null,
        last_reconnect_ok:  components.mt5?.last_reconnect_ok  ?? null,
        detail:             components.mt5?.detail             ?? "",
      },
      bridge: {
        status:      bridgeSyncAgeMs != null && bridgeSyncAgeMs > 1800_000
          ? "critical"
          : bridgeSyncAgeMs != null && bridgeSyncAgeMs > 600_000
            ? "degraded"
            : (components.bridge?.status ?? (liveBridge.pushed_at ? "ok" : "unknown")),
        last_sync_at: bridgeSync,
        latency_ms:  liveLatencyMs,
        stale:       bridgeSyncAgeMs != null && bridgeSyncAgeMs > 600_000,
        sync_age_ms: bridgeSyncAgeMs,
        detail:      components.bridge?.detail ?? (bridgeSync ? "Bridge data available" : "Not checked yet"),
      },
      telegram: {
        status:      components.telegram?.status      ?? "unknown",
        failures:    components.telegram?.failures    ?? 0,
        last_ok_at:  components.telegram?.last_ok_at ?? null,
        detail:      components.telegram?.detail      ?? "",
      },
      trading_engine: {
        status:               components.trading_engine?.status               ?? "unknown",
        last_cycle_at:        components.trading_engine?.last_cycle_at        ?? null,
        consecutive_failures: components.trading_engine?.consecutive_failures ?? 0,
        detail:               components.trading_engine?.detail               ?? "",
      },
    },

    // Heartbeat
    heartbeat: {
      bot_alive:       heartbeat.bot_alive       ?? false,
      watchdog_alive:  heartbeat.watchdog_alive  ?? false,
      mt5_alive:       heartbeat.mt5_alive       ?? false,
      bridge_alive:    heartbeat.bridge_alive    ?? false,
      telegram_alive:  heartbeat.telegram_alive  ?? false,
      engine_alive:    heartbeat.engine_alive    ?? false,
      last_heartbeat:  lastHeartbeat,
      heartbeat_age_ms: heartbeatAgeMs,
      heartbeat_stale: heartbeatStale,
      cycle_count:     heartbeat.cycle_count     ?? 0,
      uptime_seconds:  heartbeat.uptime_seconds  ?? 0,
    },

    // Summary metrics
    uptime_since:             stability.uptime_since             ?? null,
    total_reconnect_attempts: stability.total_reconnect_attempts ?? 0,
    cycle_count:              stability.cycle_count              ?? 0,
    last_updated:             stability.last_updated             ?? null,
  };

  res.json(payload);
});

// ── POST /api/stability/safe-mode/clear ───────────────────────────────────────
// Clears Safe Mode from the dashboard.
router.post("/stability/safe-mode/clear", (_req, res) => {
  const stability = readJson(STABILITY_FILE);

  if (!stability.safe_mode) {
    return res.json({ success: true, message: "Safe mode was not active" });
  }

  const updated = {
    ...stability,
    safe_mode:              false,
    safe_mode_reason:       null,
    safe_mode_activated_at: null,
    safe_mode_auto_clear_at: null,
  };

  // Also reset component failure counters
  const updatedAny = updated as Record<string, unknown>;
  const comps = (updatedAny["components"] ?? {}) as Record<string, Record<string, unknown>>;
  for (const comp of Object.values(comps)) {
    if (comp.status === "critical" || comp.status === "degraded") {
      comp.failures             = 0;
      comp.consecutive_failures = 0;
      comp.status               = "ok";
    }
  }

  try {
    writeJson(STABILITY_FILE, updated);
  } catch {
    return res.status(500).json({ error: "Failed to write stability.json" });
  }

  appendEvent({
    type:     "safe_mode_clear",
    label:    "Safe mode cleared",
    detail:   "Safe mode cleared manually from dashboard",
    severity: "warning",
  });

  return res.json({ success: true, message: "Safe mode cleared" });
});

// ── POST /api/stability/safe-mode/activate ────────────────────────────────────
// Manually activate Safe Mode from the dashboard (for testing / emergencies).
router.post("/stability/safe-mode/activate", (req, res) => {
  const { reason } = (req.body ?? {}) as { reason?: string };
  const stability = readJson(STABILITY_FILE);

  const updated = {
    ...stability,
    safe_mode:              true,
    safe_mode_reason:       reason ?? "Activated manually from dashboard",
    safe_mode_activated_at: new Date().toISOString(),
    safe_mode_auto_clear_at: null,
  };

  try {
    writeJson(STABILITY_FILE, updated);
  } catch {
    return res.status(500).json({ error: "Failed to write stability.json" });
  }

  appendEvent({
    type:     "safe_mode_activate",
    label:    "Safe mode activated",
    detail:   reason ?? "Manual activation from dashboard",
    severity: "error",
  });

  return res.json({ success: true, message: "Safe mode activated" });
});

export default router;
