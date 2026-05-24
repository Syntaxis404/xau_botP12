import { useState, useEffect, useRef } from "react";
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  BarChart, Bar, Cell, ReferenceLine,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  TrendingUp, TrendingDown, BarChart2, Target, Clock,
  Zap, Award, AlertTriangle, Play, RefreshCw,
} from "lucide-react";
import type { AnalyticsData, BacktestStatus } from "@/hooks/use-bot-data";

// ── Helpers ────────────────────────────────────────────────────────────────────

const usd = (v?: number | null) =>
  v == null ? "--" : new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: 2,
  }).format(v);

const pct = (v?: number | null) => v == null ? "--" : `${v.toFixed(1)}%`;

const green  = "text-emerald-400";
const red    = "text-red-400";
const muted  = "text-muted-foreground";
const pnlCls = (v?: number | null) =>
  v == null ? "" : v > 0 ? green : v < 0 ? red : "";

function MetricBox({
  label, value, sub, icon: Icon, highlight,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  icon?: React.FC<{ className?: string }>;
  highlight?: "green" | "red" | "amber" | "blue";
}) {
  const colors: Record<string, string> = {
    green: "border-emerald-500/20 bg-emerald-500/5",
    red:   "border-red-500/20 bg-red-500/5",
    amber: "border-amber-500/20 bg-amber-500/5",
    blue:  "border-blue-500/20 bg-blue-500/5",
  };
  return (
    <div className={`border rounded-md p-3 ${highlight ? colors[highlight] : "border-border/40 bg-background/40"}`}>
      <div className={`text-[10px] uppercase tracking-widest mb-1 flex items-center gap-1 ${muted}`}>
        {Icon && <Icon className="w-3 h-3" />}
        {label}
      </div>
      <div className="text-sm font-bold font-mono leading-tight">{value}</div>
      {sub && <div className={`text-[10px] mt-0.5 ${muted}`}>{sub}</div>}
    </div>
  );
}

// ── Equity Curve ──────────────────────────────────────────────────────────────

function EquityCurve({ data }: { data: AnalyticsData["equity_curve"] }) {
  if (!data || data.length === 0) {
    return (
      <div className="flex items-center justify-center h-40 text-xs text-muted-foreground border border-dashed border-border/40 rounded">
        No closed trades yet — equity curve will appear here
      </div>
    );
  }

  const minEq  = Math.min(...data.map(d => d.equity));
  const maxEq  = Math.max(...data.map(d => d.equity));
  const isUp   = data[data.length - 1].equity >= 0;

  const chartData = data.map((d, i) => ({
    index:  i + 1,
    equity: d.equity,
    label:  d.time ? d.time.slice(0, 10) : `T${i + 1}`,
    result: d.result,
  }));

  return (
    <ResponsiveContainer width="100%" height={180}>
      <LineChart data={chartData} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" />
        <XAxis
          dataKey="index"
          tick={{ fontSize: 9, fill: "#666" }}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          domain={[Math.min(minEq, 0) * 1.1, Math.max(maxEq, 0) * 1.1]}
          tick={{ fontSize: 9, fill: "#666" }}
          tickLine={false}
          axisLine={false}
          tickFormatter={v => `$${v}`}
          width={48}
        />
        <Tooltip
          contentStyle={{
            background: "#0f1117", border: "1px solid rgba(255,255,255,0.1)",
            borderRadius: 6, fontSize: 11,
          }}
          formatter={(v: number) => [usd(v), "Equity"]}
          labelFormatter={(_: unknown, payload?: { payload?: { label?: string } }[]) =>
            payload?.[0]?.payload?.label ?? ""
          }
        />
        <ReferenceLine y={0} stroke="rgba(255,255,255,0.15)" strokeDasharray="4 2" />
        <Line
          type="monotone"
          dataKey="equity"
          stroke={isUp ? "#10b981" : "#ef4444"}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, fill: isUp ? "#10b981" : "#ef4444" }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ── Session Bar Chart ─────────────────────────────────────────────────────────

const SESSION_COLORS: Record<string, string> = {
  "London":            "#3b82f6",
  "New York":          "#8b5cf6",
  "London + New York": "#06b6d4",
  "Asia":              "#f59e0b",
  "Inactive":          "#6b7280",
};

function SessionBars({ data }: { data: AnalyticsData["by_session"] }) {
  if (!data || data.length === 0) {
    return <div className={`text-xs py-4 text-center ${muted}`}>No session data yet</div>;
  }
  const chartData = data.map(s => ({
    name:  s.key,
    pnl:   s.net_pnl,
    wr:    s.win_rate,
    total: s.trades,
  }));
  return (
    <ResponsiveContainer width="100%" height={140}>
      <BarChart data={chartData} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" vertical={false} />
        <XAxis
          dataKey="name"
          tick={{ fontSize: 9, fill: "#666" }}
          tickLine={false}
          axisLine={false}
          tickFormatter={v => v.replace(" + ", "+")}
        />
        <YAxis
          tick={{ fontSize: 9, fill: "#666" }}
          tickLine={false}
          axisLine={false}
          tickFormatter={v => `$${v}`}
          width={44}
        />
        <Tooltip
          contentStyle={{
            background: "#0f1117", border: "1px solid rgba(255,255,255,0.1)",
            borderRadius: 6, fontSize: 11,
          }}
          formatter={(v: number, name: string) => [
            name === "pnl" ? usd(v) : `${v}%`,
            name === "pnl" ? "Net P&L" : "Win Rate",
          ]}
        />
        <ReferenceLine y={0} stroke="rgba(255,255,255,0.15)" />
        <Bar dataKey="pnl" radius={[3, 3, 0, 0]}>
          {chartData.map((entry, idx) => (
            <Cell key={idx} fill={SESSION_COLORS[entry.name] ?? "#6b7280"} opacity={entry.pnl >= 0 ? 1 : 0.6} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// ── Monthly Bar Chart ─────────────────────────────────────────────────────────

function MonthlyBars({ data }: { data: AnalyticsData["by_month"] }) {
  if (!data || data.length === 0) {
    return <div className={`text-xs py-4 text-center ${muted}`}>No monthly data yet</div>;
  }
  return (
    <ResponsiveContainer width="100%" height={120}>
      <BarChart data={data.map(d => ({ ...d, month: d.key.slice(5) }))} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.04)" vertical={false} />
        <XAxis dataKey="month" tick={{ fontSize: 9, fill: "#666" }} tickLine={false} axisLine={false} />
        <YAxis tick={{ fontSize: 9, fill: "#666" }} tickLine={false} axisLine={false} tickFormatter={v => `$${v}`} width={44} />
        <Tooltip
          contentStyle={{
            background: "#0f1117", border: "1px solid rgba(255,255,255,0.1)",
            borderRadius: 6, fontSize: 11,
          }}
          formatter={(v: number) => [usd(v), "Net P&L"]}
        />
        <ReferenceLine y={0} stroke="rgba(255,255,255,0.15)" />
        <Bar dataKey="net_pnl" radius={[3, 3, 0, 0]}>
          {data.map((entry, idx) => (
            <Cell key={idx} fill={entry.net_pnl >= 0 ? "#10b981" : "#ef4444"} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// ── Strategy Table ────────────────────────────────────────────────────────────

function StrategyTable({ data }: { data: AnalyticsData["by_strategy"] }) {
  if (!data || data.length === 0) {
    return <div className={`text-xs py-4 text-center ${muted}`}>No strategy data yet</div>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs font-mono">
        <thead>
          <tr className="text-[10px] text-muted-foreground uppercase">
            <th className="text-left py-1.5 pr-3">Strategy</th>
            <th className="text-right pr-3">Trades</th>
            <th className="text-right pr-3">Win%</th>
            <th className="text-right pr-3">W/L</th>
            <th className="text-right">Net P&L</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border/20">
          {data.map(row => (
            <tr key={row.key} className="hover:bg-white/[0.02] transition-colors">
              <td className="py-1.5 pr-3 text-gray-300 truncate max-w-[140px]">{row.key}</td>
              <td className="text-right pr-3 text-gray-400">{row.trades}</td>
              <td className={`text-right pr-3 ${row.win_rate >= 50 ? green : red}`}>
                {row.win_rate.toFixed(0)}%
              </td>
              <td className="text-right pr-3">
                <span className={green}>{row.wins}</span>
                <span className="text-gray-600">/</span>
                <span className={red}>{row.losses}</span>
              </td>
              <td className={`text-right font-bold ${pnlCls(row.net_pnl)}`}>
                {row.net_pnl >= 0 ? "+" : ""}{usd(row.net_pnl)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Recent Trades Table ───────────────────────────────────────────────────────

function RecentTrades({ data }: { data: AnalyticsData["recent_trades"] }) {
  if (!data || data.length === 0) {
    return <div className={`text-xs py-4 text-center ${muted}`}>No closed trades yet</div>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs font-mono">
        <thead>
          <tr className="text-[10px] text-muted-foreground uppercase">
            <th className="text-left py-1.5 pr-2">#</th>
            <th className="text-left pr-2">Dir</th>
            <th className="text-right pr-2">Entry</th>
            <th className="text-right pr-2">Close</th>
            <th className="text-right pr-2">RR</th>
            <th className="text-right pr-2">Hold</th>
            <th className="text-right pr-2">Score</th>
            <th className="text-right">P&L</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border/20">
          {data.map((t, i) => (
            <tr key={i} className="hover:bg-white/[0.02] transition-colors">
              <td className="py-1.5 pr-2 text-gray-500">{t.id}</td>
              <td className="pr-2">
                <span className={`px-1 rounded text-[10px] ${t.signal === "BUY" ? "bg-emerald-500/20 text-emerald-400" : "bg-red-500/20 text-red-400"}`}>
                  {t.signal}
                </span>
              </td>
              <td className="text-right pr-2 text-gray-400">{t.entry_price?.toFixed(2)}</td>
              <td className="text-right pr-2 text-gray-400">{t.close_price?.toFixed(2)}</td>
              <td className="text-right pr-2 text-gray-500">{t.computed_rr?.toFixed(2) ?? "--"}</td>
              <td className="text-right pr-2 text-gray-500">
                {t.holding_minutes ? `${Math.round(t.holding_minutes)}m` : "--"}
              </td>
              <td className="text-right pr-2 text-gray-400">{t.score ?? "--"}</td>
              <td className={`text-right font-bold ${t.result === "WIN" ? green : red}`}>
                {t.pnl_usd >= 0 ? "+" : ""}{usd(t.pnl_usd)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Backtest Panel ────────────────────────────────────────────────────────────

const DEFAULT_PARAMS = {
  interval:      "1h",
  period:        "6mo",
  rsi_oversold:  30,
  rsi_overbought: 70,
  sl_mult:       1.5,
  tp_mult:       2.0,
  ema_fast:      50,
  ema_slow:      200,
};

function BacktestPanel({
  status,
  onRun,
}: {
  status: BacktestStatus | null;
  onRun: (params: typeof DEFAULT_PARAMS) => Promise<void>;
}) {
  const [params, setParams] = useState(DEFAULT_PARAMS);
  const [localRunning, setLocalRunning] = useState(false);

  // localRunningTimerRef: tracked so the timeout can be cancelled on unmount,
  // preventing a setState call on a dead component (root cause of insertBefore).
  const localRunningTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isMountedRef         = useRef(true);

  useEffect(() => {
    return () => {
      isMountedRef.current = false;
      if (localRunningTimerRef.current !== null) clearTimeout(localRunningTimerRef.current);
    };
  }, []);

  const handleRun = async () => {
    if (localRunning) return;
    setLocalRunning(true);
    try {
      await onRun(params);
    } finally {
      // Keep spinner until external status confirms running or completes
      if (localRunningTimerRef.current !== null) clearTimeout(localRunningTimerRef.current);
      localRunningTimerRef.current = setTimeout(() => {
        if (isMountedRef.current) setLocalRunning(false);
      }, 3000);
    }
  };

  const field = (
    key: keyof typeof DEFAULT_PARAMS,
    label: string,
    step = 0.1,
    type: "text" | "number" = "number"
  ) => (
    <div className="flex flex-col gap-0.5">
      <label className="text-[10px] text-muted-foreground uppercase">{label}</label>
      <input
        type={type}
        step={step}
        value={params[key]}
        onChange={e => setParams(p => ({
          ...p,
          [key]: type === "number" ? parseFloat(e.target.value) : e.target.value,
        }))}
        className="bg-background border border-border/50 rounded px-2 py-1 text-xs font-mono w-full focus:outline-none focus:border-primary/50"
      />
    </div>
  );

  // Compute a single deterministic status string — avoids adjacent conditional siblings
  const isRunning = status?.status === "running" || localRunning;
  const hasResult = status?.status === "complete";
  const hasError  = status?.status === "error";
  const result    = hasResult ? status : null;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {field("period",         "Period",   1, "text")}
        {field("interval",       "Interval", 1, "text")}
        {field("ema_fast",       "EMA Fast", 1)}
        {field("ema_slow",       "EMA Slow", 1)}
        {field("rsi_oversold",   "RSI OS",   1)}
        {field("rsi_overbought", "RSI OB",   1)}
        {field("sl_mult",        "SL × ATR", 0.1)}
        {field("tp_mult",        "TP × ATR", 0.1)}
      </div>

      {/*
        Run button — stable structure: two icon children always in DOM,
        visibility toggled via className to prevent React element type swaps.
      */}
      <button
        onClick={handleRun}
        disabled={isRunning}
        className="flex items-center gap-2 px-4 py-2 rounded bg-primary/10 border border-primary/30 text-primary text-xs hover:bg-primary/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${isRunning ? "animate-spin" : "hidden"}`} />
        <Play       className={`w-3.5 h-3.5 ${isRunning ? "hidden" : ""}`} />
        {isRunning ? "Running backtest…" : "Run Backtest"}
      </button>

      {/*
        Status slots — ALL always rendered, shown/hidden via className.
        Three adjacent {cond && <X>} siblings would cause insertBefore errors
        when status transitions between "error" → "running" → "complete".
      */}
      <div className={hasError
        ? "p-3 rounded border border-red-500/20 bg-red-500/5 text-xs text-red-400"
        : "hidden"}>
        Backtest error: {status?.error}
      </div>

      <div className={isRunning && !hasError
        ? "p-3 rounded border border-amber-500/20 bg-amber-500/5 text-xs text-amber-400 flex items-center gap-2"
        : "hidden"}>
        <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0" />
        Downloading data and running simulation — this may take up to 60s…
      </div>

      <div className={hasResult ? "space-y-3" : "hidden"}>
        <div className="text-[10px] text-muted-foreground uppercase tracking-widest flex items-center gap-2">
          <Award className="w-3 h-3" />
          Backtest Results
          <span className="ml-auto">
            {String(result?.params?.period ?? "")} · {String(result?.params?.interval ?? "")}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <MetricBox label="Trades"        value={result?.total_trades ?? "--"} />
          <MetricBox label="Win Rate"      value={pct(result?.win_rate)} highlight={(result?.win_rate ?? 0) >= 50 ? "green" : "red"} />
          <MetricBox label="Net P&L"       value={usd(result?.net_pnl)}  highlight={(result?.net_pnl ?? 0) >= 0 ? "green" : "red"} />
          <MetricBox label="Profit Factor" value={result?.profit_factor?.toFixed(2) ?? "--"} highlight={(result?.profit_factor ?? 0) >= 1.5 ? "green" : "amber"} />
          <MetricBox label="Expectancy"    value={usd(result?.expectancy)} />
          <MetricBox label="Sharpe"        value={result?.sharpe_ratio?.toFixed(2) ?? "--"} />
          <MetricBox label="Max Drawdown"  value={usd(result?.max_drawdown_usd)} sub={pct(result?.max_drawdown_pct)} highlight={(result?.max_drawdown_pct ?? 0) > 20 ? "red" : undefined} />
          <MetricBox label="W / L"         value={<><span className={green}>{result?.wins ?? 0}</span> / <span className={red}>{result?.losses ?? 0}</span></>} />
        </div>
        {/*
          Equity curve — stable slot: always two children inside (label + chart).
          Using EquityCurve's own empty-state guard instead of a conditional render
          prevents React from changing child count, which caused insertBefore errors.
        */}
        <div className={result?.equity_curve && result.equity_curve.length > 0 ? "block" : "hidden"}>
          <div className="text-[10px] text-muted-foreground uppercase tracking-widest mb-2">Backtest Equity Curve</div>
          <EquityCurve data={result?.equity_curve ?? []} />
        </div>
      </div>
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────────────────────

interface Props {
  analytics:  AnalyticsData | null;
  backtest:   BacktestStatus | null;
  onRunBacktest: (params: Record<string, unknown>) => Promise<void>;
}

export default function AnalyticsDashboard({ analytics, backtest, onRunBacktest }: Props) {
  const a = analytics;

  return (
    <div className="space-y-4">

      {/* ── Header ── */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <BarChart2 className="w-4 h-4 text-primary" />
          <span className="text-xs uppercase tracking-widest text-muted-foreground font-mono">Analytics</span>
        </div>
        {/*
          Always rendered — shown via className.
          Conditional badge as second sibling in header flex caused insertBefore
          when analytics first loaded.
        */}
        <Badge variant="outline" className={`text-[10px] border-border/50 text-muted-foreground ${a && a.total_trades > 0 ? "" : "hidden"}`}>
          {a?.total_trades} closed trade{a?.total_trades !== 1 ? "s" : ""}
        </Badge>
      </div>

      {/* ── Equity Curve ── */}
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
            <TrendingUp className="w-3.5 h-3.5" /> Equity Curve
          </CardTitle>
          {/*
            Always rendered — shown via className.
            Conditional span as second sibling in CardHeader flex caused insertBefore.
          */}
          <span className={`text-xs font-bold font-mono ${a ? pnlCls(a.net_pnl) : "hidden"}`}>
            {a ? `${a.net_pnl >= 0 ? "+" : ""}${usd(a.net_pnl)}` : ""}
          </span>
        </CardHeader>
        <CardContent>
          {a ? <EquityCurve data={a.equity_curve} /> : <Skeleton className="h-44 w-full" />}
        </CardContent>
      </Card>

      {/* ── Performance Metrics Grid ── */}
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
            <Target className="w-3.5 h-3.5" /> Performance Metrics
          </CardTitle>
        </CardHeader>
        <CardContent>
          {a ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <MetricBox
                label="Win Rate"
                value={pct(a.win_rate)}
                sub={`${a.wins}W / ${a.losses}L`}
                icon={TrendingUp}
                highlight={a.win_rate >= 50 ? "green" : a.win_rate > 0 ? "amber" : undefined}
              />
              <MetricBox
                label="Profit Factor"
                value={a.profit_factor?.toFixed(2) ?? "--"}
                sub="gross profit ÷ gross loss"
                highlight={a.profit_factor >= 1.5 ? "green" : a.profit_factor >= 1 ? "amber" : a.profit_factor > 0 ? "red" : undefined}
              />
              <MetricBox
                label="Expectancy"
                value={usd(a.expectancy)}
                sub="expected $/trade"
                highlight={a.expectancy > 0 ? "green" : a.expectancy < 0 ? "red" : undefined}
              />
              <MetricBox
                label="Sharpe Ratio"
                value={a.sharpe_ratio != null ? a.sharpe_ratio.toFixed(2) : "--"}
                sub="annualised"
                highlight={a.sharpe_ratio != null && a.sharpe_ratio >= 1 ? "green" : a.sharpe_ratio != null && a.sharpe_ratio < 0 ? "red" : undefined}
              />
              <MetricBox
                label="Max Drawdown"
                value={usd(a.max_drawdown_usd)}
                sub={pct(a.max_drawdown_pct)}
                icon={TrendingDown}
                highlight={a.max_drawdown_pct > 20 ? "red" : a.max_drawdown_pct > 10 ? "amber" : undefined}
              />
              <MetricBox
                label="Avg R:R"
                value={a.avg_rr?.toFixed(2) ?? "--"}
                sub="reward : risk ratio"
                highlight={a.avg_rr != null && a.avg_rr >= 1.5 ? "green" : undefined}
              />
              <MetricBox
                label="Avg Hold Time"
                value={a.avg_holding_minutes != null ? `${Math.round(a.avg_holding_minutes)}m` : "--"}
                sub={a.min_holding_minutes != null ? `${Math.round(a.min_holding_minutes)}–${Math.round(a.max_holding_minutes ?? 0)}m range` : undefined}
                icon={Clock}
              />
              <MetricBox
                label="Avg Win / Loss"
                value={<><span className={green}>{usd(a.avg_profit)}</span> / <span className={red}>{usd(a.avg_loss)}</span></>}
                sub="gross avg per trade"
              />
              <MetricBox
                label="Net P&L"
                value={`${a.net_pnl >= 0 ? "+" : ""}${usd(a.net_pnl)}`}
                sub={`${usd(a.gross_profit)} profit / ${usd(a.gross_loss)} loss`}
                highlight={a.net_pnl > 0 ? "green" : a.net_pnl < 0 ? "red" : undefined}
              />
              <MetricBox
                label="Streak"
                value={
                  a.current_streak_type === "NONE"
                    ? "—"
                    : `${Math.abs(a.current_streak)} ${a.current_streak_type}`
                }
                sub={`Max ${a.max_consecutive_wins}W / ${a.max_consecutive_losses}L`}
                highlight={a.current_streak_type === "WIN" ? "green" : a.current_streak_type === "LOSS" ? "red" : undefined}
              />
              <MetricBox
                label="Best Session"
                value={a.best_session ?? "--"}
                sub="by net P&L"
              />
              <MetricBox
                label="Best Hour (UTC)"
                value={a.best_hour ?? "--"}
              />
            </div>
          ) : <Skeleton className="h-40 w-full" />}
        </CardContent>
      </Card>

      {/* ── Session & Monthly Charts ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card className="border-border/50 bg-card/50 shadow-none">
          <CardHeader className="pb-2">
            <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" /> Session Analytics
            </CardTitle>
          </CardHeader>
          <CardContent>
            {a ? (
              <>
                <SessionBars data={a.by_session} />
                {/*
                  Always rendered — shown via className.
                  Conditional div inside <> fragment caused insertBefore
                  when by_session first became non-empty.
                */}
                <div className={a.by_session && a.by_session.length > 0 ? "mt-3 grid grid-cols-2 gap-2" : "hidden"}>
                  {a.by_session?.map(s => (
                    <div key={s.key} className="flex justify-between text-xs border border-border/30 rounded px-2 py-1">
                      <span className="text-gray-400 truncate">{s.key}</span>
                      <span className={`font-mono font-bold ml-2 ${pnlCls(s.net_pnl)}`}>
                        {pct(s.win_rate)} WR
                      </span>
                    </div>
                  ))}
                </div>
              </>
            ) : <Skeleton className="h-40 w-full" />}
          </CardContent>
        </Card>

        <Card className="border-border/50 bg-card/50 shadow-none">
          <CardHeader className="pb-2">
            <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5" /> Monthly P&L
            </CardTitle>
          </CardHeader>
          <CardContent>
            {a ? (
              <>
                <MonthlyBars data={a.by_month} />
                {/*
                  Always rendered — shown via className.
                  Conditional div inside <> fragment caused insertBefore
                  when by_month first became non-empty.
                */}
                <div className={a.by_month && a.by_month.length > 0 ? "mt-3 grid grid-cols-3 gap-2" : "hidden"}>
                  {a.by_month?.slice(-6).map(m => (
                    <div key={m.key} className="flex flex-col text-xs border border-border/30 rounded px-2 py-1">
                      <span className="text-gray-500 text-[10px]">{m.key.slice(5)}</span>
                      <span className={`font-mono font-bold ${pnlCls(m.net_pnl)}`}>
                        {m.net_pnl >= 0 ? "+" : ""}{usd(m.net_pnl)}
                      </span>
                    </div>
                  ))}
                </div>
              </>
            ) : <Skeleton className="h-40 w-full" />}
          </CardContent>
        </Card>
      </div>

      {/* ── Strategy Comparison ── */}
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
            <Award className="w-3.5 h-3.5" /> Strategy Analytics
          </CardTitle>
        </CardHeader>
        <CardContent>
          {a ? <StrategyTable data={a.by_strategy} /> : <Skeleton className="h-20 w-full" />}
        </CardContent>
      </Card>

      {/* ── Recent Closed Trades ── */}
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5" /> Recent Trades (last 10)
          </CardTitle>
        </CardHeader>
        <CardContent>
          {a ? <RecentTrades data={a.recent_trades} /> : <Skeleton className="h-24 w-full" />}
        </CardContent>
      </Card>

      {/* ── Backtesting Panel ── */}
      <Card className="border-border/50 bg-card/50 shadow-none">
        <CardHeader className="pb-2">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-1.5">
            <Play className="w-3.5 h-3.5" /> Backtesting Mode
          </CardTitle>
        </CardHeader>
        <CardContent>
          <BacktestPanel
            status={backtest}
            onRun={params => onRunBacktest(params as Record<string, unknown>)}
          />
        </CardContent>
      </Card>

    </div>
  );
}
