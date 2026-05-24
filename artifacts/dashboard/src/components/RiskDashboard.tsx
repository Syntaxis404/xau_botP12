import { useState, useCallback } from "react";
import {
  Card, CardContent, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import {
  ShieldAlert, ShieldCheck, AlertTriangle, Clock,
  Activity, Wifi, WifiOff, Settings, ChevronDown, ChevronUp,
  Ban, CheckCircle2, Zap, Globe, TrendingDown,
} from "lucide-react";
import type { RiskData, RiskConfig } from "@/hooks/use-bot-data";

interface RiskDashboardProps {
  risk:            RiskData | null;
  riskConfig:      RiskConfig | null;
  onSaveConfig:    (cfg: Partial<RiskConfig>) => Promise<{ success: boolean; error?: string }>;
}

const usd = (v?: number | null, showSign = false) => {
  if (v == null) return "--";
  const formatted = new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: 2,
  }).format(Math.abs(v));
  if (showSign && v > 0) return "+" + formatted;
  if (v < 0) return "-" + formatted;
  return formatted;
};

const pct = (v?: number | null) =>
  v == null ? "--" : `${v.toFixed(2)}%`;

export default function RiskDashboard({ risk, riskConfig, onSaveConfig }: RiskDashboardProps) {
  const [showSettings, setShowSettings] = useState(false);
  const [saving,       setSaving]       = useState(false);
  const [saveMsg,      setSaveMsg]      = useState<string | null>(null);

  // Local config form state
  const [cfg, setCfg] = useState<Partial<RiskConfig>>({});

  const handleSave = useCallback(async () => {
    setSaving(true);
    setSaveMsg(null);
    try {
      const result = await onSaveConfig(cfg);
      setSaveMsg(result.success ? "Saved ✓" : (result.error ?? "Error"));
    } catch {
      setSaveMsg("Error saving config");
    } finally {
      setSaving(false);
      setTimeout(() => setSaveMsg(null), 3000);
    }
  }, [cfg, onSaveConfig]);

  const eff = { ...(riskConfig ?? {}), ...cfg } as RiskConfig;

  // ── Derived display values ─────────────────────────────────────────────────
  const safeMode     = risk?.safe_mode         ?? false;
  const blocked      = risk?.blocked           ?? false;
  const blockReason  = risk?.block_reason      ?? null;
  const sessionName  = risk?.session_name      ?? "Unknown";
  const sessionOk    = !(risk?.session_blocked ?? false);
  const isRollover   = risk?.is_rollover       ?? false;
  const cooldown     = risk?.consecutive_loss_cooldown_active ?? false;
  const cooldownUntil = risk?.consecutive_loss_cooldown_until ?? null;
  const streak       = risk?.consecutive_losses ?? 0;
  const maxStreak    = risk?.max_consecutive_losses ?? riskConfig?.max_consecutive_losses ?? 3;

  const dailyLossUsd  = risk?.daily_loss_usd  ?? 0;
  const limitUsd      = risk?.daily_loss_limit_usd ?? 0;
  const limitPct      = risk?.daily_loss_limit_pct ?? 5;
  const balStart      = risk?.starting_balance ?? 0;
  const dailyPnl      = risk?.daily_pnl ?? 0;

  // Daily loss progress: use USD limit if set, else % limit
  const lossLimitUsdEff = limitUsd > 0 ? limitUsd : (balStart * limitPct / 100);
  const lossProgress = lossLimitUsdEff > 0
    ? Math.min(100, (dailyLossUsd / lossLimitUsdEff) * 100)
    : 0;

  const spread      = risk?.last_spread      ?? null;
  const maxSpread   = risk?.max_spread_points ?? riskConfig?.max_spread_points ?? 50;
  const spreadBad   = risk?.spread_blocked   ?? false;
  const spreadPct   = spread != null && maxSpread > 0
    ? Math.min(100, (spread / maxSpread) * 100) : 0;

  const riskStatus = safeMode ? "safe_mode"
    : blocked    ? "blocked"
    : "allowed";

  const remainingCooldownMin = (() => {
    if (!cooldownUntil) return null;
    try {
      const diff = (new Date(cooldownUntil).getTime() - Date.now()) / 60000;
      return Math.max(0, Math.round(diff));
    } catch { return null; }
  })();

  // ── Session color ──────────────────────────────────────────────────────────
  const sessionColor = isRollover
    ? "text-orange-400"
    : !sessionOk
      ? "text-red-400"
      : sessionName === "Closed"
        ? "text-gray-400"
        : "text-emerald-400";

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-center justify-between">
        <div className="flex items-center gap-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Risk Dashboard
          </CardTitle>
          {/*
            Single stable badge — appearance computed from riskStatus.
            Three adjacent {cond && <Badge>} siblings caused insertBefore
            whenever riskStatus transitioned between values.
          */}
          <Badge className={`text-[10px] uppercase ${
            riskStatus === "safe_mode"
              ? "bg-red-500/20 text-red-400 border-red-500/30 font-bold animate-pulse"
              : riskStatus === "blocked"
                ? "bg-amber-500/20 text-amber-400 border-amber-500/30"
                : "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
          }`}>
            {riskStatus === "safe_mode" ? "⚡ SAFE MODE" : riskStatus === "blocked" ? "BLOCKED" : "ACTIVE"}
          </Badge>
        </div>
        <button
          onClick={() => setShowSettings(s => !s)}
          className="text-muted-foreground hover:text-foreground transition-colors flex items-center gap-1 text-xs"
        >
          <Settings className="w-3.5 h-3.5" />
          <span className="hidden sm:inline">Settings</span>
          {showSettings ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
        </button>
      </CardHeader>

      <CardContent className="space-y-4">

        {/*
          Banners — both always rendered, shown via className.
          Two adjacent {cond && <div>} siblings cause insertBefore when
          safeMode or blocked first become true after data loads.
        */}
        <div className={safeMode
          ? "flex items-start gap-3 p-3 rounded-md border border-red-500/40 bg-red-500/10 text-red-300"
          : "hidden"}>
          <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5 text-red-400" />
          <div>
            <div className="font-bold text-sm text-red-400 uppercase tracking-wide mb-0.5">
              🚨 SAFE MODE ACTIVE — Trading Halted
            </div>
            <div className="text-xs opacity-80">{risk?.safe_mode_reason ?? "Daily loss limit reached"}</div>
            <div className={risk?.safe_mode_activated_at ? "text-xs opacity-50 mt-1" : "hidden"}>
              Activated: {risk?.safe_mode_activated_at ? new Date(risk.safe_mode_activated_at).toLocaleTimeString() : ""}
            </div>
          </div>
        </div>

        <div className={blocked && !safeMode && !!blockReason
          ? "flex items-start gap-3 p-3 rounded-md border border-amber-500/30 bg-amber-500/5 text-amber-300"
          : "hidden"}>
          <Ban className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold text-xs uppercase tracking-wide mb-0.5 text-amber-400">Trading Blocked</div>
            <div className="text-xs opacity-80">{blockReason}</div>
          </div>
        </div>

        {/* Metrics grid */}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">

          {/* Daily P&L / Loss Limit */}
          <div className="col-span-2 md:col-span-2 rounded-md border border-border/50 bg-background/40 p-3">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <TrendingDown className="w-3.5 h-3.5" />
                Daily Loss
              </div>
              <span className={`text-xs font-mono font-bold ${
                dailyLossUsd > 0 ? (lossProgress > 80 ? "text-red-400" : lossProgress > 50 ? "text-amber-400" : "text-emerald-400") : "text-emerald-400"
              }`}>
                {usd(dailyLossUsd)} / {limitUsd > 0 ? usd(limitUsd) : pct(limitPct) + " of balance"}
              </span>
            </div>
            <Progress
              value={lossProgress}
              className="h-1.5"
            />
            <div className="flex justify-between mt-1 text-[10px] text-muted-foreground">
              <span>Today's P&L: <span className={dailyPnl >= 0 ? "text-emerald-400" : "text-red-400"}>{usd(dailyPnl, true)}</span></span>
              <span>{lossProgress.toFixed(0)}% of limit</span>
            </div>
          </div>

          {/* Loss Streak */}
          <div className="rounded-md border border-border/50 bg-background/40 p-3">
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground mb-1.5">
              <Zap className="w-3.5 h-3.5" />
              Loss Streak
            </div>
            <div className={`text-2xl font-bold font-mono ${streak >= maxStreak ? "text-red-400" : streak > 0 ? "text-amber-400" : "text-gray-300"}`}>
              {streak}
              <span className="text-sm text-muted-foreground font-normal">/{maxStreak}</span>
            </div>
            {/* Always rendered — two adjacent {cond && <div>} caused insertBefore */}
            <div className={cooldown ? "mt-1 text-[10px] text-amber-400 flex items-center gap-1" : "hidden"}>
              <Clock className="w-3 h-3" />
              Cooldown{remainingCooldownMin != null ? `: ${remainingCooldownMin}m left` : " active"}
            </div>
            <div className={!cooldown && streak === 0 ? "mt-1 text-[10px] text-emerald-400" : "hidden"}>
              No active streak
            </div>
          </div>

          {/* Spread */}
          <div className="rounded-md border border-border/50 bg-background/40 p-3">
            <div className="flex items-center justify-between mb-1.5">
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Activity className="w-3.5 h-3.5" />
                Spread
              </div>
              {spread != null
                ? spreadBad
                  ? <WifiOff className="w-3.5 h-3.5 text-red-400" />
                  : <Wifi className="w-3.5 h-3.5 text-emerald-400" />
                : null}
            </div>
            {spread != null ? (
              <>
                <div className={`text-2xl font-bold font-mono ${spreadBad ? "text-red-400" : "text-gray-200"}`}>
                  {spread.toFixed(0)}
                  <span className="text-sm text-muted-foreground font-normal"> pts</span>
                </div>
                <Progress value={spreadPct} className="h-1 mt-1.5" />
                <div className="text-[10px] text-muted-foreground mt-1">
                  Max: {maxSpread} pts
                </div>
              </>
            ) : (
              <div className="text-xs text-muted-foreground mt-2">
                {maxSpread > 0 ? "No MT5 bridge data" : "Disabled"}
              </div>
            )}
          </div>

          {/* Session */}
          <div className="rounded-md border border-border/50 bg-background/40 p-3">
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground mb-1.5">
              <Globe className="w-3.5 h-3.5" />
              Session
            </div>
            <div className={`text-sm font-bold ${sessionColor}`}>
              {isRollover ? "⚠ Rollover" : sessionName}
            </div>
            <div className={`text-[10px] mt-1 ${sessionOk ? "text-emerald-400" : "text-amber-400"}`}>
              {!sessionOk
                ? (risk?.session_block_reason ?? "Low liquidity")
                : sessionName === "Closed"
                  ? "Market closed"
                  : "Trading active"}
            </div>
          </div>

          {/* Overall status */}
          <div className={`col-span-2 md:col-span-1 rounded-md border p-3 ${
            safeMode ? "border-red-500/40 bg-red-500/5"
            : blocked ? "border-amber-500/30 bg-amber-500/5"
            : "border-emerald-500/20 bg-emerald-500/5"
          }`}>
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground mb-2">
              {safeMode ? <ShieldAlert className="w-3.5 h-3.5 text-red-400" />
                : blocked ? <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                : <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />}
              Risk Status
            </div>
            {safeMode ? (
              <div className="text-red-400 font-bold text-sm">SAFE MODE</div>
            ) : blocked ? (
              <div className="text-amber-400 font-bold text-sm">BLOCKED</div>
            ) : (
              <div className="text-emerald-400 font-bold text-sm flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5" /> ALLOWED
              </div>
            )}
            <div className="text-[10px] text-muted-foreground mt-1">
              {safeMode ? "Manual resume needed"
                : blocked ? blockReason?.slice(0, 45) ?? ""
                : "All checks passed"}
            </div>
          </div>

        </div>

        {/* Settings panel — always rendered, shown via className to keep sibling count stable */}
        <div className={showSettings ? "border border-border/50 rounded-md p-4 space-y-4 bg-background/30" : "hidden"}>
            <div className="text-xs text-muted-foreground uppercase tracking-widest font-semibold">
              Risk Configuration
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">

              {/* Daily Loss Limit USD */}
              <div className="space-y-1">
                <Label className="text-xs">Daily Loss Limit (USD)</Label>
                <Input
                  type="number"
                  min={0}
                  step={10}
                  placeholder={`0 = use ${pct((eff.max_daily_drawdown_pct ?? 0.05) * 100)} limit`}
                  defaultValue={riskConfig?.daily_loss_limit_usd ?? ""}
                  onChange={e => setCfg(c => ({ ...c, daily_loss_limit_usd: parseFloat(e.target.value) || 0 }))}
                  className="h-8 text-xs font-mono"
                />
                <p className="text-[10px] text-muted-foreground">
                  0 = use % limit ({pct((eff.max_daily_drawdown_pct ?? 0.05) * 100)})
                </p>
              </div>

              {/* Max Drawdown % */}
              <div className="space-y-1">
                <Label className="text-xs">Max Daily Drawdown (%)</Label>
                <Input
                  type="number"
                  min={0.1}
                  max={50}
                  step={0.5}
                  placeholder="5"
                  defaultValue={riskConfig ? +(riskConfig.max_daily_drawdown_pct * 100).toFixed(2) : ""}
                  onChange={e => setCfg(c => ({ ...c, max_daily_drawdown_pct: parseFloat(e.target.value) / 100 || 0.05 }))}
                  className="h-8 text-xs font-mono"
                />
                <p className="text-[10px] text-muted-foreground">
                  Used when Daily Loss Limit USD is 0
                </p>
              </div>

              {/* Max Consecutive Losses */}
              <div className="space-y-1">
                <Label className="text-xs">Max Consecutive Losses</Label>
                <Input
                  type="number"
                  min={1}
                  max={20}
                  step={1}
                  placeholder="3"
                  defaultValue={riskConfig?.max_consecutive_losses ?? ""}
                  onChange={e => setCfg(c => ({ ...c, max_consecutive_losses: parseInt(e.target.value) || 3 }))}
                  className="h-8 text-xs font-mono"
                />
              </div>

              {/* Cooldown Minutes */}
              <div className="space-y-1">
                <Label className="text-xs">Cooldown After Streak (minutes)</Label>
                <Input
                  type="number"
                  min={0}
                  step={15}
                  placeholder="60"
                  defaultValue={riskConfig?.consecutive_loss_cooldown_minutes ?? ""}
                  onChange={e => setCfg(c => ({ ...c, consecutive_loss_cooldown_minutes: parseInt(e.target.value) || 0 }))}
                  className="h-8 text-xs font-mono"
                />
                <p className="text-[10px] text-muted-foreground">0 = pause until midnight</p>
              </div>

              {/* Max Spread */}
              <div className="space-y-1">
                <Label className="text-xs">Max Spread (points)</Label>
                <Input
                  type="number"
                  min={0}
                  step={5}
                  placeholder="50"
                  defaultValue={riskConfig?.max_spread_points ?? ""}
                  onChange={e => setCfg(c => ({ ...c, max_spread_points: parseInt(e.target.value) || 0 }))}
                  className="h-8 text-xs font-mono"
                />
                <p className="text-[10px] text-muted-foreground">0 = disabled (simulation mode)</p>
              </div>

              {/* Max Trades / Day */}
              <div className="space-y-1">
                <Label className="text-xs">Max Trades Per Day</Label>
                <Input
                  type="number"
                  min={1}
                  max={50}
                  step={1}
                  placeholder="5"
                  defaultValue={riskConfig?.max_trades_per_day ?? ""}
                  onChange={e => setCfg(c => ({ ...c, max_trades_per_day: parseInt(e.target.value) || 5 }))}
                  className="h-8 text-xs font-mono"
                />
              </div>

            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1 border-t border-border/30">

              {/* Session Protect */}
              <div className="flex items-center justify-between">
                <div>
                  <Label className="text-xs">Session Protection</Label>
                  <p className="text-[10px] text-muted-foreground">Block outside London/NY</p>
                </div>
                <Switch
                  defaultChecked={riskConfig?.session_protect_enable ?? true}
                  onCheckedChange={v => setCfg(c => ({ ...c, session_protect_enable: v }))}
                />
              </div>

              {/* Rollover Protect */}
              <div className="flex items-center justify-between">
                <div>
                  <Label className="text-xs">Rollover Protection</Label>
                  <p className="text-[10px] text-muted-foreground">Block during daily rollover</p>
                </div>
                <Switch
                  defaultChecked={riskConfig?.rollover_protect_enable ?? true}
                  onCheckedChange={v => setCfg(c => ({ ...c, rollover_protect_enable: v }))}
                />
              </div>

            </div>

            <div className="flex items-center gap-3 pt-1">
              <Button
                size="sm"
                onClick={handleSave}
                disabled={saving || Object.keys(cfg).length === 0}
                className="h-8 text-xs"
              >
                {saving ? "Saving…" : "Save Config"}
              </Button>
              {/* Always rendered — conditional sibling after button */}
              <span className={`text-xs ${saveMsg ? (saveMsg.startsWith("Saved") ? "text-emerald-400" : "text-red-400") : "hidden"}`}>
                {saveMsg}
              </span>
              <span className="text-[10px] text-muted-foreground ml-auto">
                Changes apply on the next bot cycle
              </span>
            </div>
        </div>

      </CardContent>
    </Card>
  );
}
