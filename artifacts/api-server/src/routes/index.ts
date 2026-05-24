import { Router, type IRouter } from "express";
import healthRouter from "./health";
import runtimeRouter from "./runtime";
import botRouter from "./bot";
import setupRouter from "./setup";
import mt5Router from "./mt5";
import envRouter from "./env";
import activityRouter from "./activity";
import stabilityRouter from "./stability";
import analyticsRouter from "./analytics";
import adaptiveRouter from "./adaptive";
import aiRouter from "./ai";
import advancedRouter from "./advanced";
import cycleRouter from "./cycle";

const router: IRouter = Router();

router.use(healthRouter);
router.use(runtimeRouter);
router.use(botRouter);
router.use(setupRouter);
router.use(mt5Router);
router.use(envRouter);
router.use(activityRouter);
router.use(stabilityRouter);
router.use(analyticsRouter);
router.use(adaptiveRouter);
router.use(aiRouter);
router.use(advancedRouter);
router.use(cycleRouter);

export default router;
