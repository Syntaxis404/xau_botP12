// ─────────────────────────────────────────────────────────────────────────────
// use-bot-data — thin compatibility shim.
//
// All state is now managed by the Zustand store in @/store/botStore.
// This module re-exports all types from @/types/bot (the new canonical source)
// and provides useBotData() as a convenience wrapper around useBotStore()
// so that existing code that imports from this module continues to work.
// ─────────────────────────────────────────────────────────────────────────────

export type {
  RuntimeData, TradesData, StrategyResponse, CooldownData, RiskData, RiskConfig,
  MarketData, ControlData, TelegramStatus, SetupStatus, SetupSavePayload,
  Mt5Status, EnvHealth, ActivityEvent, SignalQualityData, StabilityData,
  AnalyticsData, BacktestStatus, AdaptiveState, AiState, ForwardTestingData,
  CalibrationData, TradeQualityData, OvertradingData, AdaptiveOptimizationData,
  ExecutionAnalyticsData, ControlResult, HealthStatus, Direction,
  AnalyticsGroupRow, AnalyticsPeriodRow, EquityCurvePoint,
  AnalyticsRecentTrade, AnalyticsScoreStats,
  RegimeData, Trade, ClosedTrade, StrategyData, StrategyMap,
  ComponentStatus, HeartbeatData,
} from '@/types/bot';

export { useBotStore } from '@/store/botStore';
export type { BotState } from '@/store/botStore';

import { useBotStore } from '@/store/botStore';

/** Convenience hook — returns the entire store snapshot. */
export function useBotData() {
  return useBotStore();
}
