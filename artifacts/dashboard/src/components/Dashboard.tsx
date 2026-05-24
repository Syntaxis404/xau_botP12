// ─────────────────────────────────────────────────────────────────────────────
// Dashboard — lean orchestrator.
//
// Architecture:
//  · State comes entirely from the Zustand store (no local hook).
//  · BotControls subscribes to the store directly (no props).
//  · Heavy analytics panels are lazy-loaded + wrapped in Suspense.
//  · ALL panels are wrapped in ErrorBoundary (safe-mode: crash = disable only).
//  · Every conditional render uses className (block/hidden) — never adjacent
//    {condition && <Element>} siblings. This eliminates insertBefore errors.
// ─────────────────────────────────────────────────────────────────────────────

import { useMemo, memo, lazy, Suspense } from "react";
import { useShallow } from "zustand/react/shallow";
import { useBotStore } from "@/store/botStore";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AlertTriangle, ArrowDownRight, ArrowUpRight,
  Clock, ActivitySquare, RefreshCcw, Timer, WifiOff,
} from "lucide-react";
import { format } from "date-fns";

import BotControls          from "./BotControls";
import SetupWizard          from "./SetupWizard";
import Mt5StatusCard        from "./Mt5Status";
import EnvHealthCard        from "./EnvHealth";
import ActivityTimeline     from "./ActivityTimeline";
import RiskDashboard        from "./RiskDashboard";
import SignalQualityCard    from "./SignalQualityCard";
import StabilityDashboard   from "./StabilityDashboard";
import AdaptiveStatus       from "./AdaptiveStatus";
import AiStatus             from "./AiStatus";
import ErrorBoundary        from "./ErrorBoundary";
import CycleDecisionPanel   from "./CycleDecisionPanel";

// ── Lazy-loaded heavy panels ───────────────────────────────────────────────────
// Each panel is an independent module. A crash in one won't affect others.

const AnalyticsDashboard         = lazy(() => import("./AnalyticsDashboard"));
const ForwardTestingPanel        = lazy(() => import("./ForwardTestingPanel"));
const AiCalibrationPanel         = lazy(() => import("./AiCalibrationPanel"));
const TradeQualityPanel          = lazy(() => import("./TradeQualityPanel"));
const OvertradingPanel           = lazy(() => import("./OvertradingPanel"));
const AdaptiveOptimizationPanel  = lazy(() => import("./AdaptiveOptimizationPanel"));
const ExecutionAnalyticsPanel    = lazy(() => import("./ExecutionAnalyticsPanel"));

// ── Helpers (stable module-level — never cause re-renders) ────────────────────

const getHealthColor = (health?: string) => {
  switch (health) {
    case "healthy":    return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
    case "paused":     return "bg-amber-500/10  text-amber-400  border-amber-500/20";
    case "degraded":   return "bg-amber-500/10  text-amber-400  border-amber-500/20";
    case "critical":   return "bg-red-500/10    text-red-400    border-red-500/20";
    case "recovering": return "bg-blue-500/10   text-blue-400   border-blue-500/20";
    case "stopped":    return "bg-gray-500/10   text-gray-400   border-gray-500/20";
    default:           return "bg-gray-500/10   text-gray-400   border-gray-500/20";
  }
};

const pnlColor = (val: number) =>
  val > 0 ? "text-emerald-400" : val < 0 ? "text-red-400" : "text-gray-400";

const usd = (val?: number | null) => {
  if (val == null) return "--";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: 2,
  }).format(val);
};

// Panel skeleton — used in Suspense fallbacks
const PanelSkeleton = () => (
  <Card className="border-border/50 bg-card/50 shadow-none">
    <CardContent className="pt-6">
      <Skeleton className="h-32 w-full" />
    </CardContent>
  </Card>
);

// ── Memoised panel wrappers ────────────────────────────────────────────────────
// React.memo ensures panels only re-render when their specific props change,
// not every time Dashboard re-renders from a polling update.

const MemoSetupWizard        = memo(SetupWizard);
const MemoEnvHealthCard      = memo(EnvHealthCard);
const MemoStabilityDashboard = memo(StabilityDashboard);
const MemoActivityTimeline   = memo(ActivityTimeline);
const MemoRiskDashboard      = memo(RiskDashboard);
const MemoSignalQualityCard  = memo(SignalQualityCard);
const MemoAdaptiveStatus     = memo(AdaptiveStatus);
const MemoAiStatus           = memo(AiStatus);
const MemoMt5StatusCard      = memo(Mt5StatusCard);
const MemoCycleDecisionPanel = memo(CycleDecisionPanel);

// ── Dashboard ─────────────────────────────────────────────────────────────────

export default function Dashboard() {
  // Selective Zustand subscriptions.
  // useShallow batches the selection into one subscription so Dashboard only
  // re-renders when any of these specific values change — not on every store update.
  const {
    runtime, trades, strategyResp, cooldown, risk, riskConfig, market,
    setup, mt5Status, envHealth, activityLog, signalQuality, stability,
    analytics, backtest, adaptive, aiState,
    forwardTesting, calibration, tradeQuality, overtrading, optimization, execAnalytics,
    cycleDecision,
    lastRefreshed, isOffline,
  } = useBotStore(useShallow(s => ({
    runtime: s.runtime, trades: s.trades, strategyResp: s.strategyResp,
    cooldown: s.cooldown, risk: s.risk, riskConfig: s.riskConfig, market: s.market,
    setup: s.setup, mt5Status: s.mt5Status, envHealth: s.envHealth,
    activityLog: s.activityLog, signalQuality: s.signalQuality, stability: s.stability,
    analytics: s.analytics, backtest: s.backtest, adaptive: s.adaptive, aiState: s.aiState,
    forwardTesting: s.forwardTesting, calibration: s.calibration,
    tradeQuality: s.tradeQuality, overtrading: s.overtrading,
    optimization: s.optimization, execAnalytics: s.execAnalytics,
    cycleDecision: s.cycleDecision,
    lastRefreshed: s.lastRefreshed, isOffline: s.isOffline,
  })));

  // Stable action references — never change after mount
  const saveSetup          = useBotStore(s => s.saveSetup);
  const validateSetup      = useBotStore(s => s.validateSetup);
  const checkMt5           = useBotStore(s => s.checkMt5);
  const updateRiskConfig   = useBotStore(s => s.updateRiskConfig);
  const clearSafeMode      = useBotStore(s => s.clearSafeMode);
  const runBacktest        = useBotStore(s => s.runBacktest);
  const runCalibration     = useBotStore(s => s.runCalibration);
  const runOptimization    = useBotStore(s => s.runOptimization);
  const refreshForwardTest = useBotStore(s => s.refreshForwardTesting);

  // Stable computed booleans
  const hasData      = !!(runtime || trades || market);
  const showTopBanner = isOffline && !runtime;
  const showBotBanner = isOffline && !!runtime;
  const showCooldown  = !!cooldown?.active;
  const showClosed    = !!(trades && trades.closed_trades.length > 0);

  const strategies = useMemo(() => strategyResp?.strategies ?? null, [strategyResp]);

  if (import.meta.env.DEV) {
    // Dev-only render log — helps trace excessive re-renders
    console.debug("[Dashboard] render", { hasData, isOffline });
  }

  return (
    <div className="min-h-screen bg-background text-foreground pb-12 font-mono selection:bg-primary/30">

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <header className="sticky top-0 z-50 border-b border-border bg-background/95 backdrop-blur">
        <div className="container mx-auto px-4 h-12 flex items-center justify-between gap-4">

          <div className="flex items-center gap-3">
            <h1 className="text-base font-bold tracking-tight">XAUUSD Bot</h1>

            {/* Badge slot — always one ternary: stable sibling */}
            {runtime ? (
              <Badge variant="outline"
                className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${getHealthColor(runtime.health)}`}>
                {runtime.health}
              </Badge>
            ) : (
              <Skeleton className="h-5 w-20" />
            )}

            {/* Status text — always rendered, className controls visibility */}
            <span className={`text-xs text-muted-foreground hidden sm:inline ${runtime ? "" : "invisible pointer-events-none"}`}>
              {runtime?.status ?? ""}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs text-muted-foreground">
            <span className={`flex items-center gap-1 ${runtime ? "" : "hidden"}`}>
              <Clock className="w-3 h-3" /> {runtime?.uptime ?? ""}
            </span>
            <span className="flex items-center gap-1">
              <RefreshCcw className="w-3 h-3" />
              {lastRefreshed ? format(lastRefreshed, "HH:mm:ss") : "--:--:--"}
            </span>
          </div>
        </div>
      </header>

      <main className="container mx-auto px-4 pt-5">
        <div className="space-y-4">

          {/*
            ── Offline banners ──────────────────────────────────────────────────
            Always rendered — visibility via className.
            Never {cond && <div>} adjacent siblings: they shift sibling indices
            and cause React insertBefore reconciliation errors.
          */}
          <div className={showTopBanner
            ? "flex items-center gap-3 px-4 py-3 rounded-md border border-amber-500/30 bg-amber-500/5 text-amber-400 text-sm"
            : "hidden"}>
            <ActivitySquare className="w-4 h-4 shrink-0" />
            <span>API unreachable — the bot data server may be starting up. Controls below are still available.</span>
          </div>

          {/* ── Setup Wizard ──────────────────────────────────────────────── */}
          <MemoSetupWizard setup={setup} onSave={saveSetup} onValidate={validateSetup} />

          {/* ── Bot Controls — subscribes to store directly, no props ──────── */}
          <ErrorBoundary label="BotControls">
            <BotControls />
          </ErrorBoundary>

          {/* ── Python Environment Health ──────────────────────────────────── */}
          <ErrorBoundary label="EnvHealth">
            <MemoEnvHealthCard envHealth={envHealth} />
          </ErrorBoundary>

          {/* ── Stability Monitor ─────────────────────────────────────────── */}
          <ErrorBoundary label="StabilityDashboard">
            <MemoStabilityDashboard data={stability} onClearSafeMode={clearSafeMode} />
          </ErrorBoundary>

          {/* ── Activity Timeline ─────────────────────────────────────────── */}
          <ErrorBoundary label="ActivityTimeline">
            <MemoActivityTimeline events={activityLog} />
          </ErrorBoundary>

          {/*
            ── Main data grid ────────────────────────────────────────────────
            Always rendered — hidden via className when no data yet.
          */}
          <div className={hasData ? "space-y-4" : "hidden"}>

            {/* ── Price / Performance / Risk row ───────────────────────── */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">

              {/* Live Price */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-start justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Live Market · XAUUSD</CardTitle>
                  {/*
                    Stale badge — always rendered, className controls visibility.
                    Previously: {market?._stale && <Badge>} caused insertBefore
                    because it added/removed a child from the flex header.
                  */}
                  <Badge variant="outline"
                    className={`text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px] ${market?._stale ? "visible" : "invisible pointer-events-none"}`}>
                    STALE
                  </Badge>
                </CardHeader>
                <CardContent>
                  {market ? (
                    <div className="flex flex-col sm:flex-row sm:items-end gap-5">
                      <div>
                        <div className="text-5xl font-bold tracking-tight text-white">
                          {market.price.toFixed(2)}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 mt-2">
                          <Badge variant="outline" className="bg-primary/10 text-primary border-primary/20 text-[10px]">
                            {market.regime?.label ?? market.regime?.regime ?? "Unknown"}
                          </Badge>
                          <span className="text-xs border border-border px-2 py-0.5 rounded flex items-center gap-0.5">
                            1H {market.trend_1h === "Bullish"
                              ? <ArrowUpRight className="w-3 h-3 text-emerald-400" />
                              : <ArrowDownRight className="w-3 h-3 text-red-400" />}
                            <span className={market.trend_1h === "Bullish" ? "text-emerald-400" : "text-red-400"}>
                              {market.trend_1h}
                            </span>
                          </span>
                          <span className="text-xs border border-border px-2 py-0.5 rounded flex items-center gap-0.5">
                            15M {market.trend_15m === "Bullish"
                              ? <ArrowUpRight className="w-3 h-3 text-emerald-400" />
                              : <ArrowDownRight className="w-3 h-3 text-red-400" />}
                            <span className={market.trend_15m === "Bullish" ? "text-emerald-400" : "text-red-400"}>
                              {market.trend_15m}
                            </span>
                          </span>
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-x-8 gap-y-2 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs">RSI (5m)</div>
                          <div className={`font-semibold ${market.rsi_5m < 30 ? "text-emerald-400" : market.rsi_5m > 70 ? "text-red-400" : ""}`}>
                            {market.rsi_5m.toFixed(1)}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">ATR</div>
                          <div className="font-semibold">{market.atr.toFixed(2)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">EMA 50/1h</div>
                          <div className="font-semibold">{market.ema50_1h.toFixed(2)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">EMA 200/1h</div>
                          <div className="font-semibold">{market.ema200_1h.toFixed(2)}</div>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <Skeleton className="h-28 w-full" />
                  )}
                </CardContent>
              </Card>

              {/* P&L Summary */}
              <Card className="border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Performance</CardTitle>
                </CardHeader>
                <CardContent>
                  {trades ? (
                    <div className="space-y-4">
                      <div>
                        <div className="text-xs text-muted-foreground mb-1">Total P&L</div>
                        <div className={`text-3xl font-bold ${pnlColor(trades.total_pnl_usd)}`}>
                          {trades.total_pnl_usd >= 0 ? "+" : ""}{usd(trades.total_pnl_usd)}
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-2 text-sm border-t border-border/30 pt-3">
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Win Rate</div>
                          <div className="font-semibold">{trades.win_rate.toFixed(1)}%</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">W / L</div>
                          <div className="font-semibold">
                            <span className="text-emerald-400">{trades.wins}</span>
                            {" / "}
                            <span className="text-red-400">{trades.losses}</span>
                          </div>
                        </div>
                      </div>
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* Risk Engine */}
              <Card className="border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Risk Engine</CardTitle>
                </CardHeader>
                <CardContent>
                  {risk ? (
                    <div className="space-y-3">
                      <div className={`p-2 rounded text-xs flex items-center gap-2 border ${
                        risk.safe_mode
                          ? "bg-red-500/10 border-red-500/20 text-red-400"
                          : risk.blocked
                            ? "bg-amber-500/10 border-amber-500/20 text-amber-400"
                            : "bg-emerald-500/10 border-emerald-500/20 text-emerald-400"
                      }`}>
                        <span className="font-bold">
                          {risk.safe_mode ? "⚡ SAFE MODE" : risk.blocked ? "⛔ BLOCKED" : "✓ ALLOWED"}
                        </span>
                        {/*
                          Reason span — always rendered; hidden via className.
                          Previously: {cond && <span>} added a sibling dynamically.
                        */}
                        <span className={`opacity-75 truncate ${(risk.safe_mode || risk.blocked) ? "" : "hidden"}`}>
                          {risk.block_reason ?? risk.safe_mode_reason ?? ""}
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-y-2 gap-x-2 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs">Daily P&L</div>
                          <div className={pnlColor(risk.daily_pnl)}>{usd(risk.daily_pnl)}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Trades Today</div>
                          <div className="text-gray-300">{risk.trades_today}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Loss Streak</div>
                          <div className={risk.consecutive_losses > 0 ? "text-amber-400" : "text-gray-300"}>
                            {risk.consecutive_losses} / {risk.max_consecutive_losses ?? riskConfig?.max_consecutive_losses ?? "—"}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs">Session</div>
                          <div className={risk.session_blocked ? "text-amber-400" : "text-gray-300"}>
                            {risk.session_name ?? "—"}
                          </div>
                        </div>
                      </div>
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

            </div>

            {/*
              ── Cooldown — always rendered, shown/hidden via className ───────
              Removing from grid prevents the conditional-grid-child insertBefore.
            */}
            <div className={showCooldown ? "block" : "hidden"}>
              <Card className="border-amber-500/30 bg-amber-500/5 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-center justify-between">
                  <CardTitle className="text-xs text-amber-400 uppercase tracking-widest">Cooldown Active</CardTitle>
                  <Timer className="w-4 h-4 text-amber-400" />
                </CardHeader>
                <CardContent className="text-sm">
                  <div className="text-amber-300/90 mb-1">{cooldown?.reason}</div>
                  <div className="text-xs text-amber-500/70">
                    Expires: {cooldown?.expires_at
                      ? new Date(cooldown.expires_at).toLocaleTimeString()
                      : "unknown"}
                  </div>
                </CardContent>
              </Card>
            </div>

            {/* Advanced Risk Dashboard */}
            <ErrorBoundary label="RiskDashboard">
              <MemoRiskDashboard risk={risk} riskConfig={riskConfig} onSaveConfig={updateRiskConfig} />
            </ErrorBoundary>

            {/* Signal Entry Filters */}
            <ErrorBoundary label="SignalQuality">
              <MemoSignalQualityCard data={signalQuality} />
            </ErrorBoundary>

            {/* Latest Cycle Decision — live signal score, spread, volatility, rejection reason */}
            <ErrorBoundary label="CycleDecisionPanel">
              <MemoCycleDecisionPanel data={cycleDecision} />
            </ErrorBoundary>

            {/* Adaptive Engine */}
            <ErrorBoundary label="AdaptiveStatus">
              <MemoAdaptiveStatus data={adaptive} />
            </ErrorBoundary>

            {/* AI Engine */}
            <ErrorBoundary label="AiStatus">
              <MemoAiStatus data={aiState} />
            </ErrorBoundary>

            {/* ── Second grid row ──────────────────────────────────────── */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">

              {/* Strategies */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-start justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Strategies</CardTitle>
                  {/*
                    Active strategy badge — always rendered, className controls visibility.
                    Previously: {strategyResp?.active_strategy && <Badge>} caused
                    insertBefore when the badge appeared/disappeared in the flex header.
                  */}
                  <Badge variant="outline"
                    className={`bg-primary/10 text-primary border-primary/20 text-[10px] ${strategyResp?.active_strategy ? "visible" : "invisible pointer-events-none"}`}>
                    Active: {strategyResp?.active_strategy?.replace(/_/g, " ") ?? ""}
                  </Badge>
                </CardHeader>
                <CardContent>
                  {strategies ? (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      {Object.entries(strategies).map(([key, data]) => (
                        <div key={key} className="border border-border/50 rounded-md p-3 bg-background/40">
                          <div className="flex items-center justify-between mb-2">
                            <div className="text-xs font-semibold truncate pr-2">{data.display_name ?? key.replace(/_/g, " ")}</div>
                            <div className={`w-2 h-2 rounded-full shrink-0 ${data.effectively_enabled ? "bg-emerald-500" : "bg-gray-600"}`} />
                          </div>
                          <div className={`text-lg font-bold mb-1 ${pnlColor(data.total_pnl_usd)}`}>
                            {usd(data.total_pnl_usd)}
                          </div>
                          <div className="text-xs text-muted-foreground">
                            W <span className="text-emerald-400">{data.wins}</span>{" "}
                            L <span className="text-red-400">{data.losses}</span>
                            {/* Win rate — always rendered; className controls visibility */}
                            <span className={`ml-2 text-gray-500 ${data.win_rate != null ? "" : "hidden"}`}>
                              ({data.win_rate?.toFixed(0) ?? ""}%)
                            </span>
                          </div>
                          {/* Auto-disabled label — always rendered; className controls */}
                          <div className={`text-[10px] text-amber-400 mt-1 ${data.auto_disabled ? "" : "hidden"}`}>
                            Auto-disabled
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                  {/* Strategy reason — always rendered; className controls visibility */}
                  <div className={`mt-3 text-xs text-muted-foreground border-t border-border/30 pt-2 leading-relaxed ${strategyResp?.last_selection_reason ? "" : "hidden"}`}>
                    {strategyResp?.last_selection_reason ?? ""}
                  </div>
                </CardContent>
              </Card>

              {/* Open Positions */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2 flex flex-row items-center justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Open Positions</CardTitle>
                  <Badge variant="secondary" className="text-xs">{trades?.open_trades?.length ?? 0}</Badge>
                </CardHeader>
                <CardContent>
                  {trades ? (
                    trades.open_trades.length > 0 ? (
                      <div className="space-y-2 max-h-[260px] overflow-y-auto pr-1 custom-scrollbar">
                        {trades.open_trades.map(trade => (
                          <div key={trade.id}
                            className="flex items-center justify-between p-2.5 border border-border/50 rounded bg-background/40 text-sm">
                            <div className="flex items-center gap-2.5">
                              <span className={`font-bold px-1.5 py-0.5 rounded text-[10px] ${trade.direction === "BUY" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                                {trade.direction}
                              </span>
                              <div>
                                <div className="font-medium">{trade.lot_size} lot @ {trade.entry_price.toFixed(2)}</div>
                                <div className="text-xs text-muted-foreground">
                                  {trade.strategy.replace(/_/g, " ")} &bull; score {trade.quality_score}
                                </div>
                              </div>
                            </div>
                            <div className={`font-bold text-right ${pnlColor(trade.pnl_usd)}`}>
                              {usd(trade.pnl_usd)}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="text-center py-8 text-muted-foreground text-xs border border-dashed border-border/40 rounded">
                        No open positions
                      </div>
                    )
                  ) : <Skeleton className="h-28 w-full" />}
                </CardContent>
              </Card>

              {/* System Health */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">System Health</CardTitle>
                </CardHeader>
                <CardContent>
                  {runtime ? (
                    <div className="space-y-3">
                      <div className="grid grid-cols-4 gap-3 text-sm">
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Restarts</div>
                          <div className="font-semibold text-lg">{runtime.restart_count}</div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Crashes</div>
                          <div className={`font-semibold text-lg ${runtime.total_crashes > 0 ? "text-amber-400" : ""}`}>
                            {runtime.total_crashes}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Consec. Fails</div>
                          <div className={`font-semibold text-lg ${runtime.consecutive_failures > 0 ? "text-red-400" : ""}`}>
                            {runtime.consecutive_failures}
                          </div>
                        </div>
                        <div>
                          <div className="text-muted-foreground text-xs mb-1">Last Healthy</div>
                          <div className="text-xs text-gray-300 mt-1">
                            {runtime.last_healthy_at
                              ? format(new Date(runtime.last_healthy_at), "MM/dd HH:mm")
                              : "Never"}
                          </div>
                        </div>
                      </div>
                      {/*
                        Crash reason — always rendered; className controls visibility.
                        Previously: {runtime.last_crash_reason && <div>} added a
                        sibling dynamically inside space-y-3, causing insertBefore.
                      */}
                      <div className={`p-2.5 bg-red-500/10 border border-red-500/20 rounded text-xs ${runtime.last_crash_reason ? "" : "hidden"}`}>
                        <div className="flex items-center gap-2 text-red-400 mb-1">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          <span className="font-bold uppercase tracking-wider">Last Crash</span>
                          <span className={`opacity-60 ml-auto ${runtime.last_crash_at ? "" : "hidden"}`}>
                            {runtime.last_crash_at ? format(new Date(runtime.last_crash_at), "MM/dd HH:mm") : ""}
                          </span>
                        </div>
                        <div className="text-red-300/80 font-mono break-all line-clamp-2">
                          {runtime.last_crash_reason ?? ""}
                        </div>
                      </div>
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* Recovery Events */}
              <Card className="lg:col-span-2 border-border/50 bg-card/50 shadow-none">
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Recovery Events</CardTitle>
                </CardHeader>
                <CardContent>
                  {runtime ? (
                    <div className="space-y-0 max-h-[200px] overflow-y-auto custom-scrollbar text-xs font-mono pr-1">
                      {runtime.recent_events.length > 0 ? (
                        runtime.recent_events.map((ev, i) => (
                          <div key={`${ev.timestamp}-${ev.type}-${i}`}
                            className="flex gap-2 py-1.5 border-b border-border/20 last:border-0 hover:bg-white/[0.03] px-1 transition-colors">
                            <span className="text-muted-foreground shrink-0 w-11">
                              {format(new Date(ev.timestamp), "HH:mm")}
                            </span>
                            <span className={`shrink-0 w-16 ${
                              ev.type === "ERROR"   ? "text-red-400"   :
                              ev.type === "WARNING" ? "text-amber-400" :
                              ev.type === "INFO"    ? "text-blue-400"  : "text-gray-500"
                            }`}>{ev.type}</span>
                            <span className="text-gray-300 truncate">{ev.message}</span>
                          </div>
                        ))
                      ) : (
                        <div className="text-center py-6 text-muted-foreground">No events recorded</div>
                      )}
                    </div>
                  ) : <Skeleton className="h-24 w-full" />}
                </CardContent>
              </Card>

              {/* MT5 Connection */}
              <div className="lg:col-span-2">
                <ErrorBoundary label="Mt5Status">
                  <MemoMt5StatusCard mt5={mt5Status} onCheck={checkMt5} />
                </ErrorBoundary>
              </div>

              {/*
                ── Closed Trades — always last grid child (stable position) ──
                Hidden via className when no closed trades.
              */}
              <Card className={`lg:col-span-4 border-border/50 bg-card/50 shadow-none ${showClosed ? "" : "hidden"}`}>
                <CardHeader className="pb-2 flex flex-row items-center justify-between">
                  <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Recent Closed Trades</CardTitle>
                  <Badge variant="secondary" className="text-xs">{trades?.closed_trades.length ?? 0}</Badge>
                </CardHeader>
                <CardContent>
                  <div className="space-y-1.5 max-h-[300px] overflow-y-auto pr-1 custom-scrollbar">
                    {trades?.closed_trades.slice(0, 20).map(trade => (
                      <div key={trade.id}
                        className="flex items-center justify-between p-2.5 border border-border/50 rounded bg-background/40 text-xs">
                        <div className="flex items-center gap-2.5">
                          <span className={`font-bold px-1.5 py-0.5 rounded ${trade.direction === "BUY" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                            {trade.direction}
                          </span>
                          <div>
                            <span className="font-medium">{trade.entry_price.toFixed(2)}</span>
                            <span className="text-muted-foreground mx-1">→</span>
                            <span className="font-medium">{trade.exit_price.toFixed(2)}</span>
                            <span className="text-muted-foreground ml-2">{trade.strategy.replace(/_/g, " ")}</span>
                          </div>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className="text-muted-foreground">{new Date(trade.close_time).toLocaleTimeString()}</span>
                          <span className={`font-bold ${pnlColor(trade.pnl_usd)}`}>{usd(trade.pnl_usd)}</span>
                          <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${trade.outcome === "win" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                            {trade.outcome.toUpperCase()}
                          </span>
                        </div>
                      </div>
                    )) ?? null}
                  </div>
                </CardContent>
              </Card>

            </div>

            {/* ── Analytics & Backtesting ── lazy-loaded ───────────────────── */}
            <ErrorBoundary label="AnalyticsDashboard">
              <Suspense fallback={<PanelSkeleton />}>
                <AnalyticsDashboard
                  analytics={analytics}
                  backtest={backtest}
                  onRunBacktest={runBacktest}
                />
              </Suspense>
            </ErrorBoundary>

            {/* ── Advanced Analytics Section ────────────────────────────────── */}
            <div className="border-t border-border/30 pt-2">
              <h2 className="text-[10px] text-muted-foreground uppercase tracking-[0.2em] font-semibold mb-3 px-0.5">
                Advanced Forward Testing &amp; Calibration
              </h2>
              <div className="flex flex-col gap-4">

                <ErrorBoundary label="ForwardTesting">
                  <Suspense fallback={<PanelSkeleton />}>
                    <ForwardTestingPanel data={forwardTesting} onRefresh={refreshForwardTest} />
                  </Suspense>
                </ErrorBoundary>

                <ErrorBoundary label="AiCalibration">
                  <Suspense fallback={<PanelSkeleton />}>
                    <AiCalibrationPanel data={calibration} onRunCalibration={runCalibration} />
                  </Suspense>
                </ErrorBoundary>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <ErrorBoundary label="TradeQuality">
                    <Suspense fallback={<PanelSkeleton />}>
                      <TradeQualityPanel data={tradeQuality} />
                    </Suspense>
                  </ErrorBoundary>
                  <ErrorBoundary label="Overtrading">
                    <Suspense fallback={<PanelSkeleton />}>
                      <OvertradingPanel data={overtrading} />
                    </Suspense>
                  </ErrorBoundary>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <ErrorBoundary label="AdaptiveOptimization">
                    <Suspense fallback={<PanelSkeleton />}>
                      <AdaptiveOptimizationPanel data={optimization} onRunOptimization={runOptimization} />
                    </Suspense>
                  </ErrorBoundary>
                  <ErrorBoundary label="ExecutionAnalytics">
                    <Suspense fallback={<PanelSkeleton />}>
                      <ExecutionAnalyticsPanel data={execAnalytics} />
                    </Suspense>
                  </ErrorBoundary>
                </div>

              </div>
            </div>

          </div>

          {/*
            ── Bottom offline banner — always rendered, className controls ────
          */}
          <div className={showBotBanner
            ? "flex items-center gap-3 px-4 py-3 rounded-md border border-red-500/30 bg-red-500/5 text-red-400 text-sm"
            : "hidden"}>
            <WifiOff className="w-4 h-4 shrink-0" />
            <span>Connection lost — displaying last known data.</span>
          </div>

        </div>
      </main>
    </div>
  );
}
