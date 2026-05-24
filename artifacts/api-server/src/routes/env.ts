import { Router, type IRouter } from "express";
import fs from "fs";
import path from "path";

const router: IRouter = Router();

const ENV_HEALTH_FILE = path.resolve(
  process.cwd(),
  "../../python-app/trades/env_health.json"
);

function defaultHealth() {
  return {
    status: "unknown",
    checked_at: null,
    python_version: null,
    packages: [],
    repair_log: [],
    all_critical_ok: false,
  };
}

router.get("/env", (_req, res) => {
  try {
    const raw = fs.readFileSync(ENV_HEALTH_FILE, "utf-8");
    const data = JSON.parse(raw) as Record<string, unknown>;
    return res.json(data);
  } catch {
    return res.json(defaultHealth());
  }
});

export default router;
