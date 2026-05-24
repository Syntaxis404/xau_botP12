import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Brain, TrendingUp, Minus, AlertTriangle, CheckCircle2,
  Skull, Zap, BarChart3, Target, Clock, ChevronRight,
  Activity,
} from "lucide-react";

// ── Types ────────────────────────────────────────────────────────────────────

interface MarketState {
  classification: string | null;
  confidence: number | null;
  bias: string | null;
  risk_level: string | null;
  reasoning: string | null;
  trade_recommendation: string | null;
  scores: Record<string, number> | null;
}

interface TradeFilterState {
  signal: string | null;
  approved: boolean | null;
  probability_score: number | null;
  confidence_enhancement: number | null;
  rejection_reasons: string[];
  risk_warnings: string[];
  recommendation: string | null;
  factors: Record<string, number> | null;
}

interface AnomalyState {
  detected: boolean;
  type: string;
  severity: string;
  description: string | null;
  spread_zscore: number | null;
  atr_zscore: number | null;
  recommended_action: string;
  window_size: number;
}

interface OptimizationState {
  available: boolean;
  message: string | null;
  trades_analyzed: number;
  best_hours: number[];
  worst_hours: number[];
  best_sessions: string[];
  best_strategies: string[];
  avg_win_score: number | null;
  avg_loss_score: number | null;
  loss_cluster_detected: boolean;
  recommendations: string[];
  session_win_rates: Record<string, number>;
  strategy_win_rates: Record<string, number>;
}

export interface AiState {
  available: boolean;
  updated_at: string | null;
  cycle_count: number;
  price: number | null;
  signal: string | null;
  session: string | null;
  market: MarketState;
  trade_filter: TradeFilterState;
  anomaly: AnomalyState;
  optimization: OptimizationState;
  _stale?: boolean;
}

interface Props {
  data: AiState | null | undefined;
}

// ── Config maps ───────────────────────────────────────────────────────────────

const CLASS_CONFIG: Record<string, { label: string; color: string; bg: string; border: string; icon: React.ReactNode }> = {
  trending:  { label: "TENDENCIA",  color: "text-blue-400",    bg: "bg-blue-500/10",    border: "border-blue-500/20",    icon: <TrendingUp className="h-4 w-4" /> },
  ranging:   { label: "RANGO",      color: "text-amber-400",   bg: "bg-amber-500/10",   border: "border-amber-500/20",   icon: <Minus className="h-4 w-4" /> },
  favorable: { label: "FAVORABLE",  color: "text-emerald-400", bg: "bg-emerald-500/10", border: "border-emerald-500/20", icon: <CheckCircle2 className="h-4 w-4" /> },
  unstable:  { label: "INESTABLE",  color: "text-orange-400",  bg: "bg-orange-500/10",  border: "border-orange-500/20",  icon: <AlertTriangle className="h-4 w-4" /> },
  dangerous: { label: "PELIGROSO",  color: "text-red-400",     bg: "bg-red-500/10",     border: "border-red-500/20",     icon: <Skull className="h-4 w-4" /> },
};

const SEVERITY_CONFIG: Record<string, { color: string; bg: string; label: string }> = {
  none:     { color: "text-emerald-400", bg: "bg-emerald-500/10", label: "NORMAL" },
  low:      { color: "text-amber-400",   bg: "bg-amber-500/10",   label: "BAJO" },
  medium:   { color: "text-orange-400",  bg: "bg-orange-500/10",  label: "MEDIO" },
  high:     { color: "text-red-400",     bg: "bg-red-500/10",     label: "ALTO" },
  critical: { color: "text-red-500",     bg: "bg-red-500/20",     label: "CRÍTICO" },
};

const REC_CONFIG: Record<string, { label: string; color: string }> = {
  enter:     { label: "ENTRAR",     color: "text-emerald-400" },
  wait:      { label: "ESPERAR",    color: "text-amber-400" },
  skip:      { label: "OMITIR",     color: "text-red-400" },
  avoid:     { label: "EVITAR",     color: "text-red-500" },
  no_signal: { label: "SIN SEÑAL",  color: "text-muted-foreground" },
  aggressive:{ label: "AGRESIVO",   color: "text-emerald-400" },
  normal:    { label: "NORMAL",     color: "text-blue-400" },
  cautious:  { label: "CAUTELOSO",  color: "text-amber-400" },
};

const SCORE_LABELS: Record<string, string> = {
  trending:  "Tendencia",
  ranging:   "Rango",
  dangerous: "Peligroso",
  unstable:  "Inestable",
  favorable: "Favorable",
};

const SCORE_COLORS: Record<string, string> = {
  trending:  "bg-blue-500",
  ranging:   "bg-amber-500",
  dangerous: "bg-red-600",
  unstable:  "bg-orange-500",
  favorable: "bg-emerald-500",
};

// ── Sub-components ────────────────────────────────────────────────────────────

function ConfidenceBar({ value, color = "bg-blue-500", label }: { value: number; color?: string; label?: string }) {
  return (
    <div className="flex items-center gap-2">
      {label && <span className="text-xs text-muted-foreground w-16 shrink-0">{label}</span>}
      <div className="flex-1 h-1.5 bg-border/40 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${color}`}
          style={{ width: `${Math.max(2, value)}%` }}
        />
      </div>
      <span className="text-xs text-muted-foreground w-8 text-right">{value}%</span>
    </div>
  );
}

function SectionHeader({ icon, title }: { icon: React.ReactNode; title: string }) {
  return (
    <div className="flex items-center gap-2 mb-2">
      <span className="text-muted-foreground">{icon}</span>
      <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{title}</span>
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────────────────────

export default function AiStatus({ data }: Props) {
  // No data state
  if (!data || !data.available) {
    return (
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold uppercase tracking-wider flex items-center gap-2">
            <Brain className="h-4 w-4 text-muted-foreground" />
            AI ENGINE LOCAL
            <Badge variant="outline" className="text-xs ml-auto text-muted-foreground border-border/50">
              OFFLINE
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-xs text-muted-foreground">
            Sin datos — el bot generará el estado IA en el próximo ciclo.
          </p>
        </CardContent>
      </Card>
    );
  }

  const { market, trade_filter, anomaly, optimization, cycle_count, _stale } = data;
  const classKey  = market.classification ?? "ranging";
  const classConf = CLASS_CONFIG[classKey] ?? CLASS_CONFIG["ranging"];
  const sevConf   = SEVERITY_CONFIG[anomaly?.severity ?? "none"] ?? SEVERITY_CONFIG["none"];

  const scores = market.scores ?? {};
  const sortedScores = Object.entries(scores).sort(([, a], [, b]) => b - a);

  const tradeRec  = trade_filter.recommendation ?? "no_signal";
  const recConf   = REC_CONFIG[tradeRec] ?? { label: tradeRec.toUpperCase(), color: "text-muted-foreground" };
  const tradeRecTrade = market.trade_recommendation ?? "normal";
  const mktRec    = REC_CONFIG[tradeRecTrade] ?? { label: tradeRecTrade.toUpperCase(), color: "text-muted-foreground" };

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-semibold uppercase tracking-wider flex items-center gap-2 flex-wrap">
          <Brain className="h-4 w-4 text-violet-400" />
          AI ENGINE LOCAL
          <Badge variant="outline" className={`text-xs ml-1 ${classConf.color} border-border/50`}>
            Ciclo #{cycle_count}
          </Badge>
          {/*
            Both badges always rendered — shown via className.
            Two adjacent {cond && <Badge>} siblings in a flex-wrap container
            cause insertBefore whenever _stale or anomaly.detected first becomes true.
          */}
          <Badge variant="outline"
            className={`text-xs text-muted-foreground border-border/40 ml-auto ${_stale ? "" : "hidden"}`}>
            <Clock className="h-3 w-3 mr-1" />DESACTUALIZADO
          </Badge>
          <Badge variant="outline"
            className={`text-xs ml-auto ${sevConf.color} ${sevConf.bg} border-current/30 ${anomaly.detected && anomaly.severity !== "none" ? "" : "hidden"}`}>
            <AlertTriangle className="h-3 w-3 mr-1" />
            ANOMALÍA {sevConf.label}
          </Badge>
        </CardTitle>
      </CardHeader>

      <CardContent className="space-y-5">
        {/*
          Anomaly banner — always rendered, shown via className.
          {cond && <div>} as first sibling before the 3-col grid caused
          insertBefore when anomaly first became detected on data load.
        */}
        <div className={anomaly.detected && anomaly.severity !== "none" && anomaly.severity !== "low"
          ? `rounded-lg border p-3 ${sevConf.bg} border-current/20`
          : "hidden"}>
          <div className={`flex items-start gap-2 ${sevConf.color}`}>
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
            <div>
              <p className="text-xs font-semibold">
                ANOMALÍA DETECTADA — {sevConf.label}
              </p>
              <p className="text-xs mt-0.5 opacity-80">
                {anomaly.description}
              </p>
              <p className="text-xs mt-1 opacity-60">
                Acción recomendada: {anomaly.recommended_action?.toUpperCase()}
              </p>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">

          {/* ── Col 1: Market Classification ──────────────────────────────── */}
          <div className="lg:col-span-1 space-y-3">
            <SectionHeader icon={<Activity className="h-3.5 w-3.5" />} title="Clasificación de Mercado" />

            {/* Classification badge */}
            <div className={`rounded-lg border p-3 ${classConf.bg} ${classConf.border}`}>
              <div className={`flex items-center gap-2 ${classConf.color} mb-1`}>
                {classConf.icon}
                <span className="text-sm font-bold">{classConf.label}</span>
              </div>
              <div className="flex items-center gap-2 mt-1">
                <span className="text-xs text-muted-foreground">Confianza</span>
                <div className="flex-1 h-1.5 bg-border/40 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${SCORE_COLORS[classKey] ?? "bg-blue-500"}`}
                    style={{ width: `${market.confidence ?? 0}%` }}
                  />
                </div>
                <span className={`text-xs font-bold ${classConf.color}`}>{market.confidence}%</span>
              </div>
            </div>

            {/* Bias & Risk */}
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-md bg-muted/30 p-2 border border-border/30">
                <p className="text-xs text-muted-foreground">Bias</p>
                <p className={`text-sm font-bold mt-0.5 ${
                  market.bias === "bullish" ? "text-emerald-400" :
                  market.bias === "bearish" ? "text-red-400" : "text-muted-foreground"
                }`}>
                  {market.bias === "bullish" ? "▲ ALCISTA" :
                   market.bias === "bearish" ? "▼ BAJISTA" : "— NEUTRAL"}
                </p>
              </div>
              <div className="rounded-md bg-muted/30 p-2 border border-border/30">
                <p className="text-xs text-muted-foreground">Riesgo</p>
                <p className={`text-sm font-bold mt-0.5 ${
                  market.risk_level === "low"    ? "text-emerald-400" :
                  market.risk_level === "medium" ? "text-amber-400" :
                  market.risk_level === "high"   ? "text-orange-400" : "text-red-400"
                }`}>
                  {(market.risk_level ?? "?").toUpperCase()}
                </p>
              </div>
            </div>

            {/* Category scores */}
            <div className="space-y-1.5">
              {sortedScores.map(([cat, score]) => (
                <ConfidenceBar
                  key={cat}
                  value={score}
                  color={SCORE_COLORS[cat] ?? "bg-slate-500"}
                  label={SCORE_LABELS[cat] ?? cat}
                />
              ))}
            </div>

            {/* Reasoning */}
            {market.reasoning && (
              <p className="text-xs text-muted-foreground leading-relaxed border-t border-border/30 pt-2">
                {market.reasoning}
              </p>
            )}
          </div>

          {/* ── Col 2: Trade Filter + Anomaly ─────────────────────────────── */}
          <div className="lg:col-span-1 space-y-3">
            <SectionHeader icon={<Target className="h-3.5 w-3.5" />} title="Filtro de Trade" />

            {trade_filter.probability_score !== null ? (
              <>
                {/* Probability gauge */}
                <div className="rounded-lg border border-border/30 bg-muted/20 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">Probabilidad IA</span>
                    <div className="flex items-center gap-1.5">
                      {trade_filter.confidence_enhancement !== null && trade_filter.confidence_enhancement !== 0 && (
                        <span className={`text-xs font-mono ${trade_filter.confidence_enhancement > 0 ? "text-emerald-400" : "text-red-400"}`}>
                          {trade_filter.confidence_enhancement > 0 ? "+" : ""}{trade_filter.confidence_enhancement}%
                        </span>
                      )}
                      <span className={`text-lg font-bold ${
                        (trade_filter.probability_score ?? 0) >= 60 ? "text-emerald-400" :
                        (trade_filter.probability_score ?? 0) >= 42 ? "text-amber-400" : "text-red-400"
                      }`}>
                        {trade_filter.probability_score}%
                      </span>
                    </div>
                  </div>
                  <div className="h-2 bg-border/40 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-700 ${
                        (trade_filter.probability_score ?? 0) >= 60 ? "bg-emerald-500" :
                        (trade_filter.probability_score ?? 0) >= 42 ? "bg-amber-500" : "bg-red-500"
                      }`}
                      style={{ width: `${trade_filter.probability_score ?? 0}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">
                      Señal: <span className={`font-medium ${
                        trade_filter.signal === "BUY" ? "text-emerald-400" :
                        trade_filter.signal === "SELL" ? "text-red-400" : "text-muted-foreground"
                      }`}>{trade_filter.signal}</span>
                    </span>
                    <span className={`text-xs font-bold ${recConf.color}`}>
                      {recConf.label}
                    </span>
                  </div>
                </div>

                {/*
                  All three sections always rendered — shown via className.
                  Three adjacent {cond && <div>} siblings inside the fragment
                  caused insertBefore when factors/rejections/warnings appeared.
                */}
                <div className={trade_filter.factors && Object.keys(trade_filter.factors).length > 0
                  ? "space-y-1" : "hidden"}>
                  <p className="text-xs text-muted-foreground font-medium">Factores</p>
                  {trade_filter.factors && Object.entries(trade_filter.factors).map(([k, v]) => {
                    const isGood = v >= 1.0 || (k === "base_score" && v >= 50);
                    return (
                      <div key={k} className="flex items-center justify-between text-xs">
                        <span className="text-muted-foreground capitalize">{k.replace("_", " ")}</span>
                        <span className={isGood ? "text-emerald-400" : "text-amber-400"}>
                          {k === "base_score" ? `${v}%` : `×${v.toFixed(2)}`}
                        </span>
                      </div>
                    );
                  })}
                </div>

                <div className={trade_filter.rejection_reasons.length > 0 ? "space-y-1" : "hidden"}>
                  {trade_filter.rejection_reasons.map((r, i) => (
                    <div key={i} className="flex items-center gap-1.5 text-xs text-red-400">
                      <AlertTriangle className="h-3 w-3 shrink-0" />
                      {r}
                    </div>
                  ))}
                </div>

                <div className={trade_filter.risk_warnings.length > 0 ? "space-y-1" : "hidden"}>
                  {trade_filter.risk_warnings.map((w, i) => (
                    <div key={i} className="flex items-center gap-1.5 text-xs text-amber-400">
                      <Zap className="h-3 w-3 shrink-0" />
                      {w}
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-xs text-muted-foreground">Sin señal activa</p>
            )}

            {/* Anomaly compact */}
            <div className="mt-2">
              <SectionHeader icon={<Activity className="h-3.5 w-3.5" />} title="Detección de Anomalías" />
              <div className={`rounded-lg border p-2.5 ${sevConf.bg} border-current/20`}>
                <div className={`flex items-center gap-2 ${sevConf.color}`}>
                  {anomaly.detected
                    ? <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                    : <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  }
                  <span className="text-xs font-semibold">
                    {anomaly.detected ? anomaly.description : "Sin anomalías detectadas"}
                  </span>
                </div>
                {(anomaly.spread_zscore !== null || anomaly.atr_zscore !== null) && (
                  <div className="flex gap-3 mt-1.5">
                    {anomaly.spread_zscore !== null && (
                      <span className="text-xs text-muted-foreground">
                        Spread Z=<span className={anomaly.spread_zscore > 2 ? "text-orange-400" : ""}>{anomaly.spread_zscore?.toFixed(1)}σ</span>
                      </span>
                    )}
                    {anomaly.atr_zscore !== null && (
                      <span className="text-xs text-muted-foreground">
                        ATR Z=<span className={anomaly.atr_zscore > 2 ? "text-orange-400" : ""}>{anomaly.atr_zscore?.toFixed(1)}σ</span>
                      </span>
                    )}
                    <span className="text-xs text-muted-foreground ml-auto">
                      Ventana: {anomaly.window_size} ciclos
                    </span>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* ── Col 3: Performance Optimizer ──────────────────────────────── */}
          <div className="lg:col-span-1 space-y-3">
            <SectionHeader icon={<BarChart3 className="h-3.5 w-3.5" />} title="Optimización Adaptativa" />

            {optimization.available ? (
              <>
                {/* Market recommendation */}
                <div className="rounded-lg border border-border/30 bg-muted/20 p-3">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs text-muted-foreground">Rec. mercado actual</span>
                    <span className={`text-xs font-bold ${mktRec.color}`}>{mktRec.label}</span>
                  </div>
                  {optimization.best_sessions.length > 0 && (
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-muted-foreground">Mejor sesión</span>
                      <span className="text-xs text-emerald-400 font-medium">
                        {optimization.best_sessions[0]}
                      </span>
                    </div>
                  )}
                  {optimization.avg_win_score !== null && optimization.avg_loss_score !== null && (
                    <div className="flex items-center justify-between mt-1">
                      <span className="text-xs text-muted-foreground">Score W/L avg</span>
                      <span className="text-xs font-mono">
                        <span className="text-emerald-400">{optimization.avg_win_score}</span>
                        <span className="text-muted-foreground"> / </span>
                        <span className="text-red-400">{optimization.avg_loss_score}</span>
                      </span>
                    </div>
                  )}
                  <div className="flex items-center justify-between mt-1">
                    <span className="text-xs text-muted-foreground">Trades analizados</span>
                    <span className="text-xs text-muted-foreground">{optimization.trades_analyzed}</span>
                  </div>
                </div>

                {/* Loss cluster warning */}
                {optimization.loss_cluster_detected && (
                  <div className="rounded-lg border border-orange-500/30 bg-orange-500/10 p-2.5">
                    <div className="flex items-center gap-2 text-orange-400">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                      <span className="text-xs font-semibold">Clúster de pérdidas detectado</span>
                    </div>
                  </div>
                )}

                {/* Best hours */}
                {optimization.best_hours.length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs text-muted-foreground font-medium">Mejores horas UTC</p>
                    <div className="flex flex-wrap gap-1">
                      {optimization.best_hours.map((h) => (
                        <span
                          key={h}
                          className="text-xs bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded px-1.5 py-0.5 font-mono"
                        >
                          {String(h).padStart(2, "0")}:00
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Strategy win rates */}
                {optimization.strategy_win_rates && Object.keys(optimization.strategy_win_rates).length > 0 && (
                  <div className="space-y-1">
                    <p className="text-xs text-muted-foreground font-medium">WR por estrategia</p>
                    {Object.entries(optimization.strategy_win_rates)
                      .sort(([, a], [, b]) => b - a)
                      .map(([strat, wr]) => (
                        <div key={strat} className="flex items-center gap-2 text-xs">
                          <span className="text-muted-foreground truncate flex-1">{strat}</span>
                          <span className={wr >= 55 ? "text-emerald-400" : wr >= 45 ? "text-amber-400" : "text-red-400"}>
                            {wr.toFixed(1)}%
                          </span>
                        </div>
                      ))}
                  </div>
                )}

                {/* Recommendations */}
                {optimization.recommendations.length > 0 && (
                  <div className="space-y-1.5 border-t border-border/30 pt-2">
                    <p className="text-xs text-muted-foreground font-medium">Recomendaciones</p>
                    {optimization.recommendations.map((rec, i) => (
                      <div key={i} className="flex items-start gap-1.5 text-xs text-muted-foreground">
                        <ChevronRight className="h-3 w-3 mt-0.5 shrink-0 text-violet-400" />
                        {rec}
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="rounded-lg border border-border/30 bg-muted/20 p-3 space-y-1">
                <p className="text-xs text-muted-foreground">{optimization.message ?? "Sin datos de optimización"}</p>
                <p className="text-xs text-muted-foreground">
                  Trades cerrados: <span className="text-foreground">{optimization.trades_analyzed}</span>
                </p>
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
