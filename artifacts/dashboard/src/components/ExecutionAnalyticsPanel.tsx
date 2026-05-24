import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Gauge, Timer, TrendingDown, BarChart2 } from "lucide-react";

export interface ExecutionAnalyticsData {
  updated_at: string | null;
  quality_score: number | null;
  quality_label: string;
  total_trades: number;
  latency: {
    avg_holding_min: number | null;
    min_holding_min: number | null;
    max_holding_min: number | null;
    std_holding_min: number | null;
    note?: string;
  };
  slippage: {
    avg_pct_of_atr: number | null;
    quality: string;
    data_points: number;
  };
  spread: {
    current_pts: number | null;
    avg_pts: number | null;
    cost_pct: number | null;
    quality: string;
  };
  execution_decisions: {
    total: number;
    approved: number;
    blocked: number;
    block_rate: number | null;
    block_reasons: Record<string, number>;
  };
  holding_analysis: {
    bucket: string;
    trades: number;
    wins: number;
    win_rate: number | null;
    pnl_usd: number;
  }[];
  _stale?: boolean;
}

interface Props { data: ExecutionAnalyticsData | null; }

const qualityColors = {
  "Excellent": "text-emerald-400",
  "Good":      "text-blue-400",
  "Fair":      "text-amber-400",
  "Poor":      "text-red-400",
  "No data":   "text-muted-foreground",
} as Record<string, string>;

export default function ExecutionAnalyticsPanel({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Gauge className="w-3.5 h-3.5" /> Execution Analytics
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-44 w-full" /></CardContent>
      </Card>
    );
  }

  const qColor = qualityColors[data.quality_label] ?? "text-muted-foreground";
  const dec = data.execution_decisions;
  const usd = (v: number) =>
    new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 }).format(v);

  const scoreBar = data.quality_score !== null ? (
    <div className="h-1.5 w-full bg-muted/30 rounded-full overflow-hidden">
      <div
        className={`h-full rounded-full ${data.quality_score >= 85 ? "bg-emerald-500" : data.quality_score >= 70 ? "bg-blue-500" : data.quality_score >= 50 ? "bg-amber-500" : "bg-red-500"}`}
        style={{ width: `${data.quality_score}%` }}
      />
    </div>
  ) : null;

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <Gauge className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Execution Analytics</CardTitle>
          {data._stale && <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>}
        </div>
        <div className="flex items-center gap-2">
          {data.quality_score !== null && (
            <span className={`text-sm font-bold ${qColor}`}>{data.quality_score}/100</span>
          )}
          <Badge variant="outline" className={`text-[10px] rounded-sm ${qColor} border-current/20`}>
            {data.quality_label}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">

        {/* Top 4 metric cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">

          {/* Quality */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1 mb-1">
              <Gauge className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Quality</span>
            </div>
            <div className={`text-xl font-bold mb-1 ${qColor}`}>
              {data.quality_score !== null ? `${data.quality_score}` : "--"}
            </div>
            {scoreBar}
            <div className={`mt-1 text-[10px] ${qColor}`}>{data.quality_label}</div>
          </div>

          {/* Holding time */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1 mb-1">
              <Timer className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Avg Hold</span>
            </div>
            <div className="text-xl font-bold mb-0.5">
              {data.latency.avg_holding_min !== null ? `${data.latency.avg_holding_min}m` : "--"}
            </div>
            <div className="text-[10px] text-muted-foreground">
              {data.latency.min_holding_min !== null ? `${data.latency.min_holding_min}m` : "--"}
              {" – "}
              {data.latency.max_holding_min !== null ? `${data.latency.max_holding_min}m` : "--"}
            </div>
          </div>

          {/* Slippage */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1 mb-1">
              <TrendingDown className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Slippage</span>
            </div>
            <div className="text-xl font-bold mb-0.5">
              {data.slippage.avg_pct_of_atr !== null ? `${data.slippage.avg_pct_of_atr}%` : "--"}
            </div>
            <div className={`text-[10px] ${qualityColors[data.slippage.quality] ?? "text-muted-foreground"}`}>
              {data.slippage.quality}
            </div>
          </div>

          {/* Spread */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1 mb-1">
              <BarChart2 className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Spread</span>
            </div>
            <div className="text-xl font-bold mb-0.5">
              {data.spread.avg_pts !== null ? `${data.spread.avg_pts} pts` : "--"}
            </div>
            <div className={`text-[10px] ${qualityColors[data.spread.quality] ?? "text-muted-foreground"}`}>
              {data.spread.quality}
              {data.spread.cost_pct !== null && (
                <span className="text-muted-foreground"> · {data.spread.cost_pct}% cost</span>
              )}
            </div>
          </div>
        </div>

        {/* Execution decisions + holding analysis */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

          {/* Execution decisions */}
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Execution Decision Rate</div>
            <div className="border border-border/40 rounded-md p-3 bg-background/40 space-y-2">
              <div className="flex justify-between text-xs">
                <span className="text-muted-foreground">Total decisions</span>
                <span className="font-bold">{dec.total}</span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-emerald-400">Approved</span>
                <span className="font-bold text-emerald-400">{dec.approved}</span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-amber-400">Blocked</span>
                <span className="font-bold text-amber-400">{dec.blocked}</span>
              </div>
              {dec.block_rate !== null && (
                <>
                  <div className="h-1 w-full bg-muted/30 rounded-full overflow-hidden">
                    <div className="h-full bg-amber-500 rounded-full" style={{ width: `${dec.block_rate}%` }} />
                  </div>
                  <div className="text-[10px] text-muted-foreground">Block rate: {dec.block_rate}%</div>
                </>
              )}
              {Object.entries(dec.block_reasons).length > 0 && (
                <div className="pt-1 border-t border-border/30 space-y-1">
                  {Object.entries(dec.block_reasons).slice(0, 4).map(([reason, count]) => (
                    <div key={reason} className="flex justify-between text-[10px]">
                      <span className="text-muted-foreground truncate pr-2">{reason}</span>
                      <span className="text-amber-400 shrink-0">{count}×</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Holding time analysis */}
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">P&L by Holding Time</div>
            <div className="space-y-1.5">
              {data.holding_analysis.filter(h => h.trades > 0).map(h => (
                <div key={h.bucket}
                  className="flex items-center justify-between text-xs px-2.5 py-2 border border-border/40 rounded bg-background/40">
                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground font-mono w-14">{h.bucket}</span>
                    <span className="text-muted-foreground">{h.trades} trades</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className={h.win_rate !== null && h.win_rate >= 50 ? "text-emerald-400" : "text-amber-400"}>
                      {h.win_rate !== null ? `${h.win_rate}%` : "--"}
                    </span>
                    <span className={`font-bold ${h.pnl_usd >= 0 ? "text-emerald-400" : "text-red-400"}`}>
                      {usd(h.pnl_usd)}
                    </span>
                  </div>
                </div>
              ))}
              {data.holding_analysis.every(h => h.trades === 0) && (
                <div className="text-center py-4 text-xs text-muted-foreground border border-dashed border-border/40 rounded">
                  No closed trades with holding time data
                </div>
              )}
            </div>
          </div>
        </div>

      </CardContent>
    </Card>
  );
}
