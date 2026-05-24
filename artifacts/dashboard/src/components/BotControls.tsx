// ─────────────────────────────────────────────────────────────────────────────
// BotControls — subscribes directly to the Zustand store.
// No props required; Dashboard renders it with just <BotControls />.
//
// Structural stability rules enforced here:
//  1. The message icon slot ALWAYS renders all 5 icons simultaneously;
//     visibility is controlled by className (block/hidden).
//  2. All 5 control buttons are always in the DOM; shown/hidden via className.
//  3. Status badge slot uses the hidden/block pattern, never {cond && <Comp>}.
//  4. CRASHED state shows startup_error with full traceback in an expandable box.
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
  Play, Pause, Square, Zap, Activity, Clock, RefreshCcw,
  WifiOff, Loader2, AlertTriangle, ChevronDown, ChevronUp,
} from "lucide-react";
import { format } from "date-fns";
import { useBotStore } from "@/store/botStore";
import type { ControlResult } from "@/types/bot";

type ActionKey = "start" | "pause" | "resume" | "stop" | "estop" | null;
type MsgType   = "success" | "warn" | "error" | "crash" | "info" | "hidden";

const STATUS_CFG: Record<string, { label: string; color: string; dot: string }> = {
  starting:   { label: "Starting…",   color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400 animate-ping"    },
  connecting: { label: "Connecting…", color: "bg-blue-500/10   text-blue-400   border-blue-500/20",     dot: "bg-blue-400  animate-ping"    },
  healthy:    { label: "Running",     color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
  running:    { label: "Running",     color: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", dot: "bg-emerald-500 animate-pulse" },
  recovering: { label: "Recovering",  color: "bg-blue-500/10   text-blue-400   border-blue-500/20",     dot: "bg-blue-400  animate-pulse"   },
  degraded:   { label: "Degraded",    color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400 animate-pulse"   },
  critical:   { label: "Critical",    color: "bg-red-500/10    text-red-400    border-red-500/20",      dot: "bg-red-500   animate-pulse"   },
  crashed:    { label: "Crashed",     color: "bg-red-600/15    text-red-400    border-red-600/30",      dot: "bg-red-500"                   },
  paused:     { label: "Paused",      color: "bg-amber-500/10  text-amber-400  border-amber-500/20",    dot: "bg-amber-400"                 },
  stopped:    { label: "Stopped",     color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-500"                  },
  unknown:    { label: "Offline",     color: "bg-gray-500/10   text-gray-400   border-gray-500/20",     dot: "bg-gray-600"                  },
};

const MSG_CLASSES: Record<MsgType, string> = {
  success: "border text-emerald-400 bg-emerald-500/10 border-emerald-500/20",
  warn:    "border text-amber-400  bg-amber-500/10  border-amber-500/20",
  error:   "border text-red-400   bg-red-500/10   border-red-500/20",
  crash:   "border text-red-300   bg-red-900/20   border-red-600/30",
  info:    "border text-gray-500  bg-gray-500/5   border-gray-700/30",
  hidden:  "invisible pointer-events-none border border-transparent",
};

function fmtTime(ts: string | null | undefined): string {
  if (!ts) return "--";
  try { return format(new Date(ts), "HH:mm:ss"); } catch { return ts; }
}

// ── Component ─────────────────────────────────────────────────────────────────

const BotControls = memo(function BotControls() {
  const runtime     = useBotStore(s => s.runtime);
  const controlData = useBotStore(s => s.controlData);
  const isOffline   = useBotStore(s => s.isOffline);
  const startBot    = useBotStore(s => s.startBot);
  const sendControl = useBotStore(s => s.sendControl);

  const [pending, setPending]           = useState<ActionKey>(null);
  const [confirmStop, setConfirmStop]   = useState(false);
  const [feedback, setFeedback]         = useState<{ text: string; ok: boolean } | null>(null);
  const [showTraceback, setShowTraceback] = useState(false);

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
  const { isStarting, isConnecting, isRunning, isPaused, isStopped, isCrashed, isActive, isZombie, cfg } = useMemo(() => {
    const status   = runtime?.status ?? "unknown";
    const health   = runtime?.health ?? "unknown";
    const phase    = runtime?.startup_phase ?? "";

    const starting    = status === "starting" || health === "starting";
    const connecting  = starting && (phase === "CONNECTING" || phase.startsWith("Step"));
    const crashed     = status === "crashed" || health === "crashed";
    const running     = !starting && !crashed && (
      status === "running"   || status === "recovering" ||
      health === "healthy"   || health === "recovering" ||
      health === "degraded"  || health === "critical"
    );
    const paused  = status === "paused" || health === "paused";
    const stopped = !runtime || (!crashed && !running && !paused && !starting) ||
                    health === "stopped" || status === "stopped" || isOffline;
    const active  = running || paused || starting || (crashed && false); // crashed shows Start
    const zombie  = runtime?.loop_alive === false && running;

    const key = crashed ? "crashed"
              : starting ? (connecting ? "connecting" : "starting")
              : health;
    return {
      isStarting: starting, isConnecting: connecting, isRunning: running,
      isPaused: paused, isStopped: stopped || crashed, isCrashed: crashed,
      isActive: active, isZombie: zombie,
      cfg: STATUS_CFG[key] ?? STATUS_CFG.unknown,
    };
  }, [runtime, isOffline]);

  // Reset traceback view when state changes
  useEffect(() => {
    if (!isCrashed) setShowTraceback(false);
  }, [isCrashed]);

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
    msgIconKind: "none" | "wifi-off" | "loader" | "square" | "pause" | "alert";
  }>(() => {
    if (feedback?.text) return { msgType: feedback.ok ? "success" : "warn", msgText: feedback.text, msgIconKind: "none" };
    if (isCrashed) {
      const err = runtime?.startup_error ?? runtime?.last_crash_reason ?? "Unknown error";
      const shortErr = err.length > 180 ? err.slice(0, 180) + "…" : err;
      return { msgType: "crash", msgText: shortErr, msgIconKind: "alert" };
    }
    if (isConnecting)   return { msgType: "warn",  msgText: `${runtime?.startup_phase ?? "Connecting"} — initializing subsystems…`, msgIconKind: "loader" };
    if (isStarting)     return { msgType: "warn",  msgText: "Bot process spawned — waiting for execution loop to initialize…", msgIconKind: "loader" };
    if (isZombie)       return { msgType: "error", msgText: "Zombie process: runtime file shows running but no heartbeat. Click Stop, then Start.", msgIconKind: "wifi-off" };
    if (isPaused && runtime?.paused_at) return { msgType: "warn", msgText: `Paused since ${fmtTime(runtime.paused_at)} — cycles suspended. Click Resume.`, msgIconKind: "pause" };
    if (isStopped && !isPaused && runtime && !isZombie && !isCrashed) return { msgType: "info", msgText: "Bot stopped. Click Start Bot to begin a new session.", msgIconKind: "square" };
    return { msgType: "hidden", msgText: "", msgIconKind: "none" };
  }, [feedback, isCrashed, isConnecting, isStarting, isZombie, isPaused, isStopped, runtime]);

  // ── Action runner ──────────────────────────────────────────────────────────
  const run = async (key: ActionKey, action: () => Promise<ControlResult>) => {
    if (pending) return;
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
  const monitorDotCls  = isCrashed ? "bg-red-500" : isZombie ? "bg-red-500" : isStarting ? "bg-amber-400 animate-ping" : isRunning ? "bg-emerald-500 animate-pulse" : isPaused ? "bg-amber-400" : "bg-gray-600";
  const monitorTextCls = isCrashed ? "text-red-400" : isZombie ? "text-red-400" : isStarting ? "text-amber-400" : isRunning ? "text-emerald-400" : isPaused ? "text-amber-400" : "text-gray-500";
  const monitorLabel   = isCrashed ? "Crashed" : isZombie ? "Zombie (stale)" : isConnecting ? "Connecting…" : isStarting ? "Starting…" : isPaused ? "Paused" : isRunning ? "Active" : "Inactive";
  const stopLabel      = pending === "stop" ? "Stopping…" : isStarting ? "Cancel Start" : "Stop Bot";

  const hasTraceback   = isCrashed && !!(runtime?.startup_traceback);

  return (
    <>
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Bot Controls
          </CardTitle>

          <div className="flex items-center gap-2">
            <div className={runtime ? "flex items-center gap-2" : "hidden"}>
              <span className={`w-2 h-2 rounded-full ${cfg.dot}`} />
              <Badge variant="outline" className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${cfg.color}`}>
                {isCrashed ? "Crashed" : isZombie ? "Zombie" : cfg.label}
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
                    {(isStopped && !isPaused) || isStarting || isCrashed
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
                    <span className={`text-muted-foreground ml-1 normal-case ${controlData?.source !== "auto" ? "" : "hidden"}`}>
                      ({controlData?.source})
                    </span>
                  </div>
                </div>
                <div className={controlData ? "hidden" : "block"}><Skeleton className="h-4 w-16" /></div>
              </div>

            </div>

            {/* Button area */}
            <div className="flex flex-row sm:flex-col gap-2 justify-end sm:justify-start sm:items-end">

              {/* Start */}
              <div className={showStart ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-xs text-emerald-400 border-emerald-500/40 hover:bg-emerald-500/10 hover:border-emerald-500/60"
                  disabled={pending !== null || isActive}
                  onClick={() => run("start", startBot)}>
                  <Play className="w-3.5 h-3.5" />
                  {pending === "start" ? "Starting…" : isCrashed ? "Restart Bot" : "Start Bot"}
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

              {/* Stop */}
              <div className={showStop ? "block" : "hidden"}>
                <Button size="sm" variant="outline"
                  className="gap-1.5 text-gray-300 border-gray-500/30 hover:bg-gray-500/10 hover:border-gray-500/50 text-xs"
                  disabled={pending !== null}
                  onClick={() => run("stop", () => sendControl("stop"))}>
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
            All 5 icons always rendered — shown/hidden via className.
          */}
          <div className={`mt-3 text-xs rounded px-3 py-2 flex items-start gap-2 ${MSG_CLASSES[msgType]}`}>
            <span className="shrink-0 mt-0.5 w-3.5 h-3.5 flex items-center justify-center">
              <WifiOff      className={`w-3.5 h-3.5 ${msgIconKind === "wifi-off" ? "block" : "hidden"}`} />
              <Loader2      className={`w-3.5 h-3.5 animate-spin ${msgIconKind === "loader" ? "block" : "hidden"}`} />
              <Square       className={`w-3 h-3 ${msgIconKind === "square"   ? "block" : "hidden"}`} />
              <Pause        className={`w-3 h-3 ${msgIconKind === "pause"    ? "block" : "hidden"}`} />
              <AlertTriangle className={`w-3.5 h-3.5 ${msgIconKind === "alert"  ? "block" : "hidden"}`} />
            </span>
            <div className="flex-1 min-w-0">
              <span className="whitespace-pre-wrap break-words">{msgText}</span>

              {/* Startup phase progress (shown during CONNECTING) */}
              <div className={`mt-1 ${isConnecting && runtime?.startup_log && runtime.startup_log.length > 0 ? "block" : "hidden"}`}>
                <div className="text-[10px] text-amber-400/60 mt-1">
                  {runtime?.startup_log?.slice(-3).map((entry, i) => (
                    <div key={i}>✓ {entry.detail || entry.phase}</div>
                  ))}
                </div>
              </div>

              {/* Crash traceback toggle */}
              <div className={`mt-2 ${isCrashed && hasTraceback ? "block" : "hidden"}`}>
                <button
                  className="flex items-center gap-1 text-[10px] text-red-400/70 hover:text-red-400 transition-colors"
                  onClick={() => setShowTraceback(p => !p)}>
                  {showTraceback
                    ? <><ChevronUp className="w-3 h-3" /> Hide traceback</>
                    : <><ChevronDown className="w-3 h-3" /> Show full traceback</>}
                </button>
                <div className={showTraceback ? "block" : "hidden"}>
                  <pre className="mt-2 text-[9px] leading-relaxed text-red-300/60 bg-red-950/30 border border-red-900/30 rounded p-2 overflow-x-auto max-h-48 whitespace-pre-wrap break-all">
                    {runtime?.startup_traceback ?? ""}
                  </pre>
                </div>
              </div>
            </div>
          </div>

          {/* Startup phase log — shown during CONNECTING */}
          <div className={`mt-2 ${isConnecting ? "block" : "hidden"}`}>
            <div className="text-[10px] text-muted-foreground px-1">
              Startup progress:
              {runtime?.startup_log?.slice(-8).map((entry, i) => (
                <span key={i} className="ml-2 text-amber-400/50">{entry.phase}</span>
              ))}
            </div>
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
