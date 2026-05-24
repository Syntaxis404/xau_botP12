import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Brain, AlertCircle, CheckCircle, Play } from "lucide-react";
import { Button } from "@/components/ui/button";

export interface CalibrationData {
  updated_at: string | null;
  calibration_confidence: number;
  calibration_status: string;
  data_points: number;
  overall_accuracy: number | null;
  score_thresholds: {
    current_high: number;
    current_medium: number;
    suggested_min: number;
    avg_score_wins: number | null;
    avg_score_losses: number | null;
    score_separation: number | null;
  };
  filter_precision: {
    bucket: string;
    trades: number;
    wins: number;
    win_rate: number | null;
    precision: string;
  }[];
  strategy_effectiveness: {
    name: string;
    display_name: string;
    trades: number;
    wins: number;
    win_rate: number | null;
    pnl_usd: number;
    effectiveness: string;
    auto_disabled: boolean;
    recommendation: string;
  }[];
  execution_decisions: {
    total: number;
    approved: number;
    blocked: number;
    block_rate: number | null;
  };
  recommendations: string[];
  _stale?: boolean;
}

interface Props {
  data: CalibrationData | null;
  onRunCalibration?: () => void;
}

const effectivenessColor = (eff: string) => {
  if (eff === "Effective")       return "text-emerald-400";
  if (eff === "Moderate")        return "text-blue-400";
  if (eff === "Underperforming") return "text-amber-400";
  if (eff === "Ineffective")     return "text-red-400";
  return "text-muted-foreground";
};

const precisionColor = (p: string) => {
  if (p.includes("High"))     return "text-emerald-400";
  if (p.includes("Adequate")) return "text-blue-400";
  if (p.includes("Low"))      return "text-amber-400";
  if (p.includes("Poor"))     return "text-red-400";
  return "text-muted-foreground";
};

const confBar = (pct: number) => (
  <div className="h-1 w-full bg-muted/30 rounded-full overflow-hidden">
    <div
      className={`h-full rounded-full ${pct >= 80 ? "bg-emerald-500" : pct >= 50 ? "bg-amber-500" : "bg-red-500"}`}
      style={{ width: `${pct}%` }}
    />
  </div>
);

export default function AiCalibrationPanel({ data, onRunCalibration }: Props) {
  if (!data) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Brain className="w-3.5 h-3.5" /> AI Calibration
          </CardTitle>
        </CardHeader>
        <CardContent><Skeleton className="h-52 w-full" /></CardContent>
      </Card>
    );
  }

  const thresh = data.score_thresholds;

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-start justify-between">
        <div className="flex items-center gap-2">
          <Brain className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">AI Calibration</CardTitle>
          {data._stale && (
            <Badge variant="outline" className="text-amber-500 border-amber-500/20 bg-amber-500/10 text-[10px]">STALE</Badge>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className={`text-[10px] rounded-sm ${
            data.calibration_status === "Well calibrated" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" :
            data.calibration_status === "Calibrated"      ? "bg-blue-500/10 text-blue-400 border-blue-500/20" :
            data.calibration_status === "Calibrating"     ? "bg-amber-500/10 text-amber-400 border-amber-500/20" :
            "bg-gray-500/10 text-gray-400 border-gray-500/20"
          }`}>
            {data.calibration_status}
          </Badge>
          {onRunCalibration && (
            <Button variant="outline" size="sm" onClick={onRunCalibration}
              className="h-6 px-2 text-[10px] border-border/50">
              <Play className="w-2.5 h-2.5 mr-1" /> Run
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">

        {/* Top row: confidence + accuracy + threshold */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">

          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Confidence</div>
            <div className={`text-xl font-bold mb-1 ${data.calibration_confidence >= 80 ? "text-emerald-400" : data.calibration_confidence >= 50 ? "text-amber-400" : "text-red-400"}`}>
              {data.calibration_confidence}%
            </div>
            {confBar(data.calibration_confidence)}
            <div className="mt-1.5 text-[10px] text-muted-foreground">{data.data_points} trades analyzed</div>
          </div>

          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Overall Accuracy</div>
            <div className={`text-xl font-bold mb-1 ${
              data.overall_accuracy !== null && data.overall_accuracy >= 55 ? "text-emerald-400" :
              data.overall_accuracy !== null && data.overall_accuracy >= 45 ? "text-amber-400" : "text-red-400"
            }`}>
              {data.overall_accuracy !== null ? `${data.overall_accuracy}%` : "--"}
            </div>
            <div className="text-[10px] text-muted-foreground">
              Win scores avg: <span className="text-emerald-400">{thresh.avg_score_wins ?? "--"}</span>
              {" / "}
              Loss scores avg: <span className="text-red-400">{thresh.avg_score_losses ?? "--"}</span>
            </div>
          </div>

          <div className="border border-border/40 rounded-md p-3 bg-background/40">
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-1">Score Threshold</div>
            <div className="flex items-end gap-2 mb-1">
              <span className="text-xl font-bold">{thresh.current_medium}</span>
              {thresh.suggested_min !== thresh.current_medium && (
                <span className="text-xs text-amber-400 mb-0.5">→ {thresh.suggested_min} suggested</span>
              )}
            </div>
            <div className="text-[10px] text-muted-foreground">
              Separation: <span className={thresh.score_separation !== null && thresh.score_separation >= 15 ? "text-emerald-400" : "text-amber-400"}>
                {thresh.score_separation !== null ? `${thresh.score_separation} pts` : "--"}
              </span>
            </div>
          </div>
        </div>

        {/* Filter precision + Strategy effectiveness side by side */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

          {/* Filter Precision */}
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Filter Precision by Grade</div>
            <div className="space-y-2">
              {data.filter_precision.map(fp => (
                <div key={fp.bucket}
                  className="flex items-center justify-between p-2 border border-border/40 rounded bg-background/40 text-xs">
                  <div className="flex items-center gap-2">
                    <span className={`uppercase font-bold text-[10px] px-1.5 py-0.5 rounded ${
                      fp.bucket === "high"   ? "bg-emerald-500/20 text-emerald-400" :
                      fp.bucket === "medium" ? "bg-amber-500/20 text-amber-400" :
                      "bg-red-500/20 text-red-400"
                    }`}>{fp.bucket}</span>
                    <span className="text-muted-foreground">{fp.trades} trades</span>
                  </div>
                  <div className="text-right">
                    <div className={`font-semibold ${fp.win_rate !== null && fp.win_rate >= 55 ? "text-emerald-400" : fp.win_rate !== null && fp.win_rate >= 40 ? "text-amber-400" : "text-red-400"}`}>
                      {fp.win_rate !== null ? `${fp.win_rate}% WR` : "--"}
                    </div>
                    <div className={`text-[10px] ${precisionColor(fp.precision)}`}>{fp.precision}</div>
                  </div>
                </div>
              ))}
              {data.filter_precision.length === 0 && (
                <div className="text-center py-4 text-xs text-muted-foreground">No scored trades yet</div>
              )}
            </div>
          </div>

          {/* Strategy Effectiveness */}
          <div>
            <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Strategy Effectiveness</div>
            <div className="space-y-2">
              {data.strategy_effectiveness.map(s => (
                <div key={s.name}
                  className="flex items-center justify-between p-2 border border-border/40 rounded bg-background/40 text-xs">
                  <div>
                    <div className="font-semibold text-[11px] flex items-center gap-1.5">
                      <span className={`w-1.5 h-1.5 rounded-full ${s.auto_disabled ? "bg-gray-500" : "bg-emerald-500"}`} />
                      {s.display_name}
                    </div>
                    <div className="text-muted-foreground text-[10px] mt-0.5">{s.recommendation}</div>
                  </div>
                  <div className="text-right">
                    <div className={`font-semibold ${effectivenessColor(s.effectiveness)}`}>{s.effectiveness}</div>
                    <div className="text-[10px] text-muted-foreground">
                      {s.win_rate !== null ? `${s.win_rate}% WR` : "--"} · {s.trades} trades
                    </div>
                  </div>
                </div>
              ))}
              {data.strategy_effectiveness.length === 0 && (
                <div className="text-center py-4 text-xs text-muted-foreground">No strategy data yet</div>
              )}
            </div>
          </div>
        </div>

        {/*
          ── Recommendations ─────────────────────────────────────────────────
          Always rendered — shown/hidden via className.
          A bare {cond && <div>} as the final sibling causes insertBefore when
          recommendations go from [] to non-empty, because React tracks the
          sibling slot and tries to insert before the next sibling (which may
          be undefined), crashing the reconciler.
        */}
        <div className={data.recommendations.length > 0
          ? "border border-border/40 rounded-md p-3 bg-background/40"
          : "hidden"}>
          <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Recommendations</div>
          <ul className="space-y-1">
            {data.recommendations.map((rec, i) => (
              <li key={i} className="flex items-start gap-2 text-xs">
                {rec.includes("no immediate") ? (
                  <CheckCircle className="w-3 h-3 text-emerald-400 mt-0.5 shrink-0" />
                ) : (
                  <AlertCircle className="w-3 h-3 text-amber-400 mt-0.5 shrink-0" />
                )}
                <span className={rec.includes("no immediate") ? "text-emerald-400/80" : "text-foreground/80"}>
                  {rec}
                </span>
              </li>
            ))}
          </ul>
        </div>

      </CardContent>
    </Card>
  );
}
