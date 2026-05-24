import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AlertTriangle, Shield, TrendingUp, Target, Zap, BarChart2 } from "lucide-react";

interface AdaptiveState {
  available: boolean;
  risk_mode: string;
  risk_mode_reason: string;
  lot_multiplier: number;
  sl_multiplier: number;
  tp_multiplier: number;
  sl_multiplier_base: number;
  tp_multiplier_base: number;
  dangerous: boolean;
  danger_reason: string | null;
  regime: string | null;
  regime_enhanced: string | null;
  volatility: string | null;
  atr_ratio: number | null;
  consistency: number | null;
  min_score_required: number;
  trade_score: number | null;
  score_gate_passed: boolean | null;
  consecutive_losses: number | null;
  daily_loss_pct: number | null;
  safe_mode: boolean;
  updated_at: string | null;
  _stale?: boolean;
}

interface Props {
  data: AdaptiveState | null | undefined;
}

const RISK_MODE_CONFIG: Record<
  string,
  { label: string; color: string; bg: string; border: string; barColor: string }
> = {
  NORMAL:   { label: "NORMAL",   color: "text-emerald-400", bg: "bg-emerald-500/10", border: "border-emerald-500/20", barColor: "bg-emerald-500" },
  CAUTIOUS: { label: "CAUTELOSO", color: "text-amber-400",   bg: "bg-amber-500/10",   border: "border-amber-500/20",   barColor: "bg-amber-500"   },
  REDUCED:  { label: "REDUCIDO", color: "text-orange-400",  bg: "bg-orange-500/10",  border: "border-orange-500/20",  barColor: "bg-orange-500"  },
  MINIMAL:  { label: "MÍNIMO",   color: "text-red-400",     bg: "bg-red-500/10",     border: "border-red-500/20",     barColor: "bg-red-500"     },
  SAFE:     { label: "SAFE",     color: "text-red-300",     bg: "bg-red-900/20",     border: "border-red-500/40",     barColor: "bg-red-700"     },
  UNKNOWN:  { label: "?",        color: "text-gray-400",    bg: "bg-gray-500/10",    border: "border-gray-500/20",    barColor: "bg-gray-500"    },
};

function LotBar({ multiplier }: { multiplier: number }) {
  const pct = Math.round(multiplier * 100);
  const cfg = multiplier >= 1.0
    ? RISK_MODE_CONFIG.NORMAL
    : multiplier >= 0.75
    ? RISK_MODE_CONFIG.CAUTIOUS
    : multiplier >= 0.5
    ? RISK_MODE_CONFIG.REDUCED
    : RISK_MODE_CONFIG.MINIMAL;

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">Multiplicador lotaje</span>
        <span className={`font-bold ${cfg.color}`}>×{multiplier.toFixed(2)}</span>
      </div>
      <div className="h-1.5 rounded-full bg-border/40 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${cfg.barColor}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="flex justify-between text-[10px] text-muted-foreground/50">
        <span>0×</span>
        <span>0.25×</span>
        <span>0.50×</span>
        <span>0.75×</span>
        <span>1.0×</span>
      </div>
    </div>
  );
}

function MultiplierBadge({
  label, value, base,
}: { label: string; value: number; base: number }) {
  const changed = Math.abs(value - base) > 0.05;
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <span className={`text-sm font-bold ${changed ? "text-amber-400" : "text-gray-300"}`}>
        ×{value.toFixed(2)}
        {changed && (
          <span className="text-[10px] text-muted-foreground ml-1">
            (base ×{base.toFixed(1)})
          </span>
        )}
      </span>
    </div>
  );
}

export default function AdaptiveStatus({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Zap className="w-3.5 h-3.5" /> Adaptive Engine
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-32 w-full" /></CardContent>
      </Card>
    );
  }

  if (!data.available) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Zap className="w-3.5 h-3.5" /> Adaptive Engine
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="text-xs text-muted-foreground py-4 text-center border border-dashed border-border/40 rounded">
            Sin datos — el bot generará el estado adaptativo en el próximo ciclo.
          </div>
        </CardContent>
      </Card>
    );
  }

  const mode     = data.risk_mode ?? "UNKNOWN";
  const modeCfg  = RISK_MODE_CONFIG[mode] ?? RISK_MODE_CONFIG.UNKNOWN;

  const volColor =
    data.volatility === "High"   ? "text-red-400"     :
    data.volatility === "Low"    ? "text-blue-400"    : "text-gray-300";

  const scoreGateColor =
    data.score_gate_passed === true  ? "text-emerald-400" :
    data.score_gate_passed === false ? "text-red-400"     : "text-gray-500";

  return (
    <Card className={`border shadow-none ${data.dangerous ? "border-red-500/40 bg-red-950/10" : "border-border/50 bg-card/50"}`}>
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Zap className="w-3.5 h-3.5" /> Adaptive Engine
          </CardTitle>
          <div className="flex items-center gap-2">
            {data._stale && (
              <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">
                STALE
              </Badge>
            )}
            <Badge
              variant="outline"
              className={`text-[10px] font-bold tracking-wider ${modeCfg.color} ${modeCfg.bg} ${modeCfg.border}`}
            >
              {modeCfg.label}
            </Badge>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">

        {/*
          Always rendered — shown via className.
          Two adjacent {cond && <div>} caused insertBefore on first data load.
        */}
        <div className={data.dangerous
          ? "flex items-start gap-2.5 p-2.5 rounded bg-red-500/10 border border-red-500/20 text-red-400 text-xs"
          : "hidden"}>
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div>
            <div className="font-bold mb-0.5 uppercase tracking-wider">Mercado Peligroso</div>
            <div className="text-red-300/70 leading-snug">{data.danger_reason}</div>
          </div>
        </div>

        <div className={data.risk_mode_reason
          ? `text-xs px-2.5 py-1.5 rounded border ${modeCfg.bg} ${modeCfg.border} ${modeCfg.color}`
          : "hidden"}>
          <Shield className="w-3 h-3 inline mr-1 opacity-70" />
          {data.risk_mode_reason}
        </div>

        {/* Lot multiplier bar */}
        <LotBar multiplier={data.lot_multiplier} />

        {/* SL/TP + Market Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1 border-t border-border/20">

          <MultiplierBadge
            label="SL ×"
            value={data.sl_multiplier}
            base={data.sl_multiplier_base ?? 1.5}
          />
          <MultiplierBadge
            label="TP ×"
            value={data.tp_multiplier}
            base={data.tp_multiplier_base ?? 2.5}
          />

          <div className="flex flex-col gap-0.5">
            <span className="text-[10px] text-muted-foreground flex items-center gap-1">
              <TrendingUp className="w-3 h-3" /> Regime
            </span>
            <span className="text-sm font-semibold text-gray-300 truncate">
              {data.regime ?? "—"}
            </span>
          </div>

          <div className="flex flex-col gap-0.5">
            <span className="text-[10px] text-muted-foreground">Volatilidad</span>
            <span className={`text-sm font-semibold ${volColor}`}>
              {data.volatility ?? "—"}
              {data.atr_ratio != null && (
                <span className="text-[10px] text-muted-foreground ml-1">×{data.atr_ratio.toFixed(2)}</span>
              )}
            </span>
          </div>
        </div>

        {/* Score gate + context */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1 border-t border-border/20 text-xs">

          <div className="flex flex-col gap-0.5">
            <span className="text-muted-foreground flex items-center gap-1">
              <Target className="w-3 h-3" /> Score Actual
            </span>
            <span className="font-bold text-gray-300">
              {data.trade_score != null ? `${data.trade_score}/100` : "—"}
            </span>
          </div>

          <div className="flex flex-col gap-0.5">
            <span className="text-muted-foreground">Mín. requerido</span>
            <span className={`font-bold ${scoreGateColor}`}>
              {data.min_score_required}/100
              {data.score_gate_passed === true  && " ✓"}
              {data.score_gate_passed === false && " ✗"}
            </span>
          </div>

          <div className="flex flex-col gap-0.5">
            <span className="text-muted-foreground flex items-center gap-1">
              <BarChart2 className="w-3 h-3" /> Pérd. streak
            </span>
            <span className={`font-bold ${(data.consecutive_losses ?? 0) > 0 ? "text-amber-400" : "text-gray-300"}`}>
              {data.consecutive_losses ?? 0}
            </span>
          </div>

          <div className="flex flex-col gap-0.5">
            <span className="text-muted-foreground">Pérd. día</span>
            <span className={`font-bold ${(data.daily_loss_pct ?? 0) > 0 ? "text-red-400" : "text-gray-300"}`}>
              {data.daily_loss_pct != null ? `${data.daily_loss_pct.toFixed(1)}%` : "—"}
            </span>
          </div>
        </div>

        {/* Timestamp — always rendered to keep sibling count stable */}
        <div className={data.updated_at ? "text-[10px] text-muted-foreground/40 text-right pt-1" : "hidden"}>
          Actualizado {data.updated_at ? new Date(data.updated_at).toLocaleTimeString() : ""}
        </div>

      </CardContent>
    </Card>
  );
}
