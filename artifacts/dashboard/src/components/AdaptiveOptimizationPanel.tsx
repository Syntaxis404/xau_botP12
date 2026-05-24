import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { Settings2, Play, TrendingUp, AlertCircle } from "lucide-react";
import type { AdaptiveOptimizationData } from "@/hooks/use-bot-data";

interface Props {
  data: AdaptiveOptimizationData | null;
  onRunOptimization?: () => void;
}

const verdictColor = (v: string) => {
  if (v.includes("Favourable") || v.includes("Optimal"))   return "text-emerald-400";
  if (v.includes("Neutral") || v.includes("Acceptable"))   return "text-blue-400";
  if (v.includes("Weak") || v.includes("Underperform"))    return "text-amber-400";
  if (v.includes("Avoid"))                                  return "text-red-400";
  return "text-muted-foreground";
};

const impactBadge = (impact: string) => {
  const base = "text-[10px] px-1.5 py-0.5 rounded font-bold uppercase";
  if (impact === "High")   return `${base} bg-red-500/20 text-red-400`;
  if (impact === "Medium") return `${base} bg-amber-500/20 text-amber-400`;
  return `${base} bg-gray-500/20 text-gray-400`;
};

export default function AdaptiveOptimizationPanel({ data, onRunOptimization }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Settings2 className="w-3.5 h-3.5" /> Adaptive Optimization
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-48 w-full" /></CardContent>
      </Card>
    );
  }

  const thresh      = data.score_threshold;
  const threshChanged = thresh.optimal !== thresh.current;

  const readyBar = (
    <div className="h-1 w-full bg-muted/30 rounded-full overflow-hidden">
      <div
        className={`h-full rounded-full ${data.optimization_score >= 80 ? "bg-emerald-500" : data.optimization_score >= 40 ? "bg-amber-500" : "bg-red-500"}`}
        style={{ width: `${data.optimization_score}%` }}
      />
    </div>
  );

  // Computed booleans for bottom section — avoids adjacent conditional siblings
  const hasActions  = data.suggested_actions.length > 0;
  const showAllGood = !hasActions && data.data_points > 0;

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <Settings2 className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">Adaptive Optimization</CardTitle>
          {data._stale && (
            <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className={`text-[10px] rounded-sm ${
            data.optimization_score >= 80 ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" :
            data.optimization_score >= 40 ? "bg-amber-500/10 text-amber-400 border-amber-500/20" :
            "bg-gray-500/10 text-gray-400 border-gray-500/20"
          }`}>
            {data.optimization_status}
          </Badge>
          {onRunOptimization && (
            <Button variant="outline" size="sm" onClick={onRunOptimization}
              className="h-6 px-2 text-[10px] border-border/50">
              <Play className="w-2.5 h-2.5 mr-1" /> Run
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">

        {/* Top stats row */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Data Points</div>
            <div className="text-xl font-bold">{data.data_points}</div>
            {readyBar}
            <div className="mt-1 text-[10px] text-muted-foreground">{data.optimization_score}% ready</div>
          </div>
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Recent WR</div>
            <div className={`text-xl font-bold ${data.recent_win_rate !== null && data.recent_win_rate >= 50 ? "text-emerald-400" : "text-amber-400"}`}>
              {data.recent_win_rate !== null ? `${data.recent_win_rate}%` : "--"}
            </div>
            <div className="text-[10px] text-muted-foreground">Last 30 trades</div>
          </div>
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Score Threshold</div>
            <div className="flex items-end gap-2">
              <span className="text-xl font-bold">{thresh.current}</span>
              {threshChanged && (
                <span className="text-xs text-amber-400 mb-0.5">→ {thresh.optimal}</span>
              )}
            </div>
            <div className="text-[10px] text-muted-foreground">
              {thresh.confidence} confidence
            </div>
          </div>
          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Risk Mode</div>
            <div className="text-xl font-bold">{data.risk_mode.current}</div>
            {data.risk_mode.suggested && data.risk_mode.suggested !== data.risk_mode.current && (
              <div className="text-[10px] text-amber-400 mt-0.5">→ {data.risk_mode.suggested} suggested</div>
            )}
          </div>
        </div>

        {/* Regime + Session analysis side by side */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Regime Performance</div>
            <div className="space-y-1.5">
              {data.regime_analysis.length === 0 ? (
                <div className="text-center py-3 text-xs text-muted-foreground border border-dashed border-border/40 rounded">No data</div>
              ) : data.regime_analysis.map(r => (
                <div key={r.regime}
                  className="flex items-center justify-between text-xs px-2.5 py-1.5 border border-border/40 rounded bg-background/40">
                  <div>
                    <span className="font-semibold">{r.regime}</span>
                    <span className="text-muted-foreground ml-2">{r.trades} trades</span>
                  </div>
                  <div className="text-right">
                    <div className={r.win_rate !== null && r.win_rate >= 50 ? "text-emerald-400" : "text-amber-400"}>
                      {r.win_rate !== null ? `${r.win_rate}%` : "--"}
                    </div>
                    <div className={`text-[10px] ${verdictColor(r.verdict)}`}>{r.verdict.split(" — ")[0]}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Session Performance</div>
            <div className="space-y-1.5">
              {data.session_analysis.length === 0 ? (
                <div className="text-center py-3 text-xs text-muted-foreground border border-dashed border-border/40 rounded">No data</div>
              ) : data.session_analysis.map(s => (
                <div key={s.session}
                  className="flex items-center justify-between text-xs px-2.5 py-1.5 border border-border/40 rounded bg-background/40">
                  <div>
                    <span className="font-semibold capitalize">{s.session}</span>
                    <span className="text-muted-foreground ml-2">{s.trades} trades</span>
                  </div>
                  <div className="text-right">
                    <div className={s.win_rate !== null && s.win_rate >= 50 ? "text-emerald-400" : "text-amber-400"}>
                      {s.win_rate !== null ? `${s.win_rate}%` : "--"}
                    </div>
                    <div className={`text-[10px] ${verdictColor(s.verdict)}`}>{s.verdict}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/*
          ── Bottom status slots ────────────────────────────────────────────
          Both always rendered — shown/hidden via className.
          Two adjacent {cond && <X>} siblings cause insertBefore when actions
          appear/disappear, because React sees sibling index changes.
        */}

        {/* Suggested actions — visible when actions exist */}
        <div className={hasActions ? "block" : "hidden"}>
          <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Suggested Actions</div>
          <div className="space-y-2">
            {data.suggested_actions.map((action, i) => (
              <div key={i}
                className="flex items-start gap-3 px-3 py-2.5 border border-amber-500/20 bg-amber-500/5 rounded-md text-xs">
                <AlertCircle className="w-3 h-3 text-amber-400 mt-0.5 shrink-0" />
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-0.5">
                    <span className="font-semibold">{action.parameter}</span>
                    <span className={impactBadge(action.impact)}>{action.impact}</span>
                  </div>
                  <div className="text-muted-foreground">
                    {String(action.current)} → <span className="text-emerald-400">{String(action.suggested)}</span>
                    <span className="ml-2 text-muted-foreground/60">({action.confidence} confidence)</span>
                  </div>
                  <div className="text-muted-foreground/60 mt-0.5">{action.reason}</div>
                </div>
                <TrendingUp className="w-3 h-3 text-emerald-400 mt-0.5 shrink-0" />
              </div>
            ))}
          </div>
        </div>

        {/* All-good notice — visible when no actions and has data */}
        <div className={showAllGood
          ? "text-center py-2 text-xs text-emerald-400 border border-emerald-500/20 bg-emerald-500/5 rounded"
          : "hidden"}>
          ✓ Parameters are well-calibrated — no adjustments needed
        </div>

      </CardContent>
    </Card>
  );
}
