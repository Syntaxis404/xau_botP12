import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  CheckCircle2, XCircle, MinusCircle,
  TrendingUp, BarChart2, Waves, Clock3,
  Zap, Shield, Filter,
} from "lucide-react";
import type { SignalQualityData } from "@/hooks/use-bot-data";

interface Props {
  data: SignalQualityData | null;
}

function ScoreArc({ score }: { score: number }) {
  const pct    = Math.max(0, Math.min(100, score));
  const color  =
    pct >= 80 ? "#10b981"
    : pct >= 50 ? "#f59e0b"
    : "#ef4444";
  const r      = 28;
  const circ   = 2 * Math.PI * r;
  const filled = (pct / 100) * circ;

  return (
    <div className="relative w-20 h-20 flex items-center justify-center">
      <svg className="absolute inset-0 -rotate-90" viewBox="0 0 64 64">
        <circle cx="32" cy="32" r={r} stroke="#374151" strokeWidth="5" fill="none" />
        <circle
          cx="32" cy="32" r={r}
          stroke={color} strokeWidth="5" fill="none"
          strokeDasharray={`${filled} ${circ}`}
          strokeLinecap="round"
          style={{ transition: "stroke-dasharray 0.4s ease" }}
        />
      </svg>
      <span className="text-lg font-bold" style={{ color }}>{pct}</span>
    </div>
  );
}

interface FilterRowProps {
  icon:    React.ReactNode;
  label:   string;
  pass:    boolean | null;
  enabled: boolean;
  detail:  string;
  extra?:  React.ReactNode;
}

function FilterRow({ icon, label, pass, enabled, detail, extra }: FilterRowProps) {
  let StatusIcon: React.ReactNode;
  let statusColor: string;

  if (!enabled) {
    StatusIcon   = <MinusCircle className="w-4 h-4 text-gray-600" />;
    statusColor  = "text-gray-500";
  } else if (pass === null) {
    StatusIcon   = <MinusCircle className="w-4 h-4 text-gray-500" />;
    statusColor  = "text-gray-400";
  } else if (pass) {
    StatusIcon   = <CheckCircle2 className="w-4 h-4 text-emerald-400" />;
    statusColor  = "text-emerald-400";
  } else {
    StatusIcon   = <XCircle className="w-4 h-4 text-red-400" />;
    statusColor  = "text-red-400";
  }

  return (
    <div className="flex items-start gap-3 py-2 border-b border-border/30 last:border-0">
      <div className="mt-0.5 text-muted-foreground shrink-0">{icon}</div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <span className={`text-xs font-medium ${statusColor}`}>{label}</span>
          <div className="flex items-center gap-1.5 shrink-0">
            {extra}
            {StatusIcon}
          </div>
        </div>
        <p className="text-[10px] text-muted-foreground mt-0.5 truncate" title={detail}>
          {detail}
        </p>
      </div>
    </div>
  );
}

function sessionBadge(priority?: string) {
  switch (priority) {
    case "peak":   return <Badge variant="outline" className="text-[9px] px-1 py-0 text-emerald-400 border-emerald-500/30 bg-emerald-500/10">PEAK</Badge>;
    case "active": return <Badge variant="outline" className="text-[9px] px-1 py-0 text-sky-400 border-sky-500/30 bg-sky-500/10">ACTIVE</Badge>;
    case "low":    return <Badge variant="outline" className="text-[9px] px-1 py-0 text-amber-400 border-amber-500/30 bg-amber-500/10">LOW</Badge>;
    case "dead":   return <Badge variant="outline" className="text-[9px] px-1 py-0 text-gray-500 border-gray-600/30 bg-gray-700/20">DEAD</Badge>;
    default:       return null;
  }
}

export default function SignalQualityCard({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Filter className="w-3.5 h-3.5" />
            Filtros de Señal
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="flex items-center gap-3 py-1.5">
                <Skeleton className="w-4 h-4 rounded-full" />
                <div className="flex-1 space-y-1">
                  <Skeleton className="h-3 w-28" />
                  <Skeleton className="h-2 w-40" />
                </div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    );
  }

  const { filters, composite_score, signal, allowed, block_reasons, updated_at } = data;

  const score        = composite_score ?? 0;
  const scoreColor   =
    score >= 80 ? "text-emerald-400"
    : score >= 50 ? "text-amber-400"
    : "text-red-400";

  const headerStatus =
    allowed === null ? null
    : allowed
    ? <Badge variant="outline" className="text-[10px] px-1.5 py-0 text-emerald-400 border-emerald-500/20 bg-emerald-500/10">PASS</Badge>
    : <Badge variant="outline" className="text-[10px] px-1.5 py-0 text-red-400 border-red-500/20 bg-red-500/10">BLOCKED</Badge>;

  const sess = filters.session_priority;

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-2 flex flex-row items-start justify-between">
        <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
          <Filter className="w-3.5 h-3.5" />
          Filtros de Señal
          {/*
            Always rendered — shown via className.
            Conditional badge inside CardTitle flex caused insertBefore
            when signal first became non-null.
          */}
          <Badge
            variant="outline"
            className={`text-[9px] px-1.5 py-0 ml-1 ${
              signal === "BUY"
                ? "text-emerald-400 border-emerald-500/30 bg-emerald-500/10"
                : signal === "SELL"
                ? "text-red-400 border-red-500/30 bg-red-500/10"
                : "text-gray-400 border-gray-500/30"
            } ${signal && signal !== "null" ? "" : "hidden"}`}
          >
            {signal}
          </Badge>
        </CardTitle>
        {headerStatus}
      </CardHeader>

      <CardContent className="space-y-3">
        {/* Score arc + summary */}
        <div className="flex items-center gap-4">
          <ScoreArc score={score} />
          <div className="flex-1 min-w-0">
            <div className={`text-2xl font-bold ${scoreColor}`}>
              {score}<span className="text-sm font-normal text-muted-foreground">/100</span>
            </div>
            <div className="text-[10px] text-muted-foreground mt-0.5">
              Score compuesto de filtros
            </div>
            {updated_at && (
              <div className="text-[10px] text-muted-foreground mt-1 opacity-60">
                {new Date(updated_at).toLocaleTimeString()}
              </div>
            )}
          </div>
        </div>

        {/*
          Block reasons — always rendered, shown via className.
          Conditional sibling between score arc and filter rows caused
          insertBefore when block_reasons first became non-empty.
        */}
        <div className={block_reasons && block_reasons.length > 0
          ? "rounded-md border border-red-500/20 bg-red-500/5 px-3 py-2 space-y-1"
          : "hidden"}>
          {block_reasons?.map((r, i) => (
            <p key={i} className="text-[10px] text-red-400 flex items-start gap-1.5">
              <XCircle className="w-3 h-3 mt-0.5 shrink-0" />
              {r}
            </p>
          ))}
        </div>

        {/* Individual filters */}
        <div>
          <FilterRow
            icon={<BarChart2 className="w-3.5 h-3.5" />}
            label="Confirmación M1"
            pass={filters.m1_confirmation?.pass ?? null}
            enabled={filters.m1_confirmation?.enabled ?? true}
            detail={filters.m1_confirmation?.detail ?? "Sin datos"}
          />
          <FilterRow
            icon={<TrendingUp className="w-3.5 h-3.5" />}
            label="Fuerza de tendencia (EMA)"
            pass={filters.trend_strength?.pass ?? null}
            enabled={filters.trend_strength?.enabled ?? true}
            detail={filters.trend_strength?.detail ?? "Sin datos"}
          />
          <FilterRow
            icon={<Waves className="w-3.5 h-3.5" />}
            label="Detección de rango"
            pass={filters.range_detection?.pass ?? null}
            enabled={filters.range_detection?.enabled ?? true}
            detail={filters.range_detection?.detail ?? "Sin datos"}
          />
          <FilterRow
            icon={<Zap className="w-3.5 h-3.5" />}
            label="Filtro de volatilidad (ATR)"
            pass={filters.volatility?.pass ?? null}
            enabled={filters.volatility?.enabled ?? true}
            detail={filters.volatility?.detail ?? "Sin datos"}
          />
          <FilterRow
            icon={<Clock3 className="w-3.5 h-3.5" />}
            label="Prioridad de sesión"
            pass={null}
            enabled={sess?.enabled ?? true}
            detail={sess?.detail ?? "Sin datos"}
            extra={sessionBadge(sess?.priority)}
          />
          <FilterRow
            icon={<Shield className="w-3.5 h-3.5" />}
            label="Protección fakeout"
            pass={filters.fake_breakout?.pass ?? null}
            enabled={filters.fake_breakout?.enabled ?? true}
            detail={filters.fake_breakout?.detail ?? "Sin datos"}
          />
        </div>
      </CardContent>
    </Card>
  );
}
