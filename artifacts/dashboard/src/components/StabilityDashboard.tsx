import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Activity, AlertTriangle, CheckCircle2, Clock,
  Heart, RefreshCw, Shield, ShieldAlert, ShieldOff,
  Wifi, WifiOff, Zap, ZapOff,
} from "lucide-react";
import { formatDistanceToNow } from "date-fns";

// ── Types ──────────────────────────────────────────────────────────────────────

interface ComponentStatus {
  status:               "ok" | "degraded" | "critical" | "unknown";
  last_ok_at?:          string | null;
  failures?:            number;
  consecutive_failures?: number;
  reconnect_attempts?:  number;
  last_reconnect_at?:   string | null;
  last_reconnect_ok?:   boolean | null;
  last_sync_at?:        string | null;
  latency_ms?:          number | null;
  sync_age_ms?:         number | null;
  stale?:               boolean;
  detail?:              string;
}

interface HeartbeatData {
  bot_alive:        boolean;
  watchdog_alive:   boolean;
  mt5_alive:        boolean;
  bridge_alive:     boolean;
  telegram_alive:   boolean;
  engine_alive:     boolean;
  last_heartbeat:   string | null;
  heartbeat_age_ms: number | null;
  heartbeat_stale:  boolean;
  cycle_count:      number;
  uptime_seconds:   number;
}

export interface StabilityData {
  safe_mode:              boolean;
  safe_mode_reason:       string | null;
  safe_mode_activated_at: string | null;
  safe_mode_auto_clear_at: string | null;
  components: {
    watchdog:       ComponentStatus;
    mt5:            ComponentStatus;
    bridge:         ComponentStatus;
    telegram:       ComponentStatus;
    trading_engine: ComponentStatus;
  };
  heartbeat:                HeartbeatData;
  uptime_since:             string | null;
  total_reconnect_attempts: number;
  cycle_count:              number;
  last_updated:             string | null;
}

interface Props {
  data:          StabilityData | null;
  onClearSafeMode: () => Promise<{ success: boolean; error?: string }>;
}

// ── Helpers ────────────────────────────────────────────────────────────────────

function statusColor(status: string) {
  switch (status) {
    case "ok":       return "text-emerald-400";
    case "degraded": return "text-amber-400";
    case "critical": return "text-red-400";
    default:         return "text-gray-400";
  }
}

function statusBg(status: string) {
  switch (status) {
    case "ok":       return "bg-emerald-500/10 border-emerald-500/20 text-emerald-400";
    case "degraded": return "bg-amber-500/10  border-amber-500/20  text-amber-400";
    case "critical": return "bg-red-500/10    border-red-500/20    text-red-400";
    default:         return "bg-gray-500/10   border-gray-500/20   text-gray-400";
  }
}

function statusDot(status: string) {
  switch (status) {
    case "ok":       return "bg-emerald-500";
    case "degraded": return "bg-amber-400";
    case "critical": return "bg-red-500 animate-pulse";
    default:         return "bg-gray-500";
  }
}

function fmtAgo(ts: string | null | undefined): string {
  if (!ts) return "—";
  try {
    return formatDistanceToNow(new Date(ts), { addSuffix: true });
  } catch {
    return ts;
  }
}

function fmtUptime(seconds: number): string {
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m ${s}s`;
}

// ── Component Row ──────────────────────────────────────────────────────────────

function ComponentRow({
  icon: Icon,
  name,
  comp,
  extra,
}: {
  icon: React.ElementType;
  name: string;
  comp: ComponentStatus;
  extra?: React.ReactNode;
}) {
  const status = comp.status ?? "unknown";
  return (
    <div className="flex items-start gap-3 py-2.5 border-b border-border/20 last:border-0">
      <div className={`mt-0.5 shrink-0 ${statusColor(status)}`}>
        <Icon className="w-4 h-4" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-foreground">{name}</span>
          <span className={`inline-flex items-center gap-1 text-[10px] font-mono px-1.5 py-0 rounded border ${statusBg(status)}`}>
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${statusDot(status)}`} />
            {status.toUpperCase()}
          </span>
          {extra}
        </div>
        {comp.detail && (
          <div className="text-[11px] text-muted-foreground mt-0.5 truncate">{comp.detail}</div>
        )}
      </div>
    </div>
  );
}

// ── Heartbeat Pulse ────────────────────────────────────────────────────────────

function HeartbeatPulse({ alive, label }: { alive: boolean; label: string }) {
  return (
    <div className={`flex items-center gap-1.5 text-[11px] font-mono ${alive ? "text-emerald-400" : "text-gray-500"}`}>
      <span className={`w-2 h-2 rounded-full shrink-0 ${alive ? "bg-emerald-500 animate-pulse" : "bg-gray-600"}`} />
      {label}
    </div>
  );
}

// ── Main Component ─────────────────────────────────────────────────────────────

export default function StabilityDashboard({ data, onClearSafeMode }: Props) {
  const [clearing, setClearing] = useState(false);

  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Stability Monitor
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-32 w-full" /></CardContent>
      </Card>
    );
  }

  const { safe_mode, safe_mode_reason, safe_mode_activated_at, safe_mode_auto_clear_at,
          components, heartbeat, total_reconnect_attempts, cycle_count, last_updated } = data;

  const handleClearSafeMode = async () => {
    setClearing(true);
    try {
      await onClearSafeMode();
    } finally {
      setClearing(false);
    }
  };

  const hbAge = heartbeat.heartbeat_age_ms;
  const hbAgeStr = hbAge != null
    ? hbAge < 60_000 ? `${Math.round(hbAge / 1000)}s ago`
    : hbAge < 3600_000 ? `${Math.round(hbAge / 60_000)}m ago`
    : `${Math.round(hbAge / 3600_000)}h ago`
    : "—";

  return (
    <div className="space-y-4">

      {/*
        Safe Mode Alert — always rendered, shown via className.
        {safe_mode && <div>} before <Card> is a conditional sibling
        that causes insertBefore when safe_mode first becomes true.
      */}
      <div className={safe_mode
        ? "flex items-start gap-3 px-4 py-3 rounded-md border border-red-500/40 bg-red-500/8 text-red-400"
        : "hidden"}>
        <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5 animate-pulse" />
        <div className="flex-1 min-w-0">
          <div className="font-bold text-sm mb-0.5">⚡ SAFE MODE ACTIVE — New operations blocked</div>
          <div className={safe_mode_reason ? "text-xs text-red-300/80 mb-1" : "hidden"}>{safe_mode_reason}</div>
          <div className="text-[11px] text-red-400/60 flex flex-wrap gap-x-4">
            <span className={safe_mode_activated_at ? "" : "hidden"}>Activated: {fmtAgo(safe_mode_activated_at)}</span>
            <span className={safe_mode_auto_clear_at ? "" : "hidden"}>Auto-clear: {fmtAgo(safe_mode_auto_clear_at)}</span>
          </div>
        </div>
        <Button
          size="sm"
          variant="outline"
          className="border-red-500/40 text-red-400 hover:bg-red-500/20 text-xs h-7 shrink-0"
          onClick={handleClearSafeMode}
          disabled={clearing}
        >
          {clearing ? <RefreshCw className="w-3 h-3 animate-spin" /> : "Clear"}
        </Button>
      </div>

      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Shield className="w-3.5 h-3.5" /> Stability Monitor
          </CardTitle>
          <div className="flex items-center gap-3">
            {safe_mode ? (
              <Badge variant="outline" className="text-[10px] border-red-500/30 bg-red-500/10 text-red-400 px-1.5">
                ⚡ SAFE MODE
              </Badge>
            ) : (
              <Badge variant="outline" className="text-[10px] border-emerald-500/30 bg-emerald-500/10 text-emerald-400 px-1.5">
                ✓ Stable
              </Badge>
            )}
            {last_updated && (
              <span className="text-[10px] text-muted-foreground">{fmtAgo(last_updated)}</span>
            )}
          </div>
        </CardHeader>

        <CardContent>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

            {/* Left: Component Health */}
            <div>
              <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2 flex items-center gap-1.5">
                <Activity className="w-3 h-3" /> Component Health
              </div>

              <div className="space-y-0">
                <ComponentRow
                  icon={Zap}
                  name="Watchdog"
                  comp={components.watchdog}
                  extra={
                    components.watchdog.failures ? (
                      <span className="text-[10px] text-amber-400">
                        {components.watchdog.failures} failure(s)
                      </span>
                    ) : undefined
                  }
                />
                <ComponentRow
                  icon={components.trading_engine.status === "ok" ? Activity : AlertTriangle}
                  name="Trading Engine"
                  comp={components.trading_engine}
                  extra={
                    components.trading_engine.consecutive_failures ? (
                      <span className="text-[10px] text-red-400">
                        {components.trading_engine.consecutive_failures} consecutive fail(s)
                      </span>
                    ) : undefined
                  }
                />
                <ComponentRow
                  icon={components.mt5.status === "ok" ? Wifi : WifiOff}
                  name="MT5 Connection"
                  comp={components.mt5}
                  extra={
                    (components.mt5.reconnect_attempts ?? 0) > 0 ? (
                      <span className="text-[10px] text-amber-400">
                        {components.mt5.reconnect_attempts} reconnect(s)
                      </span>
                    ) : undefined
                  }
                />
                <ComponentRow
                  icon={components.bridge.stale ? WifiOff : Wifi}
                  name="MT5 Bridge"
                  comp={components.bridge}
                  extra={
                    components.bridge.latency_ms != null ? (
                      <span className="text-[10px] text-muted-foreground">
                        {Math.round(components.bridge.latency_ms as number)} ms
                      </span>
                    ) : undefined
                  }
                />
                <ComponentRow
                  icon={components.telegram.status === "ok" ? CheckCircle2 : AlertTriangle}
                  name="Telegram"
                  comp={components.telegram}
                  extra={
                    (components.telegram.failures ?? 0) > 0 ? (
                      <span className="text-[10px] text-amber-400">
                        {components.telegram.failures} failure(s)
                      </span>
                    ) : undefined
                  }
                />
              </div>
            </div>

            {/* Right: Heartbeat + Metrics */}
            <div className="space-y-4">

              {/* Heartbeat */}
              <div>
                <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2 flex items-center gap-1.5">
                  <Heart className="w-3 h-3" /> Heartbeat
                  {heartbeat.heartbeat_stale && (
                    <Badge variant="outline" className="text-[9px] border-amber-500/30 text-amber-400 bg-amber-500/10 ml-auto">
                      STALE
                    </Badge>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 p-3 rounded-md bg-background/40 border border-border/30">
                  <HeartbeatPulse alive={heartbeat.bot_alive}      label="Bot Alive" />
                  <HeartbeatPulse alive={heartbeat.watchdog_alive} label="Watchdog" />
                  <HeartbeatPulse alive={heartbeat.mt5_alive}      label="MT5 Alive" />
                  <HeartbeatPulse alive={heartbeat.bridge_alive}   label="Bridge" />
                  <HeartbeatPulse alive={heartbeat.telegram_alive} label="Telegram" />
                  <HeartbeatPulse alive={heartbeat.engine_alive}   label="Engine" />
                </div>

                <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground mt-1.5">
                  <Clock className="w-3 h-3 shrink-0" />
                  Last heartbeat: <span className={heartbeat.heartbeat_stale ? "text-amber-400" : ""}>{hbAgeStr}</span>
                </div>
              </div>

              {/* Stats grid */}
              <div>
                <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2 flex items-center gap-1.5">
                  <Activity className="w-3 h-3" /> Metrics
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="p-2.5 rounded bg-background/40 border border-border/30">
                    <div className="text-[10px] text-muted-foreground mb-1">Uptime</div>
                    <div className="text-sm font-semibold font-mono text-foreground">
                      {fmtUptime(heartbeat.uptime_seconds)}
                    </div>
                  </div>
                  <div className="p-2.5 rounded bg-background/40 border border-border/30">
                    <div className="text-[10px] text-muted-foreground mb-1">Cycles</div>
                    <div className="text-sm font-semibold font-mono text-foreground">{cycle_count}</div>
                  </div>
                  <div className="p-2.5 rounded bg-background/40 border border-border/30">
                    <div className="text-[10px] text-muted-foreground mb-1">MT5 Reconnects</div>
                    <div className={`text-sm font-semibold font-mono ${total_reconnect_attempts > 0 ? "text-amber-400" : "text-foreground"}`}>
                      {total_reconnect_attempts}
                    </div>
                  </div>
                  <div className="p-2.5 rounded bg-background/40 border border-border/30">
                    <div className="text-[10px] text-muted-foreground mb-1">Bridge Latency</div>
                    <div className="text-sm font-semibold font-mono text-foreground">
                      {components.bridge.latency_ms != null
                        ? `${Math.round(components.bridge.latency_ms as number)} ms`
                        : "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded bg-background/40 border border-border/30 col-span-2">
                    <div className="text-[10px] text-muted-foreground mb-1">Last Bridge Sync</div>
                    <div className={`text-sm font-semibold font-mono ${components.bridge.stale ? "text-amber-400" : "text-foreground"}`}>
                      {components.bridge.stale ? "⚠ " : ""}{fmtAgo(components.bridge.last_sync_at)}
                    </div>
                  </div>
                </div>
              </div>

            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
