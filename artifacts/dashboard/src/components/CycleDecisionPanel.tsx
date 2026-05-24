// ─────────────────────────────────────────────────────────────────────────────
// CycleDecisionPanel
//
// Displays the most recent bot cycle decision snapshot:
//   · Live signal (BUY / SELL / NO TRADE)
//   · Setup quality score with progress bar
//   · Decision reason / rejection reason
//   · Spread monitor  (colored by limit proximity)
//   · Volatility regime badge
//   · Adaptive risk mode
//
// Data comes from /cycle-log/last-decision (polled every 10s).
// ─────────────────────────────────────────────────────────────────────────────

import { memo } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AlertCircle, TrendingUp, TrendingDown, Minus, Activity, Wifi, Zap } from "lucide-react";
import type { CycleDecision } from "@/types/bot";

interface Props {
  data: CycleDecision | null;
}

// ── Score progress bar ────────────────────────────────────────────────────────
function ScoreBar({ score, grade }: { score: number; grade: string | null }) {
  const pct = Math.min(100, Math.max(0, score));
  const color =
    grade === "High"   ? "bg-emerald-500" :
    grade === "Medium" ? "bg-amber-500"   :
    score >= 40        ? "bg-amber-500"   : "bg-red-500";

  return (
    <div className="flex items-center gap-2">
      <div className="flex-1 h-1.5 bg-muted/40 rounded-full overflow-hidden">
        <div className={`h-full rounded-full transition-all ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs font-mono tabular-nums w-8 text-right">
        {score ?? "--"}
      </span>
    </div>
  );
}

// ── Signal badge ──────────────────────────────────────────────────────────────
function SignalBadge({ signal }: { signal: string | null }) {
  if (!signal || signal === "NO TRADE") {
    return (
      <Badge variant="outline" className="text-muted-foreground border-muted/40 gap-1">
        <Minus className="w-3 h-3" /> NO TRADE
      </Badge>
    );
  }
  if (signal === "BUY") {
    return (
      <Badge variant="outline" className="text-emerald-400 border-emerald-500/30 bg-emerald-500/10 gap-1">
        <TrendingUp className="w-3 h-3" /> BUY
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-red-400 border-red-500/30 bg-red-500/10 gap-1">
      <TrendingDown className="w-3 h-3" /> SELL
    </Badge>
  );
}

// ── Action badge ──────────────────────────────────────────────────────────────
function ActionBadge({ action }: { action: string | null }) {
  if (!action) return null;
  const isOpen    = action === "TRADE_OPENED";
  const isSkipped = action.startsWith("SKIPPED_");
  const cls = isOpen
    ? "text-emerald-400 border-emerald-500/30 bg-emerald-500/10"
    : isSkipped
      ? "text-amber-400 border-amber-500/30 bg-amber-500/10"
      : "text-muted-foreground border-muted/40";
  const label = action.replace("SKIPPED_", "").replace(/_/g, " ");
  return (
    <Badge variant="outline" className={`text-[10px] uppercase ${cls}`}>
      {label}
    </Badge>
  );
}

// ── Spread indicator ──────────────────────────────────────────────────────────
function SpreadIndicator({ spread, limit }: { spread: number | null; limit?: number }) {
  if (spread == null) {
    return <span className="text-muted-foreground text-xs">--</span>;
  }
  const lim = limit ?? 50;
  const pct = Math.min(100, (spread / lim) * 100);
  const color =
    pct >= 80 ? "text-red-400" :
    pct >= 60 ? "text-amber-400" :
    "text-emerald-400";

  return (
    <span className={`font-mono text-sm font-semibold ${color}`}>
      {spread.toFixed(1)} <span className="text-xs font-normal text-muted-foreground">pts</span>
    </span>
  );
}

// ── Regime badge ──────────────────────────────────────────────────────────────
function RegimeBadge({ regime, volatility }: { regime: string | null; volatility: string | null }) {
  if (!regime && !volatility) return <span className="text-muted-foreground text-xs">--</span>;
  const volColor =
    volatility === "High" ? "text-red-400" :
    volatility === "Low"  ? "text-blue-400" :
    "text-gray-400";
  return (
    <span className="text-xs">
      <span className="text-gray-300">{regime ?? "?"}</span>
      {volatility && (
        <span className={`ml-1.5 ${volColor}`}>· {volatility} Vol</span>
      )}
    </span>
  );
}

// ── Adaptive mode badge ───────────────────────────────────────────────────────
function AdaptiveBadge({ mode }: { mode: string | null }) {
  if (!mode) return <span className="text-muted-foreground text-xs">--</span>;
  const cls =
    mode === "SAFE"    ? "text-red-400 border-red-500/30 bg-red-500/10" :
    mode === "MINIMAL" ? "text-red-400 border-red-500/30 bg-red-500/10" :
    mode === "REDUCED" ? "text-amber-400 border-amber-500/30 bg-amber-500/10" :
    mode === "CAUTIOUS"? "text-amber-400 border-amber-500/30 bg-amber-500/10" :
    "text-emerald-400 border-emerald-500/30 bg-emerald-500/10";
  return (
    <Badge variant="outline" className={`text-[10px] uppercase ${cls}`}>
      <Zap className="w-2.5 h-2.5 mr-1" />{mode}
    </Badge>
  );
}

// ── Main component ─────────────────────────────────────────────────────────────
function CycleDecisionPanel({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Latest Cycle Decision
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-28 w-full" /></CardContent>
      </Card>
    );
  }

  if (!data.available) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Latest Cycle Decision
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
            <Activity className="w-4 h-4" />
            <span>Waiting for first cycle…</span>
          </div>
        </CardContent>
      </Card>
    );
  }

  const tsLabel = data.ts
    ? new Date(data.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : "--";

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-2 flex flex-row items-start justify-between">
        <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
          Latest Cycle Decision
        </CardTitle>
        <span className="text-[10px] text-muted-foreground font-mono">{tsLabel}</span>
      </CardHeader>
      <CardContent>
        <div className="space-y-4">

          {/* ── Row 1: Signal + Action + Adaptive ────────────────────────── */}
          <div className="flex flex-wrap items-center gap-2">
            <SignalBadge signal={data.signal} />
            <ActionBadge action={data.action} />
            <AdaptiveBadge mode={data.adaptive_mode} />
            {data.strategy && (
              <span className="text-xs text-muted-foreground">
                via <span className="text-gray-300">{data.strategy}</span>
              </span>
            )}
          </div>

          {/* ── Row 2: Setup quality score ────────────────────────────────── */}
          {data.setup_score != null && (
            <div>
              <div className="flex justify-between items-center mb-1">
                <span className="text-xs text-muted-foreground">Setup Quality</span>
                <span className="text-[10px] text-muted-foreground">
                  {data.setup_grade ?? ""}
                </span>
              </div>
              <ScoreBar score={data.setup_score} grade={data.setup_grade ?? null} />
            </div>
          )}

          {/* ── Row 3: Signal score ────────────────────────────────────────── */}
          {data.signal_score != null && (
            <div>
              <div className="flex justify-between items-center mb-1">
                <span className="text-xs text-muted-foreground">Signal Filter Score</span>
                <span className="text-[10px] text-muted-foreground">/ 100</span>
              </div>
              <ScoreBar score={data.signal_score} grade={data.signal_score >= 70 ? "High" : data.signal_score >= 40 ? "Medium" : "Low"} />
            </div>
          )}

          {/* ── Row 4: Decision reason ─────────────────────────────────────── */}
          {data.decision && (
            <div className="text-xs text-gray-300 border-l-2 border-primary/30 pl-3 py-0.5">
              {data.decision}
            </div>
          )}

          {/* ── Row 5: Rejection reason ───────────────────────────────────── */}
          {data.rejection_reason && (
            <div className="flex items-start gap-2 px-3 py-2 rounded-md border border-amber-500/20 bg-amber-500/5 text-xs text-amber-300">
              <AlertCircle className="w-3 h-3 shrink-0 mt-0.5" />
              <span>{data.rejection_reason}</span>
            </div>
          )}

          {/* ── Row 6: Signal block reasons ───────────────────────────────── */}
          {data.signal_block_reasons && data.signal_block_reasons.length > 0 && (
            <div className="space-y-1">
              {data.signal_block_reasons.slice(0, 3).map((r, i) => (
                <div key={i} className="flex items-center gap-1.5 text-xs text-amber-400/80">
                  <span className="w-1 h-1 rounded-full bg-amber-500/60 shrink-0" />
                  {r}
                </div>
              ))}
            </div>
          )}

          {/* ── Row 7: Stats grid ─────────────────────────────────────────── */}
          <div className="grid grid-cols-3 gap-3 pt-1 border-t border-border/20">

            {/* Spread */}
            <div>
              <div className="text-[10px] text-muted-foreground mb-1 flex items-center gap-1">
                <Wifi className="w-2.5 h-2.5" /> Spread
              </div>
              <SpreadIndicator spread={data.spread_pts ?? null} />
            </div>

            {/* Regime */}
            <div className="col-span-2">
              <div className="text-[10px] text-muted-foreground mb-1">Regime</div>
              <RegimeBadge regime={data.regime ?? null} volatility={data.volatility ?? null} />
            </div>

          </div>

          {/* ── Row 8: Market snapshot ────────────────────────────────────── */}
          {(data.price || data.atr || data.rsi_5m) && (
            <div className="grid grid-cols-4 gap-2 text-xs border-t border-border/20 pt-3">
              {data.price != null && (
                <div>
                  <div className="text-muted-foreground text-[10px]">Price</div>
                  <div className="font-mono font-semibold text-white">
                    {Number(data.price).toFixed(2)}
                  </div>
                </div>
              )}
              {data.rsi_5m != null && (
                <div>
                  <div className="text-muted-foreground text-[10px]">RSI 5M</div>
                  <div className={`font-mono font-semibold ${
                    Number(data.rsi_5m) < 30 ? "text-emerald-400" :
                    Number(data.rsi_5m) > 70 ? "text-red-400" : "text-gray-300"
                  }`}>
                    {Number(data.rsi_5m).toFixed(1)}
                  </div>
                </div>
              )}
              {data.atr != null && (
                <div>
                  <div className="text-muted-foreground text-[10px]">ATR</div>
                  <div className="font-mono font-semibold text-gray-300">
                    {Number(data.atr).toFixed(2)}
                  </div>
                </div>
              )}
              {data.session && (
                <div>
                  <div className="text-muted-foreground text-[10px]">Session</div>
                  <div className="text-gray-300 text-[10px] leading-tight">
                    {data.session.split("/")[0]}
                  </div>
                </div>
              )}
            </div>
          )}

        </div>
      </CardContent>
    </Card>
  );
}

export default memo(CycleDecisionPanel);
