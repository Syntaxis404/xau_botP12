import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Activity, RefreshCw, TrendingUp, Shield, Zap } from "lucide-react";

export interface ForwardTestingData {
  mode: string;
  phase: string;
  status: string;
  updated_at: string | null;
  uptime_seconds: number;
  loop_alive: boolean;
  stability: {
    score: number | null;
    label: string;
    restart_count: number;
    crash_count: number;
    consecutive_failures: number;
  };
  signals_7d: {
    total: number;
    buy: number;
    sell: number;
    no_trade: number;
    per_day: number;
    sessions: Record<string, number>;
  };
  execution_7d: {
    total_trades: number;
    wins: number;
    losses: number;
    win_rate: number | null;
    pnl_usd: number;
  };
  data_quality: number;
  totals?: {
    all_closed_trades: number;
    all_signals_7d: number;
  };
  _stale?: boolean;
}

interface Props {
  data: ForwardTestingData | null;
  onRefresh?: () => void;
}

export default function ForwardTestingPanel({ data, onRefresh }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Activity className="w-3.5 h-3.5" /> Forward Testing
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-40 w-full" /></CardContent>
      </Card>
    );
  }

  const stab = data.stability;
  const ex7  = data.execution_7d;
  const sig7 = data.signals_7d;

  const stabColor = (s: number | null) => {
    if (s === null)  return "text-gray-400";
    if (s >= 85)     return "text-emerald-400";
    if (s >= 70)     return "text-blue-400";
    if (s >= 50)     return "text-amber-400";
    return "text-red-400";
  };

  const phaseColor = (phase: string) => {
    if (phase.includes("Mature"))    return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
    if (phase.includes("Active"))    return "bg-blue-500/10 text-blue-400 border-blue-500/20";
    if (phase.includes("Calibration")) return "bg-amber-500/10 text-amber-400 border-amber-500/20";
    return "bg-gray-500/10 text-gray-400 border-gray-500/20";
  };

  const pnlColor = (v: number) => v > 0 ? "text-emerald-400" : v < 0 ? "text-red-400" : "text-gray-400";
  const usd = (v: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 }).format(v);

  const qBar = (pct: number) => (
    <div className="h-1.5 w-full bg-muted/30 rounded-full overflow-hidden">
      <div
        className={`h-full rounded-full transition-all ${pct >= 70 ? "bg-emerald-500" : pct >= 40 ? "bg-amber-500" : "bg-red-500"}`}
        style={{ width: `${pct}%` }}
      />
    </div>
  );

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <Activity className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Forward Testing</CardTitle>
          {data._stale && (
            <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className={`text-[10px] rounded-sm uppercase ${phaseColor(data.phase)}`}>
            {data.phase}
          </Badge>
          {onRefresh && (
            <button onClick={onRefresh} className="text-muted-foreground hover:text-foreground transition-colors">
              <RefreshCw className="w-3 h-3" />
            </button>
          )}
        </div>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">

          {/* Stability */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1.5 mb-2">
              <Shield className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Bot Stability</span>
            </div>
            <div className={`text-2xl font-bold mb-0.5 ${stabColor(stab.score)}`}>
              {stab.score !== null ? `${stab.score}/100` : "--"}
            </div>
            <div className="text-xs text-muted-foreground mb-2">{stab.label}</div>
            {qBar(stab.score ?? 0)}
            <div className="mt-2 grid grid-cols-3 gap-1 text-[10px] text-muted-foreground">
              <div>Restarts<br /><span className="text-gray-300">{stab.restart_count}</span></div>
              <div>Crashes<br /><span className={stab.crash_count > 0 ? "text-amber-400" : "text-gray-300"}>{stab.crash_count}</span></div>
              <div>Consec.<br /><span className={stab.consecutive_failures > 0 ? "text-red-400" : "text-gray-300"}>{stab.consecutive_failures}</span></div>
            </div>
          </div>

          {/* Signals 7d */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1.5 mb-2">
              <Zap className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Signals · 7 Days</span>
            </div>
            <div className="text-2xl font-bold mb-0.5">{sig7.total}</div>
            <div className="text-xs text-muted-foreground mb-2">{sig7.per_day} signals/day</div>
            <div className="space-y-1">
              <div className="flex justify-between text-xs">
                <span className="text-emerald-400">BUY</span>
                <span>{sig7.buy}</span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-red-400">SELL</span>
                <span>{sig7.sell}</span>
              </div>
              <div className="flex justify-between text-xs">
                <span className="text-muted-foreground">No trade</span>
                <span>{sig7.no_trade}</span>
              </div>
            </div>
          </div>

          {/* Execution 7d */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1.5 mb-2">
              <TrendingUp className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Trades · 7 Days</span>
            </div>
            <div className="text-2xl font-bold mb-0.5">{ex7.total_trades}</div>
            <div className="text-xs text-muted-foreground mb-2">
              WR <span className={ex7.win_rate !== null && ex7.win_rate >= 50 ? "text-emerald-400" : "text-amber-400"}>
                {ex7.win_rate !== null ? `${ex7.win_rate}%` : "--"}
              </span>
            </div>
            <div className={`text-base font-bold ${pnlColor(ex7.pnl_usd)}`}>
              {ex7.pnl_usd >= 0 ? "+" : ""}{usd(ex7.pnl_usd)}
            </div>
            <div className="mt-2 text-xs text-muted-foreground">
              <span className="text-emerald-400">{ex7.wins}W</span>
              {" / "}
              <span className="text-red-400">{ex7.losses}L</span>
            </div>
          </div>

          {/* Data Quality */}
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="flex items-center gap-1.5 mb-2">
              <Activity className="w-3 h-3 text-muted-foreground" />
              <span className="text-[10px] text-muted-foreground uppercase tracking-widest">Data Quality</span>
            </div>
            <div className={`text-2xl font-bold mb-0.5 ${data.data_quality >= 70 ? "text-emerald-400" : data.data_quality >= 40 ? "text-amber-400" : "text-red-400"}`}>
              {data.data_quality}/100
            </div>
            <div className="text-xs text-muted-foreground mb-2">
              {data.data_quality < 40 ? "Accumulating data" : data.data_quality < 70 ? "Sufficient for analysis" : "Rich dataset"}
            </div>
            {qBar(data.data_quality)}
            {data.totals && (
              <div className="mt-2 text-[10px] text-muted-foreground">
                {data.totals.all_closed_trades} total trades in history
              </div>
            )}
          </div>

        </div>

        {/* Loop status footer */}
        <div className="mt-3 flex items-center gap-2 text-[11px] text-muted-foreground">
          <span className={`w-1.5 h-1.5 rounded-full ${data.loop_alive ? "bg-emerald-500" : "bg-gray-500"}`} />
          <span>Loop {data.loop_alive ? "alive" : "inactive"}</span>
          {data.updated_at && (
            <span className="ml-auto">
              Updated {new Date(data.updated_at).toLocaleTimeString()}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
