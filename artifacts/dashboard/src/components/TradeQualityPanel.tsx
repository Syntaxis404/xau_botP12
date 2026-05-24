import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { BarChart3, AlertTriangle } from "lucide-react";

export interface TradeQualityData {
  updated_at: string | null;
  total_trades: number;
  quality_index: number | null;
  distribution: Record<string, {
    count: number;
    wins: number;
    losses: number;
    win_rate: number | null;
    pnl_usd: number;
    avg_score: number | null;
  }>;
  by_strategy: Record<string, {
    trades: number;
    high: number;
    medium: number;
    low: number;
    avoidable: number;
  }>;
  avoidable_losses_detail: {
    date: string;
    score: number | null;
    pnl_usd: number;
    strategy: string;
    signal: string;
  }[];
  quality_trend: {
    date: string;
    score: number | null;
    category: string;
    is_win: boolean;
    pnl_usd: number;
    strategy: string;
  }[];
  _stale?: boolean;
}

interface Props { data: TradeQualityData | null; }

const CATEGORIES = [
  { key: "high_quality",      label: "High Quality",   color: "text-emerald-400", bg: "bg-emerald-500/10 border-emerald-500/20" },
  { key: "medium_quality",    label: "Medium Quality", color: "text-blue-400",    bg: "bg-blue-500/10 border-blue-500/20" },
  { key: "low_quality",       label: "Low Quality",    color: "text-amber-400",   bg: "bg-amber-500/10 border-amber-500/20" },
  { key: "avoidable_loss",    label: "Avoidable Loss", color: "text-red-400",     bg: "bg-red-500/10 border-red-500/20" },
  { key: "high_quality_loss", label: "HQ Loss",        color: "text-orange-400",  bg: "bg-orange-500/10 border-orange-500/20" },
  { key: "unscored",          label: "Unscored",       color: "text-gray-400",    bg: "bg-gray-500/10 border-gray-500/20" },
];

export default function TradeQualityPanel({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <BarChart3 className="w-3.5 h-3.5" /> Trade Quality
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-48 w-full" /></CardContent>
      </Card>
    );
  }

  const usd = (v: number) =>
    new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 }).format(v);

  const total = data.total_trades;
  const activeCats = CATEGORIES.filter(c => (data.distribution[c.key]?.count ?? 0) > 0);

  const indexColor = (v: number | null) => {
    if (v === null) return "text-gray-400";
    if (v >= 75) return "text-emerald-400";
    if (v >= 55) return "text-blue-400";
    if (v >= 35) return "text-amber-400";
    return "text-red-400";
  };

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Trade Quality</CardTitle>
          {data._stale && <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>}
        </div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <span>{total} total trades</span>
          {data.quality_index !== null && (
            <span className={`font-bold ${indexColor(data.quality_index)}`}>
              Index {data.quality_index}/100
            </span>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">

        {/* Distribution bar */}
        {total > 0 && (
          <div className="space-y-1">
            <div className="flex h-3 rounded-full overflow-hidden gap-px">
              {CATEGORIES.map(cat => {
                const n = data.distribution[cat.key]?.count ?? 0;
                if (n === 0) return null;
                const pct = (n / total) * 100;
                const barCol =
                  cat.key === "high_quality"      ? "bg-emerald-500" :
                  cat.key === "medium_quality"     ? "bg-blue-500" :
                  cat.key === "low_quality"        ? "bg-amber-500" :
                  cat.key === "avoidable_loss"     ? "bg-red-500" :
                  cat.key === "high_quality_loss"  ? "bg-orange-500" : "bg-gray-600";
                return <div key={cat.key} style={{ width: `${pct}%` }} className={`${barCol} min-w-[2px]`} title={`${cat.label}: ${n}`} />;
              })}
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-1">
              {activeCats.map(cat => (
                <span key={cat.key} className={`text-[10px] ${cat.color}`}>
                  {cat.label}: {data.distribution[cat.key]?.count ?? 0}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Category detail grid */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {activeCats.map(cat => {
            const d = data.distribution[cat.key] ?? { count: 0, wins: 0, losses: 0, win_rate: null, pnl_usd: 0, avg_score: null };
            return (
              <div key={cat.key} className={`border rounded-md p-2.5 ${cat.bg}`}>
                <div className={`text-[10px] uppercase tracking-widest font-bold mb-1 ${cat.color}`}>
                  {cat.label}
                </div>
                <div className="text-sm font-bold">{d.count} trades</div>
                <div className="text-[10px] text-muted-foreground mt-1 space-y-0.5">
                  {d.win_rate !== null && <div>WR {d.win_rate}%</div>}
                  <div className={d.pnl_usd >= 0 ? "text-emerald-400" : "text-red-400"}>
                    {usd(d.pnl_usd)}
                  </div>
                  {d.avg_score !== null && <div>Avg score {d.avg_score}</div>}
                </div>
              </div>
            );
          })}
          {activeCats.length === 0 && (
            <div className="col-span-3 text-center py-6 text-xs text-muted-foreground border border-dashed border-border/40 rounded">
              No trade quality data — run the bot to collect trades
            </div>
          )}
        </div>

        {/* Avoidable losses */}
        {data.avoidable_losses_detail.length > 0 && (
          <div>
            <div className="flex items-center gap-1.5 mb-2">
              <AlertTriangle className="w-3 h-3 text-red-400" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Recent Avoidable Losses</span>
            </div>
            <div className="space-y-1">
              {data.avoidable_losses_detail.slice(-5).map((loss, i) => (
                <div key={`avoidable-${loss.date}-${loss.strategy ?? ''}-${i}`}
                  className="flex items-center justify-between text-xs px-2.5 py-1.5 border border-red-500/20 bg-red-500/5 rounded">
                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground">{loss.date}</span>
                    <span className="text-red-400">{loss.signal}</span>
                    <span className="text-muted-foreground">{loss.strategy?.replace(/_/g, " ")}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-amber-400">score {loss.score ?? "--"}</span>
                    <span className="text-red-400 font-bold">{usd(loss.pnl_usd)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Strategy quality */}
        {Object.keys(data.by_strategy).length > 0 && (
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Quality by Strategy</div>
            <div className="space-y-1">
              {Object.entries(data.by_strategy).map(([strat, stats]) => {
                const n = stats.trades;
                if (n === 0) return null;
                return (
                  <div key={strat} className="flex items-center gap-3 text-xs px-2 py-1.5 border border-border/30 rounded bg-background/30">
                    <span className="text-muted-foreground min-w-[120px] truncate">{strat.replace(/_/g, " ")}</span>
                    <div className="flex-1 flex h-2 rounded-full overflow-hidden gap-px">
                      {stats.high    > 0 && <div className="bg-emerald-500" style={{ width: `${stats.high    / n * 100}%` }} />}
                      {stats.medium  > 0 && <div className="bg-blue-500"    style={{ width: `${stats.medium  / n * 100}%` }} />}
                      {stats.low     > 0 && <div className="bg-amber-500"   style={{ width: `${stats.low     / n * 100}%` }} />}
                      {stats.avoidable > 0 && <div className="bg-red-500"   style={{ width: `${stats.avoidable / n * 100}%` }} />}
                    </div>
                    <span className="text-muted-foreground shrink-0">{n} trades</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

      </CardContent>
    </Card>
  );
}
