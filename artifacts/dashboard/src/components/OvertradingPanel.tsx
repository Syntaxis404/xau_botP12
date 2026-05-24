import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AlertOctagon, TrendingUp, Repeat2, Clock } from "lucide-react";

export interface OvertradingData {
  updated_at: string | null;
  risk_score: number;
  risk_label: string;
  excess_operations: {
    event_count: number;
    events: { window_start: string; trades_in_window: number; limit: number }[];
    window_minutes: number;
    max_per_window: number;
  };
  unnecessary_entries: {
    count: number;
    threshold: number;
    recent: { open_time: string; score: number; signal: string; strategy: string; outcome: string }[];
  };
  repetitive_signals: {
    count: number;
    recent: { time: string; signal: string; gap_min: number; strategy1: string; strategy2: string }[];
  };
  bad_conditions: {
    count: number;
    recent: { open_time: string; reasons: string[]; signal: string; outcome: string; pnl_usd: number }[];
  };
  frequency: {
    avg_daily_trades: number;
    max_daily_trades: number;
    overtraded_days: number;
    total_days: number;
  };
  cooldown_active: boolean;
  cooldown_reason: string | null;
  _stale?: boolean;
}

interface Props { data: OvertradingData | null; }

const riskColor = (label: string) => {
  if (label === "Low")      return { text: "text-emerald-400", bg: "bg-emerald-500/10 border-emerald-500/20" };
  if (label === "Moderate") return { text: "text-amber-400",   bg: "bg-amber-500/10 border-amber-500/20" };
  if (label === "High")     return { text: "text-orange-400",  bg: "bg-orange-500/10 border-orange-500/20" };
  return { text: "text-red-400", bg: "bg-red-500/10 border-red-500/20" };
};

export default function OvertradingPanel({ data }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <AlertOctagon className="w-3.5 h-3.5" /> Overtrading Detection
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-40 w-full" /></CardContent>
      </Card>
    );
  }

  const { text, bg } = riskColor(data.risk_label);
  const ex  = data.excess_operations;
  const un  = data.unnecessary_entries;
  const rep = data.repetitive_signals;
  const bad = data.bad_conditions;
  const freq = data.frequency;

  const riskBar = (
    <div className="h-1.5 w-full bg-muted/30 rounded-full overflow-hidden">
      <div
        className={`h-full rounded-full transition-all ${data.risk_score >= 70 ? "bg-red-500" : data.risk_score >= 50 ? "bg-orange-500" : data.risk_score >= 25 ? "bg-amber-500" : "bg-emerald-500"}`}
        style={{ width: `${data.risk_score}%` }}
      />
    </div>
  );

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <AlertOctagon className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Overtrading Detection</CardTitle>
          {data._stale && <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>}
        </div>
        <div className="flex items-center gap-2">
          {data.cooldown_active && (
            <Badge variant="outline" className="text-amber-400 border-amber-500/20 bg-amber-500/10 text-[10px]">
              Cooldown active
            </Badge>
          )}
          <Badge variant="outline" className={`text-[10px] rounded-sm ${bg} ${text}`}>
            {data.risk_label} risk
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">

        {/* Risk score + 4 metrics */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className={`col-span-2 sm:col-span-1 border rounded-md p-3 ${bg}`}>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">OT Risk</div>
            <div className={`text-2xl font-bold mb-1 ${text}`}>{data.risk_score}</div>
            {riskBar}
            <div className={`mt-1 text-[10px] ${text}`}>{data.risk_label}</div>
          </div>

          {[
            { label: "Excess Ops", icon: TrendingUp, value: ex.event_count, sub: `>${ex.max_per_window} trades/${ex.window_minutes}min`, color: ex.event_count > 0 ? "text-red-400" : "text-emerald-400" },
            { label: "Unnecessary", icon: AlertOctagon, value: un.count, sub: `score < ${un.threshold}`, color: un.count > 5 ? "text-red-400" : un.count > 0 ? "text-amber-400" : "text-emerald-400" },
            { label: "Repetitive", icon: Repeat2, value: rep.count, sub: "same dir ≤30min", color: rep.count > 3 ? "text-red-400" : rep.count > 0 ? "text-amber-400" : "text-emerald-400" },
            { label: "Bad Cond.", icon: Clock, value: bad.count, sub: "poor regime/vol", color: bad.count > 5 ? "text-red-400" : bad.count > 0 ? "text-amber-400" : "text-emerald-400" },
          ].map(m => (
            <div key={m.label} className="border border-border/40 rounded-md p-3 bg-background/40">
              <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">{m.label}</div>
              <div className={`text-xl font-bold ${m.color}`}>{m.value}</div>
              <div className="text-[10px] text-muted-foreground mt-0.5">{m.sub}</div>
            </div>
          ))}
        </div>

        {/* Frequency */}
        <div className="grid grid-cols-4 gap-3">
          {[
            { label: "Avg/Day", value: freq.avg_daily_trades },
            { label: "Max/Day", value: freq.max_daily_trades, alert: freq.max_daily_trades > 5 },
            { label: "OT Days", value: freq.overtraded_days, alert: freq.overtraded_days > 0 },
            { label: "Total Days", value: freq.total_days },
          ].map(f => (
            <div key={f.label} className="border border-border/40 rounded-md p-2.5 bg-background/40 text-center">
              <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">{f.label}</div>
              <div className={`text-lg font-bold ${"alert" in f && f.alert ? "text-amber-400" : ""}`}>{f.value}</div>
            </div>
          ))}
        </div>

        {/* Recent excess events */}
        {ex.events.length > 0 && (
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1.5">Excess Operation Windows</div>
            <div className="space-y-1">
              {ex.events.slice(-3).map((ev, i) => (
                <div key={`excess-${ev.window_start}-${i}`} className="flex items-center justify-between px-2.5 py-1.5 text-xs border border-red-500/20 bg-red-500/5 rounded">
                  <span className="text-muted-foreground">{new Date(ev.window_start).toLocaleString()}</span>
                  <span className="text-red-400 font-bold">{ev.trades_in_window} trades in {ex.window_minutes}min window</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Recent bad condition entries */}
        {bad.recent.length > 0 && (
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1.5">Recent Bad-Condition Entries</div>
            <div className="space-y-1">
              {bad.recent.slice(-4).map((b, i) => (
                <div key={`bad-${b.open_time ?? ''}-${b.signal ?? ''}-${i}`} className="flex items-center justify-between px-2.5 py-1.5 text-xs border border-amber-500/20 bg-amber-500/5 rounded">
                  <div>
                    <span className="text-muted-foreground mr-2">{b.open_time}</span>
                    <span className="text-amber-400">{b.reasons.join(" · ")}</span>
                  </div>
                  <span className={b.pnl_usd < 0 ? "text-red-400" : "text-emerald-400"}>
                    {b.pnl_usd >= 0 ? "+" : ""}{b.pnl_usd.toFixed(2)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {data.risk_score === 0 && (
          <div className="text-center py-3 text-xs text-emerald-400 border border-emerald-500/20 bg-emerald-500/5 rounded">
            ✓ No overtrading patterns detected
          </div>
        )}
      </CardContent>
    </Card>
  );
}
