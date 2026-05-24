import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";
import { execFile } from "child_process";
import { promisify } from "util";
import { appendEvent } from "../lib/activityLog.js";

const router: IRouter  = Router();
const execFileAsync     = promisify(execFile);

const BOT_DIR           = path.resolve(process.cwd(), "../../python-app");
const SAVED_CONFIG_FILE = path.join(BOT_DIR, "trades/saved_config.json");
const CONFIG_HEALTH_FILE = path.join(BOT_DIR, "trades/config_health.json");

function readJson(file: string): Record<string, unknown> {
  try { return JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, unknown>; }
  catch { return {}; }
}

function writeJson(file: string, data: unknown): void {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(data, null, 2));
}

function mask(value: string | undefined): string | null {
  if (!value || value.trim() === "" || value === "0") return null;
  if (value.length <= 4) return "••••";
  return `${"•".repeat(Math.min(value.length - 4, 12))}${value.slice(-4)}`;
}

type ConfigSource = "env" | "saved" | "fallback" | "missing";

interface KeyStatus {
  source:  ConfigSource;
  masked:  string | null;
  set:     boolean;
}

function resolveKey(
  envKey:    string,
  saveKey:   string,
  saved:     Record<string, unknown>,
): KeyStatus {
  const envVal   = process.env[envKey] ?? "";
  const savedVal = String(saved[saveKey] ?? "");

  if (envVal && envVal !== "0") {
    return { source: "env",    masked: mask(envVal),   set: true };
  }
  if (savedVal && savedVal !== "0") {
    return { source: "saved",  masked: mask(savedVal), set: true };
  }

  const health = readJson(CONFIG_HEALTH_FILE);
  const tgH  = health.telegram as Record<string, unknown> | undefined;
  const mt5H = health.mt5      as Record<string, unknown> | undefined;

  const pythonSource = (
    tgH?.[envKey === "TELEGRAM_BOT_TOKEN" ? "token_source"   : ""] ??
    tgH?.[envKey === "TELEGRAM_CHAT_ID"   ? "chat_id_source" : ""] ??
    mt5H?.[envKey === "MT5_LOGIN"    ? "login_source"    : ""] ??
    mt5H?.[envKey === "MT5_PASSWORD" ? "password_source" : ""] ??
    mt5H?.[envKey === "MT5_SERVER"   ? "server_source"   : ""] ??
    "missing"
  ) as string;

  if (pythonSource === "fallback") {
    return { source: "fallback", masked: "••••••••", set: true };
  }

  return { source: "missing", masked: null, set: false };
}

router.get("/setup/status", (_req, res) => {
  const saved = readJson(SAVED_CONFIG_FILE);

  const tgToken  = resolveKey("TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", saved);
  const tgChat   = resolveKey("TELEGRAM_CHAT_ID",   "TELEGRAM_CHAT_ID",   saved);
  const mt5Login  = resolveKey("MT5_LOGIN",    "MT5_LOGIN",    saved);
  const mt5Pass   = resolveKey("MT5_PASSWORD", "MT5_PASSWORD", saved);
  const mt5Server = resolveKey("MT5_SERVER",   "MT5_SERVER",   saved);

  const missing: string[] = [];
  if (!tgToken.set) missing.push("TELEGRAM_BOT_TOKEN");
  if (!tgChat.set)  missing.push("TELEGRAM_CHAT_ID");

  const health = readJson(CONFIG_HEALTH_FILE);
  const checkedAt = (health.checked_at as string) ?? null;

  res.json({
    telegram: {
      token:              tgToken,
      chat_id:            tgChat,
      configured:         tgToken.set && tgChat.set,
      last_validated_at:  checkedAt,
    },
    mt5: {
      login:      mt5Login,
      password:   mt5Pass,
      server:     mt5Server,
      configured: mt5Login.set,
    },
    missing_critical: missing,
    overall: missing.length === 0 ? "complete" : missing.length < 2 ? "partial" : "empty",
    saved_config_path: SAVED_CONFIG_FILE,
  });
});

router.post("/setup/save", (req, res) => {
  const body = req.body as Record<string, unknown>;

  const allowed: Record<string, string> = {
    telegram_token: "TELEGRAM_BOT_TOKEN",
    chat_id:        "TELEGRAM_CHAT_ID",
    mt5_login:      "MT5_LOGIN",
    mt5_password:   "MT5_PASSWORD",
    mt5_server:     "MT5_SERVER",
  };

  const saved = readJson(SAVED_CONFIG_FILE);
  let updated = 0;

  for (const [field, saveKey] of Object.entries(allowed)) {
    const val = body[field];
    if (val !== undefined && val !== null && String(val).trim() !== "") {
      saved[saveKey] = String(val).trim();
      updated++;
    }
  }

  if (updated === 0) {
    res.status(400).json({ success: false, error: "No valid fields provided." });
    return;
  }

  try {
    writeJson(SAVED_CONFIG_FILE, saved);
    appendEvent({
      type: "config_saved",
      label: "Configuration saved",
      detail: `${updated} credential${updated !== 1 ? "s" : ""} updated — restart bot to apply`,
      severity: "info",
    });
    res.json({ success: true, updated_fields: updated, message: `Saved ${updated} credential(s). Restart the bot to apply.` });
  } catch (err) {
    res.status(500).json({ success: false, error: String(err) });
  }
});

router.post("/setup/validate", async (_req, res) => {
  try {
    await execFileAsync("python3", ["config_health.py"], {
      cwd:     BOT_DIR,
      timeout: 15_000,
    });

    const { stdout, stderr } = await execFileAsync(
      "python3",
      ["-c", `
import sys, json
sys.path.insert(0, '.')
try:
    from telegram_bot import send_message
    ok = send_message("✅ XAUUSD Bot — configuration validated successfully.")
    print(json.dumps({"ok": bool(ok), "error": None}))
except Exception as e:
    print(json.dumps({"ok": False, "error": str(e)}))
`],
      { cwd: BOT_DIR, timeout: 20_000 }
    );

    let telegramOk   = false;
    let telegramError: string | null = null;
    try {
      const parsed = JSON.parse(stdout.trim()) as { ok: boolean; error: string | null };
      telegramOk   = parsed.ok;
      telegramError = parsed.error;
    } catch {
      telegramError = stderr || "Could not parse validation output";
    }

    const health = readJson(CONFIG_HEALTH_FILE);

    res.json({
      success:       telegramOk,
      telegram_ok:   telegramOk,
      telegram_error: telegramError,
      config_health: health,
    });
  } catch (err) {
    res.status(500).json({ success: false, error: String(err) });
  }
});

export default router;
