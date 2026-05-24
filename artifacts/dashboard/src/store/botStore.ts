// ─────────────────────────────────────────────────────────────────────────────
// Centralized Zustand store for all dashboard state.
//
// Architecture:
//  - Single store, selective subscriptions: components only re-render when
//    their specific slice changes, NOT on every poll cycle.
//  - BotDataProvider drives polling via useBotStore.setState() directly,
//    so the provider component itself never re-renders.
//  - API action functions live here so components call them without needing
//    any callbacks passed down from parents.
//  - disabledModules: safe-mode — ErrorBoundary writes here when a module
//    crashes; Dashboard reads it to gate lazy-loaded panels.
// ─────────────────────────────────────────────────────────────────────────────

import { create } from 'zustand';
import { devtools } from 'zustand/middleware';
import type {
  RuntimeData, TradesData, StrategyResponse, CooldownData, RiskData,
  RiskConfig, MarketData, ControlData, TelegramStatus, SetupStatus,
  SetupSavePayload, Mt5Status, EnvHealth, ActivityEvent, SignalQualityData,
  StabilityData, AnalyticsData, BacktestStatus, AdaptiveState, AiState,
  ForwardTestingData, CalibrationData, TradeQualityData, OvertradingData,
  AdaptiveOptimizationData, ExecutionAnalyticsData, ControlResult,
  CycleDecision,
} from '@/types/bot';

// ── State shape ───────────────────────────────────────────────────────────────

export interface BotState {
  // ── Bot data ──────────────────────────────────────────────────────────────
  runtime:       RuntimeData | null;
  trades:        TradesData | null;
  strategyResp:  StrategyResponse | null;
  cooldown:      CooldownData | null;
  risk:          RiskData | null;
  riskConfig:    RiskConfig | null;
  market:        MarketData | null;
  controlData:   ControlData | null;
  telegram:      TelegramStatus | null;
  setup:         SetupStatus | null;
  mt5Status:     Mt5Status | null;
  envHealth:     EnvHealth | null;
  activityLog:   ActivityEvent[] | null;
  signalQuality: SignalQualityData | null;
  stability:     StabilityData | null;
  analytics:     AnalyticsData | null;
  backtest:      BacktestStatus | null;
  adaptive:      AdaptiveState | null;
  aiState:       AiState | null;
  forwardTesting: ForwardTestingData | null;
  calibration:   CalibrationData | null;
  tradeQuality:  TradeQualityData | null;
  overtrading:   OvertradingData | null;
  optimization:  AdaptiveOptimizationData | null;
  execAnalytics:  ExecutionAnalyticsData | null;
  cycleDecision:  CycleDecision | null;

  // ── Meta ──────────────────────────────────────────────────────────────────
  isOffline:       boolean;
  lastRefreshed:   Date | null;

  // ── Safe-mode: modules disabled after crash ───────────────────────────────
  disabledModules: string[];

  // ── API Actions ───────────────────────────────────────────────────────────
  sendControl:        (cmd: "running" | "paused" | "stop" | "emergency_stop") => Promise<ControlResult>;
  startBot:           () => Promise<ControlResult>;
  testTelegram:       () => Promise<ControlResult>;
  saveSetup:          (payload: SetupSavePayload) => Promise<ControlResult>;
  validateSetup:      () => Promise<ControlResult & { telegram_ok?: boolean }>;
  checkMt5:           () => Promise<{ success: boolean; result?: Mt5Status; error?: string }>;
  updateRiskConfig:   (cfg: Partial<RiskConfig>) => Promise<{ success: boolean; error?: string }>;
  clearSafeMode:      () => Promise<{ success: boolean; error?: string }>;
  runBacktest:        (params: Record<string, unknown>) => Promise<void>;
  runCalibration:     () => Promise<void>;
  runOptimization:    () => Promise<void>;
  refreshForwardTesting: () => Promise<void>;

  // ── Internal helpers ──────────────────────────────────────────────────────
  _disableModule: (name: string) => void;
  _enableModule:  (name: string) => void;
}

// ── Store ─────────────────────────────────────────────────────────────────────

export const useBotStore = create<BotState>()(
  devtools(
    (set, get) => ({
      // Initial state — all null until polling resolves
      runtime: null, trades: null, strategyResp: null, cooldown: null,
      risk: null, riskConfig: null, market: null, controlData: null,
      telegram: null, setup: null, mt5Status: null, envHealth: null,
      activityLog: null, signalQuality: null, stability: null,
      analytics: null, backtest: null, adaptive: null, aiState: null,
      forwardTesting: null, calibration: null, tradeQuality: null,
      overtrading: null, optimization: null, execAnalytics: null,
      cycleDecision: null,
      isOffline: false, lastRefreshed: null, disabledModules: [],

      // ── Safe-mode ─────────────────────────────────────────────────────────
      _disableModule: (name) => set(s => ({
        disabledModules: s.disabledModules.includes(name) ? s.disabledModules : [...s.disabledModules, name],
      })),
      _enableModule: (name) => set(s => ({
        disabledModules: s.disabledModules.filter(m => m !== name),
      })),

      // ── Bot control ───────────────────────────────────────────────────────
      sendControl: async (command) => {
        try {
          const res = await fetch('/api/bot/control', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ command }),
          });
          const data = await res.json() as ControlResult;
          // Refresh runtime + control immediately
          void _fetch('bot/control', d => set({ controlData: d as ControlData }));
          void _fetch('runtime',    d => set({ runtime: d as RuntimeData }));
          setTimeout(() => void _fetch('activity', d => set({ activityLog: (d as { events: ActivityEvent[] }).events })), 400);
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      startBot: async () => {
        try {
          const res  = await fetch('/api/bot/start', { method: 'POST' });
          const data = await res.json() as ControlResult;
          setTimeout(() => {
            void _fetch('runtime',    d => set({ runtime: d as RuntimeData }));
            void _fetch('bot/control', d => set({ controlData: d as ControlData }));
            void _fetch('activity',    d => set({ activityLog: (d as { events: ActivityEvent[] }).events }));
          }, 2000);
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      testTelegram: async () => {
        try {
          const res  = await fetch('/api/telegram/test', { method: 'POST' });
          const data = await res.json() as ControlResult;
          setTimeout(() => {
            void _fetch('telegram/status', d => set({ telegram: d as TelegramStatus }));
            void _fetch('activity',        d => set({ activityLog: (d as { events: ActivityEvent[] }).events }));
          }, 1500);
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      saveSetup: async (payload) => {
        try {
          const res = await fetch('/api/setup/save', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          const data = await res.json() as ControlResult;
          setTimeout(() => {
            void _fetch('setup/status', d => set({ setup: d as SetupStatus }));
            void _fetch('activity',     d => set({ activityLog: (d as { events: ActivityEvent[] }).events }));
          }, 500);
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      validateSetup: async () => {
        try {
          const res  = await fetch('/api/setup/validate', { method: 'POST' });
          const data = await res.json() as ControlResult & { telegram_ok?: boolean };
          setTimeout(() => {
            void _fetch('setup/status',    d => set({ setup: d as SetupStatus }));
            void _fetch('telegram/status', d => set({ telegram: d as TelegramStatus }));
          }, 1000);
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      checkMt5: async () => {
        try {
          const res  = await fetch('/api/mt5/check', { method: 'POST' });
          const data = await res.json() as { success: boolean; result?: Mt5Status; error?: string };
          if (data.result) set({ mt5Status: data.result });
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      updateRiskConfig: async (cfg) => {
        try {
          const res  = await fetch('/api/risk/config', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(cfg),
          });
          const data = await res.json() as { success: boolean; config?: RiskConfig; error?: string };
          if (data.success && data.config) set({ riskConfig: data.config });
          return { success: data.success, error: data.error };
        } catch (err) { return { success: false, error: String(err) }; }
      },

      clearSafeMode: async () => {
        try {
          const res  = await fetch('/api/stability/safe-mode/clear', { method: 'POST' });
          const data = await res.json() as { success: boolean; error?: string };
          if (data.success) void _fetch('stability', d => set({ stability: d as StabilityData }));
          return data;
        } catch (err) { return { success: false, error: String(err) }; }
      },

      runBacktest: async (params) => {
        // Optimistic: mark running with minimal state (avoid spreading partial result)
        set({ backtest: { status: 'running', params } });
        try {
          await fetch('/api/analytics/backtest', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(params),
          });
          // Poll at increasing intervals
          setTimeout(() => void _fetch('analytics/backtest', d => set({ backtest: d as BacktestStatus })), 5000);
          setTimeout(() => void _fetch('analytics/backtest', d => set({ backtest: d as BacktestStatus })), 15000);
          setTimeout(() => void _fetch('analytics/backtest', d => set({ backtest: d as BacktestStatus })), 30000);
          setTimeout(() => void _fetch('analytics/backtest', d => set({ backtest: d as BacktestStatus })), 60000);
          setTimeout(() => void _fetch('analytics/backtest', d => set({ backtest: d as BacktestStatus })), 90000);
        } catch (err) {
          set({ backtest: { status: 'error', error: String(err) } });
        }
      },

      runCalibration: async () => {
        try {
          await fetch('/api/calibration/run', { method: 'POST' });
          setTimeout(() => void _fetch('calibration', d => set({ calibration: d as CalibrationData })), 5000);
          setTimeout(() => void _fetch('calibration', d => set({ calibration: d as CalibrationData })), 15000);
        } catch { /* non-fatal */ }
      },

      runOptimization: async () => {
        try {
          await fetch('/api/optimization/run', { method: 'POST' });
          setTimeout(() => void _fetch('optimization', d => set({ optimization: d as AdaptiveOptimizationData })), 5000);
          setTimeout(() => void _fetch('optimization', d => set({ optimization: d as AdaptiveOptimizationData })), 15000);
        } catch { /* non-fatal */ }
      },

      refreshForwardTesting: async () => {
        try {
          const res  = await fetch('/api/forward-testing/refresh', { method: 'POST' });
          const data = await res.json() as { success: boolean; data?: ForwardTestingData };
          if (data.success && data.data) set({ forwardTesting: data.data });
        } catch { /* non-fatal */ }
      },
    }),
    { name: 'BotStore' }
  )
);

// ── Private fetch helper (module-level, no React lifecycle) ───────────────────
// Used by both BotDataProvider (polling) and action handlers (one-off re-fetches).
// Safe to call from anywhere — Zustand's set() is always valid (store is singleton).

async function _fetch(endpoint: string, setter: (data: unknown) => void): Promise<void> {
  try {
    const res = await fetch(`/api/${endpoint}`);
    if (!res.ok) {
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        useBotStore.setState({ isOffline: true });
      }
      return;
    }
    const data = await res.json();
    setter(data);
    useBotStore.setState({ isOffline: false });
  } catch {
    // Network error — don't spam console
  }
}

// ── Export fetch helper for use in BotDataProvider ────────────────────────────
export { _fetch as botFetch };
