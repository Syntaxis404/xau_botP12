// ─────────────────────────────────────────────────────────────────────────────
// BotControls — subscribes directly to the Zustand store.
// No props required; Dashboard renders it with just <BotControls />.
//
// Structural stability rules enforced here:
//  1. The message icon slot ALWAYS renders all 4 icons simultaneously;
//     visibility is controlled by className (block/hidden), never by
//     conditional rendering. This is the primary fix for the insertBefore
//     reconciliation error that occurred when 0→1 icon appeared inside a <span>.
//  2. All 5 control buttons are always in the DOM; shown/hidden via className.
//  3. Status badge slot uses the hidden/block pattern, never {cond && <Comp>}.
// ─────────────────────────────────────────────────────────────────────────────

import { memo, useState, useMemo, useEffect, useRef } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription,
  DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Play, Pause, Square, Zap, Activity, Clock, RefreshCcw, WifiOff, Loader2,
} from "lucide-react";
import { format } from "date-fns";
import { useBotStore } from "@/store/botStore";
import type { ControlResult } from "@/types/bot";

type ActionKey = "start" | "pause" | "resume" | "stop" | "estop" | null;
type MsgType   = "success" | "warn" | "error" | "info" | "hidden";

const STATUS_CFG: Record<string, { label: string; color: string; dot: string }> = {
  starting:   { label: "Starting…",  color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400 animate-ping" },
  healthy:    { label: "Running",    color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
  running:    { label: "Running",    color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
  recovering: { label: "Recovering", color: "bg-blue-500/10   text-blue-400   border-blue-500/20",     dot: "bg-blue-400  animate-pulse" },
  degraded:   { label: "Degraded",   color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400 animate-pulse" },
  critical:   { label: "Critical",   color: "bg-red-500/10    text-red-400    border-red-500/20",      dot: "bg-red-500   animate-pulse" },
  paused:     { label: "Paused",     color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400" },
  stopped:    { label: "Stopped",    color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-500" },
  unknown:    { label: "Offline",    color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-600" },
};

const MSG_CLASSES: Record<MsgType, string> = {
  success: "border text-emerald-400 bg-emerald-500/10 border-emerald-500/20",
  warn:    "border text-amber-400  bg-amber-500/10  border-amber-500/20",
  error:   "border text-red-400   bg-red-500/10   border-red-500/20",
  info:    "border text-gray-500  bg-gray-500/5   border-gray-700/30",
  hidden:  "invisible pointer-events-none border border-transparent",
};

function fmtTime(ts: string | null | undefined): string {
  if (!ts) return "--";
  try { return format(new Date(ts), "HH:mm:ss"); } catch { return ts; }
}

// ── Component ─────────────────────────────────────────────────────────────────
// Wrapped in React.memo: only re-renders when store slices it subscribes to change.

const BotControls = memo(function BotControls() {
  // Selective store subscriptions — each selector is independent so this
  // component only re-renders when runtime, controlData, or isOffline changes.
  const runtime     = useBotStore(s => s.runtime);
  const controlData = useBotStore(s => s.controlData);
  const isOffline   = useBotStore(s => s.isOffline);
  const startBot    = useBotStore(s => s.startBot);
  const sendControl = useBotStore(s => s.sendControl);

  // Local UI state — feedback + pending action + confirm dialog
  const [pending, setPending]         = useState<ActionKey>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  const [feedback, setFeedback]       = useState<{ text: string; ok: boolean } | null>(null);

  const feedbackTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isMounted        = useRef(true);

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
      if (feedbackTimerRef.current !== null) clearTimeout(feedbackTimerRef.current);
    };
  }, []);

  // ── Derived booleans ───────────────────────────────────────────────────────
  const { isStarting, isRunning, isPaused, isStopped, isActive, isZombie, cfg } = useMemo(() => {
    const status   = runtime?.status ?? "unknown";
    const health   = runtime?.health ?? "unknown";
    const starting = status === "starting";
    const running  = !starting && (
      status === "running"   || status === "recovering" ||
      health === "healthy"   || health === "recovering" ||
      health === "degraded"  || health === "critical"
    );
    const paused  = status === "paused" || health === "paused";
    const stopped = !runtime || health === "stopped" || status === "stopped" || status === "unknown" || isOffline;
    const active  = running || paused || starting;
    const zombie  = runtime?.loop_alive === false && running;
    const key     = starting ? "starting" : health;
    return {
      isStarting: starting, isRunning: running, isPaused: paused,
      isStopped: stopped, isActive: active, isZombie: zombie,
      cfg: STATUS_CFG[key] ?? STATUS_CFG.unknown,
    };
  }, [runtime, isOffline]);

  // ── Button visibility ──────────────────────────────────────────────────────
  const showStart  = !isActive;
  const showPause  = isRunning && !isZombie && !isStarting;
  const showResume = isPaused;
  const showStop   = isActive || isZombie;
  const showEstop  = isActive;

  // ── Message slot ───────────────────────────────────────────────────────────
  const { msgType, msgText, msgIconKind } = useMemo<{
    msgType:     MsgType;
    msgText:     string;
    msgIconKind: "none" | "wifi-off" | "loader" | "square" | "pause";
  }>(() => {
    if (feedback?.text) return { msgType: feedback.ok ? "success" : "warn", msgText: feedback.text, msgIconKind: "none" };
    if (isStarting)     return { msgType: "warn",   msgText: "Bot process spawned — waiting for execution loop to initialize…", msgIconKind: "loader" };
    if (isZombie)       return { msgType: "error",  msgText: "Zombie process: runtime file shows running but no heartbeat. Click Stop, then Start.", msgIconKind: "wifi-off" };
    if (isPaused && runtime?.paused_at) return { msgType: "warn", msgText: `Paused since ${fmtTime(runtime.paused_at)} — cycles suspended. Click Resume.`, msgIconKind: "pause" };
    if (isStopped && !isPaused && runtime && !isZombie) return { msgType: "info", msgText: "Bot stopped. Click Start Bot to begin a new session.", msgIconKind: "square" };
    return { msgType: "hidden", msgText: "", msgIconKind: "none" };
  }, [feedback, isStarting, isZombie, isPaused, isStopped, runtime]);

  // ── Action runner ──────────────────────────────────────────────────────────
  const run = async (key: ActionKey, action: () => Promise<ControlResult>) => {
    if (pending) return;
    if (import.meta.env.DEV) console.debug(`[BotControls] action=${key}`);
    setPending(key);
    setFeedback(null);
    try {
      const result = await action();
      if (!isMounted.current) return;
      if (feedbackTimerRef.current !== null) clearTimeout(feedbackTimerRef.current);
      if (!result.success) {
        setFeedback({ text: result.message ?? result.error ?? "Action failed", ok: false });
        feedbackTimerRef.current = setTimeout(() => { if (isMounted.current) setFeedback(null); }, 5000);
      } else {
        const successText = key === "start" ? "Bot starting — waiting for execution loop…" : "";
        setFeedback({ text: successText, ok: true });
        feedbackTimerRef.current = setTimeout(() => { if (isMounted.current) setFeedback(null); }, 4000);
      }
    } finally {
      if (isMounted.current) setPending(null);
    }
  };

  const handleEmergencyConfirm = async () => {
    setConfirmStop(false);
    await run("estop", () => sendControl("emergency_stop"));
  };

  // ── Stable computed strings ────────────────────────────────────────────────
  const monitorDotCls  = isZombie ? "bg-red-500" : isStarting ? "bg-amber-400 animate-ping" : isRunning ? "bg-emerald-500 animate-pulse" : isPaused ? "bg-amber-400" : "bg-gray-600";
  const monitorTextCls = isZombie ? "text-red-400" : isStarting ? "text-amber-400" : isRunning ? "text-emerald-400" : isPaused ? "text-amber-400" : "text-gray-500";
  const monitorLabel   = isZombie ? "Zombie (stale)" : isStarting ? "Starting…" : isPaused ? "Paused" : isRunning ? "Active" : "Inactive";
  const stopLabel      = pending === "stop" ? "Stopping…" : isStarting ? "Cancel Start" : "Stop Bot";

  return (
    <>
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Bot Controls
          </CardTitle>

          {/* Status badge — stable 2-child structure, visibility via className */}
          <div className="flex items-center gap-2">
            <div className={runtime ? "flex items-center gap-2" : "hidden"}>
              <span className={`w-2 h-2 rounded-full ${cfg.dot}`} />
              <Badge variant="outline" className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${cfg.color}`}>
                {isZombie ? "Zombie" : cfg.label}
              </Badge>
            </div>
            <div className={runtime ? "hidden" : "block"}>
              <Skeleton className="h-5 w-20" />
            </div>
          </div>
        </CardHeader>

        <CardContent>
          <div className="flex flex-col sm:flex-row gap-4">

            {/* Stats grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-x-6 gap-y-3 text-sm flex-1">

              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <Activity className="w-3 h-3" /> Monitoring
                </div>
                <div className={runtime ? "block" : "hidden"}>
                  <div className={`font-semibold text-xs flex items-center gap-1.5 ${monitorTextCls}`}>
                    <span className={`w-1.5 h-1.5 rounded-full ${monitorDotCls}`} />
                    {monitorLabel}
                  </div>
                </div>
                <div className={runtime ? "hidden" : "block"}><Skeleton className="h-4 w-16" /></div>
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <Clock className="w-3 h-3" /> Uptime
                </div>
                <div className={runtime ? "block" : "hidden"}>
                  <div className="font-semibold text-xs text-gray-300">
                    {(isStopped && !isPaused) || isStarting
                      ? <span className="text-gray-500">—</span>
                      : (runtime?.uptime ?? "—")}
                  </div>
                </div>
                <div className={runtime ? "hidden" : "block"}><Skeleton className="h-4 w-14" /></div>
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1 flex items-center gap-1">
                  <RefreshCcw className="w-3 h-3" /> Last Cycle
                </div>
                <div className={runtime ? "block" : "hidden"}>
                  <div className="font-semibold text-xs text-gray-300">{fmtTime(runtime?.last_cycle_at)}</div>
                </div>
                <div className={runtime ? "hidden" : "block"}><Skeleton className="h-4 w-16" /></div>
              </div>

              <div>
                <div className="text-xs text-muted-foreground mb-1">Control</div>
                <div className={controlData ? "block" : "hidden"}>
                  <div className="font-semibold text-xs text-gray-400 capitalize">
                    {controlData?.command.replace(/_/g, " ")}
                    {/* Always render the source span but hide it when source === "auto" */}
                    <span className={`text-muted-foreground ml-1 normal-case ${controlData?.source !== "auto" ? "" : "hidden"}`}>
                      ({controlData?.source})
                    </span>
                  </div>
                </div>
                <div className={controlData ? "hidden" : "block"}><Skeleton className="h-4 w-16" /></div>
              </div>

            </div>

            {/*
              ── Button area ──────────────────────────────────────────────────
              All 5 buttons always in DOM; show/hide via className.
              Stable sibling count = no insertBefore from this subtree.
            */}
            <div className="flex flex-row sm:flex-col gap-2 justify-end sm:justify-start sm:items-end">

              {/* Start */}
              <div className={showStart ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-xs text-emerald-400 border-emerald-500/40 hover:bg-emerald-500/10 hover:border-emerald-500/60"
                  disabled={pending !== null || isActive}
                  onClick={() => run("start", startBot)}>
                  <Play className="w-3.5 h-3.5" />
                  {pending === "start" ? "Starting…" : "Start Bot"}
                </Button>
              </div>

              {/* Pause */}
              <div className={showPause ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-amber-400 border-amber-500/30 hover:bg-amber-500/10 hover:border-amber-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("pause", () => sendControl("paused"))}>
                  <Pause className="w-3.5 h-3.5" />
                  {pending === "pause" ? "Pausing…" : "Pause Bot"}
                </Button>
              </div>

              {/* Resume */}
              <div className={showResume ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10 hover:border-emerald-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("resume", () => sendControl("running"))}>
                  <Play className="w-3.5 h-3.5" />
                  {pending === "resume" ? "Resuming…" : "Resume Bot"}
                </Button>
              </div>

              {/* Stop — uses a stable single-icon slot (Loader2 vs Square via className) */}
              <div className={showStop ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-gray-300 border-gray-500/30 hover:bg-gray-500/10 hover:border-gray-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("stop", () => sendControl("stop"))}>
                  {/* Single stable icon; swap animation class only */}
                  <Loader2 className={`w-3.5 h-3.5 animate-spin ${isStarting && pending === null ? "block" : "hidden"}`} />
                  <Square  className={`w-3.5 h-3.5 ${isStarting && pending === null ? "hidden" : "block"}`} />
                  {stopLabel}
                </Button>
              </div>

              {/* Emergency Stop */}
              <div className="block">
                <Button size="sm" variant="outline"
                  className={`gap-1.5 text-xs transition-colors ${
                    showEstop
                      ? "text-red-400 border-red-500/30 hover:bg-red-500/10 hover:border-red-500/50"
                      : "text-gray-700 border-gray-800/30 opacity-30 cursor-not-allowed"
                  }`}
                  disabled={pending !== null || !showEstop}
                  onClick={() => showEstop && setConfirmStop(true)}>
                  <Zap className="w-3.5 h-3.5" />
                  {pending === "estop" ? "Stopping…" : "Emergency Stop"}
                </Button>
              </div>

            </div>
          </div>

          {/*
            ── Message slot ─────────────────────────────────────────────────────
            Always in DOM; visibility via className.

            CRITICAL FIX: The icon sub-slot renders ALL 4 icons simultaneously.
            Each is shown/hidden via className (block/hidden). Previously, 4
            adjacent {condition && <Icon>} siblings caused the insertBefore
            reconciliation error because React tried to insert an icon before a
            sibling that had no DOM node yet (false renders nothing in the DOM,
            but React still allocates a fiber position for it).

            By always rendering all 4 icons, the DOM child count stays fixed at
            4 forever. React never needs insertBefore for this subtree.
          */}
          <div className={`mt-3 text-xs rounded px-3 py-2 flex items-start gap-2 ${MSG_CLASSES[msgType]}`}>
            <span className="shrink-0 mt-0.5 w-3.5 h-3.5 flex items-center justify-center">
              <WifiOff className={`w-3.5 h-3.5 ${msgIconKind === "wifi-off" ? "block" : "hidden"}`} />
              <Loader2 className={`w-3.5 h-3.5 animate-spin ${msgIconKind === "loader"   ? "block" : "hidden"}`} />
              <Square  className={`w-3 h-3 ${msgIconKind === "square"   ? "block" : "hidden"}`} />
              <Pause   className={`w-3 h-3 ${msgIconKind === "pause"    ? "block" : "hidden"}`} />
            </span>
            <span>{msgText}</span>
          </div>

        </CardContent>
      </Card>

      {/* Emergency stop confirmation dialog */}
      <Dialog open={confirmStop} onOpenChange={setConfirmStop}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-400">
              <Zap className="w-4 h-4" /> Emergency Stop
            </DialogTitle>
            <DialogDescription className="text-sm text-muted-foreground pt-1">
              This immediately sends SIGTERM to the bot process and clears all active state.
              Open trades are <strong>not</strong> closed — they stay in paper trade records.
              <br /><br />
              Click <strong>Start Bot</strong> to restart when ready.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" size="sm" onClick={() => setConfirmStop(false)}>Cancel</Button>
            <Button variant="destructive" size="sm" onClick={handleEmergencyConfirm} className="gap-1.5">
              <Zap className="w-3.5 h-3.5" /> Confirm Emergency Stop
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
});

export default BotControls;
