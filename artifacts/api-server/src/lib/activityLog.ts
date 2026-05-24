import fs from "fs";
import path from "path";

export type Severity = "info" | "success" | "warning" | "error";

export interface ActivityEvent {
  id: string;
  ts: string;
  type: string;
  label: string;
  detail: string;
  severity: Severity;
}

const LOG_FILE = path.resolve(
  process.cwd(),
  "../../python-app/trades/activity_log.json"
);

const MAX_EVENTS = 60;

export function readLog(): ActivityEvent[] {
  try {
    const raw = JSON.parse(
      fs.readFileSync(LOG_FILE, "utf-8")
    ) as { events?: ActivityEvent[] };
    return Array.isArray(raw.events) ? raw.events : [];
  } catch {
    return [];
  }
}

export function appendEvent(
  event: Omit<ActivityEvent, "id" | "ts">
): void {
  const events = readLog();
  const newEvent: ActivityEvent = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    ts: new Date().toISOString(),
    ...event,
  };
  events.unshift(newEvent);
  const trimmed = events.slice(0, MAX_EVENTS);
  try {
    fs.mkdirSync(path.dirname(LOG_FILE), { recursive: true });
    fs.writeFileSync(LOG_FILE, JSON.stringify({ events: trimmed }, null, 2));
  } catch { /* non-fatal */ }
}
