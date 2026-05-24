// ─────────────────────────────────────────────────────────────────────────────
// Central type definitions for the XAUUSD dashboard.
// All bot-data types live here so the Zustand store, hooks, and components
// all import from a single source of truth with no circular dependencies.
// ─────────────────────────────────────────────────────────────────────────────

// ── Runtime & health ─────────────────────────────────────────────────────────

export type HealthStatus = "healthy" | "degraded" | "critical" | "recovering" | "stopped" | "paused" | "crashed" | "starting";
export type Direction    = "BUY" | "SELL";

export interface RuntimeData {
  health:              HealthStatus;
  status:              string;
  startup_phase:       string | null;
  startup_error:       string | null;
  startup_traceback:   string | null;
  startup_log:         { time: string; phase: string; detail: string }[];
  uptime:              string;
  uptime_seconds:      number;
  loop_alive:          boolean;
  restart_count:       number;
  total_crashes:       number;
  consecutive_failures: number;
  last_healthy_at:     string | null;
  last_crash_at:       string | null;
  last_crash_reason:   string | null;
  last_cycle_at:       string | null;
  paused_at:           string | null;
  recent_events:       { timestamp: string; type: string; message: string }[];
  recent_crashes:      { timestamp: string; reason: string }[];
}

export interface ControlData {
  command:      "running" | "paused" | "stop" | "emergency_stop";
  requested_at: string | null;
  source:       string;
}

export interface ControlResult {
  success:  boolean;
  message?: string;
  error?:   string;
}

// ── Trades ───────────────────────────────────────────────────────────────────

export interface Trade {
  id:            string;
  direction:     Direction;
  entry_price:   number;
  lot_size:      number;
  open_time:     string;
  strategy:      string;
  quality_score: number;
  stop_loss?:    number;
  take_profit?:  number;
  pnl_usd:       number;
}

export interface ClosedTrade {
  id:         string;
  direction:  Direction;
  entry_price: number;
  exit_price: number;
  pnl_usd:    number;
  outcome:    "win" | "loss";
  strategy:   string;
  close_time: string;
}

export interface TradesData {
  open_trades:   Trade[];
  closed_trades: ClosedTrade[];
  wins:          number;
  losses:        number;
  win_rate:      number;
  total_pnl:     number;
  total_pnl_usd: number;
}

// ── Strategy ─────────────────────────────────────────────────────────────────

export interface StrategyData {
  wins:                number;
  losses:              number;
  total_pnl_usd:       number;
  user_enabled:        boolean;
  effectively_enabled: boolean;
  display_name:        string;
  description:         string;
  win_rate:            number | null;
  total_trades:        number;
  last_traded_at:      string | null;
  auto_disabled:       boolean;
}

export type StrategyMap = Record<string, StrategyData>;

export interface StrategyResponse {
  strategies:            StrategyMap;
  active_strategy:       string | null;
  last_selection_reason: string | null;
  last_selected_at:      string | null;
  last_updated:          string | null;
  regime:                string | null;
  volatility:            string | null;
  regime_label:          string | null;
  global_trade_counter:  number;
}

// ── Risk ─────────────────────────────────────────────────────────────────────

export interface RiskData {
  date:                           string;
  starting_balance:               number;
  daily_pnl:                      number;
  trades_today:                   number;
  consecutive_losses:             number;
  blocked?:                       boolean;
  block_reason?:                  string | null;
  safe_mode?:                     boolean;
  safe_mode_reason?:              string | null;
  safe_mode_activated_at?:        string | null;
  daily_loss_usd?:                number | null;
  daily_loss_limit_usd?:          number;
  daily_loss_limit_pct?:          number;
  consecutive_loss_cooldown_until?: string | null;
  consecutive_loss_cooldown_active?: boolean;
  last_spread?:                   number | null;
  max_spread_points?:             number;
  spread_blocked?:                boolean;
  session_name?:                  string | null;
  session_blocked?:               boolean;
  session_block_reason?:          string | null;
  is_rollover?:                   boolean;
  max_consecutive_losses?:        number;
  adv_updated_at?:                string | null;
}

export interface RiskConfig {
  daily_loss_limit_usd:              number;
  consecutive_loss_cooldown_minutes: number;
  max_spread_points:                 number;
  session_protect_enable:            boolean;
  rollover_protect_enable:           boolean;
  rollover_hour_utc:                 number;
  rollover_window_minutes:           number;
  max_consecutive_losses:            number;
  max_daily_drawdown_pct:            number;
  max_trades_per_day:                number;
  risk_per_trade_pct:                number;
}

export interface CooldownData {
  active:     boolean;
  reason:     string | null;
  expires_at: string | null;
}

// ── Market ───────────────────────────────────────────────────────────────────

export interface RegimeData {
  regime:         string;
  volatility:     string;
  label:          string;
  trend_strength: number;
  consistency:    number;
  atr_pct:        number;
  atr_ratio:      number;
  available:      boolean;
}

export interface MarketData {
  price:       number;
  rsi_5m:      number;
  ema50_1h:    number;
  ema200_1h:   number;
  ema50_15m:   number;
  ema200_15m:  number;
  atr:         number;
  trend_1h:    string;
  trend_15m:   string;
  regime:      RegimeData;
  _stale?:     boolean;
}

// ── Signal quality ────────────────────────────────────────────────────────────

export interface FilterDetail {
  enabled: boolean;
  pass:    boolean;
  detail:  string;
  [key: string]: unknown;
}

export interface SessionFilterDetail {
  enabled:  boolean;
  priority: "peak" | "active" | "low" | "dead";
  score:    number;
  detail:   string;
}

export interface SignalQualityFilters {
  m1_confirmation?:  FilterDetail;
  trend_strength?:   FilterDetail;
  range_detection?:  FilterDetail;
  volatility?:       FilterDetail;
  session_priority?: SessionFilterDetail;
  fake_breakout?:    FilterDetail;
}

export interface SignalQualityData {
  signal:          string | null;
  allowed:         boolean | null;
  block_reasons:   string[];
  composite_score: number | null;
  strategy:        string | null;
  filters:         SignalQualityFilters;
  updated_at:      string | null;
}

// ── Setup / Config ────────────────────────────────────────────────────────────

export type ConfigSource = "env" | "saved" | "fallback" | "missing";

export interface KeyStatus { source: ConfigSource; masked: string | null; set: boolean; }

export interface SetupStatus {
  telegram: {
    token:           KeyStatus;
    chat_id:         KeyStatus;
    configured:      boolean;
    last_validated_at: string | null;
  };
  mt5: {
    login:      KeyStatus;
    password:   KeyStatus;
    server:     KeyStatus;
    configured: boolean;
  };
  missing_critical: string[];
  overall:          "complete" | "partial" | "empty";
}

export interface SetupSavePayload {
  telegram_token?: string;
  chat_id?:        string;
  mt5_login?:      string;
  mt5_password?:   string;
  mt5_server?:     string;
}

export interface TelegramStatus {
  connected:          boolean;
  token_configured:   boolean;
  chat_id_configured: boolean;
  last_alert_at:      string | null;
  last_alert_type:    string | null;
  error:              string | null;
  checked_at:         string | null;
}

// ── MT5 ──────────────────────────────────────────────────────────────────────

export interface Mt5DiagStep { name: string; ok: boolean; message: string; }

export interface Mt5Account {
  login:       number;
  name:        string;
  server:      string;
  currency:    string;
  balance:     number;
  equity:      number;
  margin:      number;
  free_margin: number;
  leverage:    number;
  trade_mode:  string;
  demo:        boolean;
}

export interface Mt5SymbolInfo {
  name:        string;
  description: string;
  bid:         number;
  ask:         number;
  spread:      number;
  digits:      number;
  trade_mode:  number;
  visible:     boolean;
  note?:       string;
}

export interface Mt5Status {
  available:        boolean;
  initialized:      boolean;
  connected:        boolean;
  account_detected: boolean;
  symbol_detected:  boolean;
  mode:             "demo_live" | "simulation" | "unavailable" | "unknown" | "connected_no_account" | "external_windows" | "hybrid";
  reason:           string;
  detail:           string;
  limitation:       string;
  account:          Mt5Account | null;
  symbol_info:      Mt5SymbolInfo | null;
  response_ms:      number | null;
  checked_at:       string | null;
  platform:         string | null;
  steps:            Mt5DiagStep[];
}

// ── Environment health ────────────────────────────────────────────────────────

export interface EnvPackage {
  name:                  string;
  pip_name:              string;
  import_name:           string;
  available:             boolean;
  version:               string | null;
  critical:              boolean;
  installed_this_session: boolean;
  description:           string;
}

export interface EnvHealth {
  status:         "healthy" | "repaired" | "checking" | "failed" | "unknown";
  checked_at:     string | null;
  python_version: string | null;
  packages:       EnvPackage[];
  repair_log:     string[];
  all_critical_ok: boolean;
}

// ── Activity ──────────────────────────────────────────────────────────────────

export interface ActivityEvent {
  id:       string;
  ts:       string;
  type:     string;
  label:    string;
  detail:   string;
  severity: "info" | "success" | "warning" | "error";
}

// ── Adaptive & AI ─────────────────────────────────────────────────────────────

export interface AdaptiveState {
  available:           boolean;
  risk_mode:           string;
  risk_mode_reason:    string;
  lot_multiplier:      number;
  sl_multiplier:       number;
  tp_multiplier:       number;
  sl_multiplier_base:  number;
  tp_multiplier_base:  number;
  dangerous:           boolean;
  danger_reason:       string | null;
  regime:              string | null;
  regime_enhanced:     string | null;
  volatility:          string | null;
  atr_ratio:           number | null;
  consistency:         number | null;
  min_score_required:  number;
  trade_score:         number | null;
  score_gate_passed:   boolean | null;
  consecutive_losses:  number | null;
  daily_loss_pct:      number | null;
  safe_mode:           boolean;
  updated_at:          string | null;
  _stale?:             boolean;
}

export interface AiMarket {
  classification:       string | null;
  confidence:           number | null;
  bias:                 string | null;
  risk_level:           string | null;
  reasoning:            string | null;
  trade_recommendation: string | null;
  scores:               Record<string, number> | null;
}

export interface AiTradeFilter {
  signal:               string | null;
  approved:             boolean | null;
  probability_score:    number | null;
  confidence_enhancement: number | null;
  rejection_reasons:    string[];
  risk_warnings:        string[];
  recommendation:       string | null;
  factors:              Record<string, number> | null;
}

export interface AiAnomaly {
  detected:            boolean;
  type:                string;
  severity:            string;
  description:         string | null;
  spread_zscore:       number | null;
  atr_zscore:          number | null;
  recommended_action:  string;
  window_size:         number;
}

export interface AiOptimization {
  available:                boolean;
  message:                  string | null;
  trades_analyzed:          number;
  best_hours:               number[];
  worst_hours:              number[];
  best_sessions:            string[];
  best_strategies:          string[];
  avg_win_score:            number | null;
  avg_loss_score:           number | null;
  loss_cluster_detected:    boolean;
  recommendations:          string[];
  session_win_rates:        Record<string, number>;
  strategy_win_rates:       Record<string, number>;
}

export interface AiState {
  available:    boolean;
  updated_at:   string | null;
  cycle_count:  number;
  price:        number | null;
  signal:       string | null;
  session:      string | null;
  market:       AiMarket;
  trade_filter: AiTradeFilter;
  anomaly:      AiAnomaly;
  optimization: AiOptimization;
  _stale?:      boolean;
}

// ── Analytics & Backtest ──────────────────────────────────────────────────────

export interface AnalyticsGroupRow {
  key:      string;
  trades:   number;
  wins:     number;
  losses:   number;
  win_rate: number;
  net_pnl:  number;
}

export interface AnalyticsPeriodRow {
  key:      string;
  net_pnl:  number;
  trades:   number;
  wins:     number;
  losses:   number;
  win_rate: number;
}

export interface EquityCurvePoint {
  time:     string;
  equity:   number;
  trade_id: number | null;
  result:   string | null;
  pnl:      number;
}

export interface AnalyticsRecentTrade {
  id:              number | null;
  signal:          string | null;
  result:          string | null;
  entry_price:     number | null;
  close_price:     number | null;
  pnl_usd:         number;
  session:         string | null;
  strategy:        string | null;
  regime:          string | null;
  score:           number | null;
  atr:             number | null;
  holding_minutes: number | null;
  computed_rr:     number | null;
  opened_at:       string | null;
  closed_at:       string | null;
}

export interface AnalyticsScoreStats {
  scored_trades:    number;
  avg_score:        number | null;
  avg_score_wins:   number | null;
  avg_score_losses: number | null;
  by_grade:         { grade: string; count: number }[];
}

export interface AnalyticsData {
  total_trades:           number;
  wins:                   number;
  losses:                 number;
  win_rate:               number;
  gross_profit:           number;
  gross_loss:             number;
  net_pnl:                number;
  avg_profit:             number;
  avg_loss:               number;
  profit_factor:          number;
  expectancy:             number;
  sharpe_ratio:           number | null;
  avg_rr:                 number | null;
  avg_holding_minutes:    number | null;
  min_holding_minutes:    number | null;
  max_holding_minutes:    number | null;
  max_drawdown_usd:       number;
  max_drawdown_pct:       number;
  peak_equity:            number;
  current_equity:         number;
  current_streak:         number;
  current_streak_type:    "WIN" | "LOSS" | "NONE";
  max_consecutive_wins:   number;
  max_consecutive_losses: number;
  best_session:           string | null;
  by_session:             AnalyticsGroupRow[];
  best_hour:              string | null;
  by_hour:                AnalyticsGroupRow[];
  by_signal:              AnalyticsGroupRow[];
  best_regime:            string | null;
  by_regime:              AnalyticsGroupRow[];
  by_strategy:            AnalyticsGroupRow[];
  by_week:                AnalyticsPeriodRow[];
  by_month:               AnalyticsPeriodRow[];
  equity_curve:           EquityCurvePoint[];
  recent_trades:          AnalyticsRecentTrade[];
  score_stats:            AnalyticsScoreStats;
  _stale?:                boolean;
}

export interface BacktestStatus {
  status:          "idle" | "running" | "complete" | "error";
  message?:        string;
  started_at?:     string;
  completed_at?:   string;
  error?:          string;
  params?:         Record<string, unknown>;
  total_trades?:   number;
  wins?:           number;
  losses?:         number;
  win_rate?:       number;
  net_pnl?:        number;
  profit_factor?:  number;
  expectancy?:     number;
  sharpe_ratio?:   number | null;
  max_drawdown_usd?: number;
  max_drawdown_pct?: number;
  by_session?:     AnalyticsGroupRow[];
  by_signal?:      AnalyticsGroupRow[];
  equity_curve?:   EquityCurvePoint[];
  by_month?:       AnalyticsPeriodRow[];
  result?:         AnalyticsData | null;
}

// ── Stability ─────────────────────────────────────────────────────────────────

export interface ComponentStatus {
  status:                "ok" | "degraded" | "critical" | "unknown";
  last_ok_at?:           string | null;
  failures?:             number;
  consecutive_failures?: number;
  reconnect_attempts?:   number;
  last_reconnect_at?:    string | null;
  last_reconnect_ok?:    boolean | null;
  last_sync_at?:         string | null;
  latency_ms?:           number | null;
  sync_age_ms?:          number | null;
  stale?:                boolean;
  detail?:               string;
}

export interface HeartbeatData {
  bot_alive:        boolean;
  watchdog_alive:   boolean;
  mt5_alive:        boolean;
  bridge_alive:     boolean;
  telegram_alive:   boolean;
  engine_alive:     boolean;
  last_heartbeat:   string | null;
  heartbeat_age_ms: number | null;
  heartbeat_stale:  boolean;
  cycle_count:      number;
  uptime_seconds:   number;
}

export interface StabilityData {
  safe_mode:               boolean;
  safe_mode_reason:        string | null;
  safe_mode_activated_at:  string | null;
  safe_mode_auto_clear_at: string | null;
  components: {
    watchdog:       ComponentStatus;
    mt5:            ComponentStatus;
    bridge:         ComponentStatus;
    telegram:       ComponentStatus;
    trading_engine: ComponentStatus;
  };
  heartbeat:                HeartbeatData;
  uptime_since:             string | null;
  total_reconnect_attempts: number;
  cycle_count:              number;
  last_updated:             string | null;
}

// ── Forward testing ───────────────────────────────────────────────────────────

export interface ForwardTestingData {
  mode:           string;
  phase:          string;
  status:         string;
  updated_at:     string | null;
  uptime_seconds: number;
  loop_alive:     boolean;
  stability: {
    score:               number | null;
    label:               string;
    restart_count:       number;
    crash_count:         number;
    consecutive_failures: number;
  };
  signals_7d: {
    total:    number;
    buy:      number;
    sell:     number;
    no_trade: number;
    per_day:  number;
    sessions: Record<string, number>;
  };
  execution_7d: {
    total_trades: number;
    wins:         number;
    losses:       number;
    win_rate:     number | null;
    pnl_usd:      number;
  };
  data_quality: number;
  totals?: {
    all_closed_trades: number;
    all_signals_7d:    number;
  };
  _stale?: boolean;
}

// ── AI Calibration ────────────────────────────────────────────────────────────

export interface CalibrationData {
  updated_at:             string | null;
  calibration_confidence: number;
  calibration_status:     string;
  data_points:            number;
  overall_accuracy:       number | null;
  score_thresholds: {
    current_high:      number;
    current_medium:    number;
    suggested_min:     number;
    avg_score_wins:    number | null;
    avg_score_losses:  number | null;
    score_separation:  number | null;
  };
  filter_precision: {
    bucket:   string;
    trades:   number;
    wins:     number;
    win_rate: number | null;
    precision: string;
  }[];
  strategy_effectiveness: {
    name:          string;
    display_name:  string;
    trades:        number;
    wins:          number;
    win_rate:      number | null;
    pnl_usd:       number;
    effectiveness: string;
    auto_disabled: boolean;
    recommendation: string;
  }[];
  execution_decisions: {
    total:      number;
    approved:   number;
    blocked:    number;
    block_rate: number | null;
  };
  recommendations: string[];
  _stale?:         boolean;
}

// ── Trade Quality ─────────────────────────────────────────────────────────────

export interface TradeQualityData {
  updated_at:   string | null;
  total_trades: number;
  quality_index: number | null;
  distribution:  Record<string, {
    count:    number;
    wins:     number;
    losses:   number;
    win_rate: number | null;
    pnl_usd:  number;
    avg_score: number | null;
  }>;
  by_strategy: Record<string, {
    trades:   number;
    high:     number;
    medium:   number;
    low:      number;
    avoidable: number;
  }>;
  avoidable_losses_detail: {
    date:     string;
    score:    number | null;
    pnl_usd:  number;
    strategy: string;
    signal:   string;
  }[];
  quality_trend: {
    date:     string;
    score:    number | null;
    category: string;
    is_win:   boolean;
    pnl_usd:  number;
    strategy: string;
  }[];
  _stale?: boolean;
}

// ── Overtrading ───────────────────────────────────────────────────────────────

export interface OvertradingData {
  updated_at:  string | null;
  risk_score:  number;
  risk_label:  string;
  excess_operations: {
    event_count:    number;
    events:         { window_start: string; trades_in_window: number; limit: number }[];
    window_minutes: number;
    max_per_window: number;
  };
  unnecessary_entries: {
    count:     number;
    threshold: number;
    recent:    { open_time: string; score: number; signal: string; strategy: string; outcome: string }[];
  };
  repetitive_signals: {
    count:  number;
    recent: { time: string; signal: string; gap_min: number; strategy1: string; strategy2: string }[];
  };
  bad_conditions: {
    count:  number;
    recent: { open_time: string; reasons: string[]; signal: string; outcome: string; pnl_usd: number }[];
  };
  frequency: {
    avg_daily_trades: number;
    max_daily_trades: number;
    overtraded_days:  number;
    total_days:       number;
  };
  cooldown_active: boolean;
  cooldown_reason: string | null;
  _stale?: boolean;
}

// ── Execution Analytics ───────────────────────────────────────────────────────

export interface ExecutionAnalyticsData {
  updated_at:    string | null;
  quality_score: number | null;
  quality_label: string;
  total_trades:  number;
  latency: {
    avg_holding_min: number | null;
    min_holding_min: number | null;
    max_holding_min: number | null;
    std_holding_min: number | null;
    note?:           string;
  };
  slippage: {
    avg_pct_of_atr: number | null;
    quality:        string;
    data_points:    number;
  };
  spread: {
    current_pts: number | null;
    avg_pts:     number | null;
    cost_pct:    number | null;
    quality:     string;
  };
  execution_decisions: {
    total:        number;
    approved:     number;
    blocked:      number;
    block_rate:   number | null;
    block_reasons: Record<string, number>;
  };
  holding_analysis: {
    bucket:   string;
    trades:   number;
    wins:     number;
    win_rate: number | null;
    pnl_usd:  number;
  }[];
  _stale?: boolean;
}

// ── Adaptive Optimization ─────────────────────────────────────────────────────

export interface AdaptiveOptimizationData {
  updated_at:          string | null;
  data_points:         number;
  optimization_score:  number;
  optimization_status: string;
  recent_win_rate:     number | null;
  score_threshold: {
    current:       number;
    optimal:       number;
    confidence:    string;
    avg_win_score:  number | null;
    avg_loss_score: number | null;
    separation:    number | null;
  };
  regime_analysis: {
    regime:   string;
    trades:   number;
    win_rate: number | null;
    pnl_usd:  number;
    verdict:  string;
  }[];
  session_analysis: {
    session:  string;
    trades:   number;
    win_rate: number | null;
    pnl_usd:  number;
    verdict:  string;
  }[];
  volatility_analysis: {
    volatility: string;
    trades:     number;
    win_rate:   number | null;
    pnl_usd:    number;
  }[];
  risk_mode: {
    current:        string;
    suggested:      string | null;
    lot_multiplier: number;
    sl_multiplier:  number;
  };
  suggested_actions: {
    type:       string;
    parameter:  string;
    current:    unknown;
    suggested:  unknown;
    confidence: string;
    reason:     string;
    impact:     string;
  }[];
  _stale?: boolean;
}

// ── Cycle Decision (last-decision feed) ───────────────────────────────────────

export interface CycleDecision {
  available:           boolean;
  ts:                  string | null;
  ts_epoch?:           number | null;
  cycle_id?:           string | null;
  action:              string | null;
  symbol?:             string | null;
  // Signal
  signal:              string | null;
  signal_allowed?:     boolean | null;
  signal_score:        number | null;
  signal_block_reasons?: string[];
  // Quality
  setup_score:         number | null;
  setup_grade:         string | null;
  // Execution
  exec_approved?:      boolean | null;
  exec_priority?:      string | null;
  exec_reason?:        string | null;
  // Adaptive engine
  adaptive_mode:       string | null;
  lot_multiplier?:     number | null;
  sl_multiplier?:      number | null;
  tp_multiplier?:      number | null;
  adaptive_dangerous?: boolean;
  // Strategy
  strategy:            string | null;
  strategy_display?:   string | null;
  strategy_reason?:    string | null;
  // Market
  price:               number | null;
  spread_pts:          number | null;
  atr:                 number | null;
  rsi_5m:              number | null;
  ema50_1h?:           number | null;
  ema200_1h?:          number | null;
  ema50_15m?:          number | null;
  ema200_15m?:         number | null;
  trend_1h?:           string | null;
  trend_15m?:          string | null;
  // Regime
  regime:              string | null;
  volatility:          string | null;
  regime_label?:       string | null;
  atr_ratio?:          number | null;
  trend_strength?:     number | null;
  consistency?:        number | null;
  // Context
  session:             string | null;
  session_active?:     boolean | null;
  news_blocked?:       boolean;
  news_event?:         string | null;
  // Trade geometry (if trade was opened)
  sl?:                 number | null;
  tp?:                 number | null;
  sl_pts?:             number | null;
  tp_pts?:             number | null;
  rr_ratio?:           number | null;
  lot_size?:           number | null;
  risk_usd?:           number | null;
  // Risk state
  risk_allowed?:       boolean | null;
  risk_reason?:        string | null;
  daily_pnl?:          number | null;
  trades_today?:       number | null;
  consecutive_losses?: number | null;
  cooldown_active?:    boolean;
  cooldown_reason?:    string | null;
  balance?:            number | null;
  // Outcome
  decision:            string | null;
  rejection_reason:    string | null;
}
