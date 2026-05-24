import { Router, type IRouter } from "express";
import { readLog } from "../lib/activityLog.js";

const router: IRouter = Router();

router.get("/activity", (_req, res) => {
  const events = readLog();
  res.json({ events });
});

export default router;
