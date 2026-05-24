// ─────────────────────────────────────────────────────────────────────────────
// BotDataProvider — sets up all API polling via useEffect.
//
// Critical design: this component NEVER calls useBotStore() hook.
// It uses useBotStore.getState() and useBotStore.setState() directly,
// which means it NEVER re-renders due to store state changes.
// It is purely a side-effect container.
//
// Polls run independently at different intervals to minimize load:
//   · 5s  — runtime, control
//   · 7s  — risk
//   · 10s — trades, signal quality, activity
//   · 30s — market, strategy, adaptive, aiState, stability, envHealth
//   · 45s — telegram, setup, mt5, forward testing
//   · 90s — analytics, calibration, trade quality, overtrading, optimization, exec analytics
//           backtest status (only if a run is in progress)
// ─────────────────────────────────────────────────────────────────────────────

import { useEffect, type ReactNode } from 'react';
import { botFetch, type BotState } from '@/store/botStore';
import type {
  RuntimeData, TradesData, StrategyResponse, CooldownData, RiskData,
  RiskConfig, MarketData, ControlData, TelegramStatus, SetupStatus,
  Mt5Status, EnvHealth, ActivityEvent, SignalQualityData,
  StabilityData, AnalyticsData, BacktestStatus, AdaptiveState, AiState,
  ForwardTestingData, CalibrationData, TradeQualityData, OvertradingData,
  AdaptiveOptimizationData, ExecutionAnalyticsData, CycleDecision,
} from '@/types/bot';
import { useBotStore } from '@/store/botStore';

export function BotDataProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    // We use a local flag so that if this component somehow unmounts,
    // the last in-flight fetch won't enqueue another setTimeout.
    // (In practice, BotDataProvider is at app root and never unmounts.)
    let alive = true;

    const S = () => useBotStore.getState();
    // Zustand setState accepts partial state at runtime but its TS types
    // require the full state. Cast to bypass — the merge is safe.
    const set = (p: Partial<BotState>) => {
      if (alive) (useBotStore.setState as (p: Partial<BotState>) => void)(p);
    };

    // ── Fetch helpers ──────────────────────────────────────────────────────

    const runtime    = () => botFetch('runtime',              d => set({ runtime: d as RuntimeData, lastRefreshed: new Date() }));
    const control    = () => botFetch('bot/control',          d => set({ controlData: d as ControlData }));
    const trades     = () => botFetch('trades',               d => set({ trades: d as TradesData }));
    const risk       = () => botFetch('risk/status',          d => set({ risk: d as RiskData }));
    const riskCfg    = () => botFetch('risk/config',          d => set({ riskConfig: d as RiskConfig }));
    const cooldown   = () => botFetch('risk/cooldown',        d => set({ cooldown: d as CooldownData }));
    const market     = () => botFetch('market',               d => set({ market: d as MarketData }));
    const strategy   = () => botFetch('strategy',             d => set({ strategyResp: d as StrategyResponse }));
    const signal     = () => botFetch('signal-quality',       d => set({ signalQuality: d as SignalQualityData }));
    const adaptive   = () => botFetch('adaptive',             d => set({ adaptive: d as AdaptiveState }));
    const ai         = () => botFetch('ai/status',            d => set({ aiState: d as AiState }));
    const stability  = () => botFetch('stability',            d => set({ stability: d as StabilityData }));
    const envHealth  = () => botFetch('env/health',           d => set({ envHealth: d as EnvHealth }));
    const telegram   = () => botFetch('telegram/status',      d => set({ telegram: d as TelegramStatus }));
    const setup      = () => botFetch('setup/status',         d => set({ setup: d as SetupStatus }));
    const mt5        = () => botFetch('mt5/status',           d => set({ mt5Status: d as Mt5Status }));
    const activity   = () => botFetch('activity',             d => set({ activityLog: (d as { events: ActivityEvent[] }).events }));
    const analytics  = () => botFetch('analytics',            d => set({ analytics: d as AnalyticsData }));
    const backtest   = () => botFetch('analytics/backtest',   d => set({ backtest: d as BacktestStatus }));
    const fwd        = () => botFetch('forward-testing',      d => set({ forwardTesting: d as ForwardTestingData }));
    const calib      = () => botFetch('calibration',          d => set({ calibration: d as CalibrationData }));
    const tquality   = () => botFetch('trade-quality',        d => set({ tradeQuality: d as TradeQualityData }));
    const overtrader = () => botFetch('overtrading',          d => set({ overtrading: d as OvertradingData }));
    const optim      = () => botFetch('optimization',         d => set({ optimization: d as AdaptiveOptimizationData }));
    const execA      = () => botFetch('execution-analytics',  d => set({ execAnalytics: d as ExecutionAnalyticsData }));
    const cycleDecision = () => botFetch('cycle-log/last-decision', d => set({ cycleDecision: d as CycleDecision }));

    // ── Initial load (stagger to not hammer the server at once) ──────────────
    void runtime(); void control(); void trades();
    void risk(); void riskCfg(); void cooldown();

    const T = (fn: () => void, ms: number) => { if (alive) setTimeout(fn, ms); };
    T(() => { void market(); void strategy(); void signal(); void cycleDecision(); }, 300);
    T(() => { void adaptive(); void ai(); void stability(); }, 600);
    T(() => { void telegram(); void setup(); void envHealth(); }, 900);
    T(() => { void mt5(); void activity(); }, 1200);
    T(() => { void analytics(); void fwd(); }, 2000);
    T(() => { void calib(); void tquality(); void overtrader(); void optim(); void execA(); }, 3000);

    // ── Intervals ─────────────────────────────────────────────────────────────
    const intervals: ReturnType<typeof setInterval>[] = [
      setInterval(() => { void runtime(); void control(); },               5_000),
      setInterval(() => { void risk(); void cooldown(); },                 7_000),
      setInterval(() => { void trades(); void signal(); void activity(); void cycleDecision(); }, 10_000),
      setInterval(() => { void market(); void strategy(); void adaptive(); void ai(); void stability(); void envHealth(); }, 30_000),
      setInterval(() => { void telegram(); void setup(); void mt5(); void fwd(); }, 45_000),
      setInterval(() => {
        void analytics(); void calib(); void tquality();
        void overtrader(); void optim(); void execA();
        // Only re-fetch backtest if a run is in-progress or recently completed
        const bt = S().backtest;
        if (bt && (bt.status === 'running' || bt.status === 'complete')) void backtest();
      }, 90_000),
    ];

    if (import.meta.env.DEV) {
      console.debug('[BotDataProvider] polling started');
    }

    return () => {
      alive = false;
      intervals.forEach(clearInterval);
      if (import.meta.env.DEV) {
        console.debug('[BotDataProvider] polling stopped');
      }
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // This component renders nothing itself.
  return <>{children}</>;
}
