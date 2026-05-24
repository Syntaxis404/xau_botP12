"""
mt5_trading.py
──────────────
MT5 demo trading engine for XAUUSD.

Mirrors the logic of paper_trading.py but executes real market orders on a
MetaTrader 5 demo account (or runs a full simulation when MT5 is unavailable).

Run once per candle close (every 5 minutes via cron/scheduler):
    python mt5_trading.py

What it does each run:
  1.  Check trading session (London / New York only)
  2.  Check the economic news calendar
  3.  Download market data & calculate indicators
  4.  Load all state files (MT5, risk engine, strategy manager, cooldown)
  5.  Connect to MT5 (or confirm simulation mode)
  6.  Check open positions — close any that hit TP / SL
  7.  Check risk-engine protection
  8.  Check cooldown protection
  9.  Select the best strategy for current market regime
  10. Generate a trade signal
  11. Open a new MT5 trade if conditions are met (no duplicate, not paused)
  12. Record an execution log entry with latency
  13. Send Telegram alerts for every event
  14. Save state to trades/mt5_state.json

State file:  trades/mt5_state.json   — open positions, execution logs, stats
Risk file:   trades/risk_state.json  — daily drawdown / streak counters
Strategy:    trades/strategy_stats.json
Cooldown:    trades/cooldown_state.json

MT5 mode detection (automatic):
  - If MetaTrader5 package is installed AND MT5_LOGIN / PASSWORD / SERVER are set
    in config.py → real MT5 demo execution on your broker's server.
  - Otherwise → full simulation: positions are managed in mt5_state.json using
    live price data, with all the same risk / cooldown / strategy logic.
"""

import json
import os
from datetime import datetime, timezone

import mt5_connector
from config import (
    MT5_STATE_FILE,
    PAPER_STARTING_BALANCE,
    PIP_VALUE_PER_LOT,
    EMA_FAST, EMA_SLOW,
    RSI_OVERSOLD, RSI_OVERBOUGHT,
    MT5_TELEGRAM_ALERTS,
)
from indicators import current_rsi, current_ema, current_atr
from market_data import fetch_live_data
from news_filter import check_news_filter
from risk_engine import (
    load_risk_state, save_risk_state,
    calculate_lot_size, check_protection,
    record_trade_opened as risk_record_opened,
    record_trade_closed as risk_record_closed,
    format_block as risk_block,
)
from risk_management import get_session, compute_sl_tp
from telegram_bot import send_message
from regime import detect_regime
from strategies import StrategyContext
import strategy_manager
import cooldown_manager


# ── State management ─────────────────────────────────────────────────────────

def _empty_state() -> dict:
    """Return a fresh MT5 state — used when no state file exists yet."""
    return {
        "mode":              mt5_connector.get_mode(),
        "connected":         False,
        "connection_message": None,
        "account":           {},
        "open_positions":    [],
        "closed_positions":  [],
        "execution_logs":    [],
        "wins":              0,
        "losses":            0,
        "total_pnl_usd":     0.0,
        "total_executed":    0,
        "total_errors":      0,
        "last_ping_ms":      None,
        "last_connected_at": None,
        "last_updated":      None,
    }


def load_state() -> dict:
    """Load MT5 state from disk, merging any new keys from the template."""
    defaults = _empty_state()
    if not os.path.isfile(MT5_STATE_FILE):
        return defaults
    try:
        with open(MT5_STATE_FILE) as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError):
        return defaults
    for k, v in defaults.items():
        state.setdefault(k, v)
    return state


def save_state(state: dict) -> None:
    """Persist MT5 state to disk."""
    state["last_updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(MT5_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


# ── Execution log ─────────────────────────────────────────────────────────────

def _log_entry(
    action: str,
    *,
    signal: str | None = None,
    ticket: int | None = None,
    price: float | None = None,
    volume: float | None = None,
    latency_ms: float = 0.0,
    retcode: int | None = None,
    message: str = "",
    strategy: str | None = None,
    mode: str = "simulation",
    timestamp: str | None = None,
) -> dict:
    """Build a single execution log entry dict."""
    return {
        "timestamp":  timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "action":     action,
        "signal":     signal,
        "ticket":     ticket,
        "price":      price,
        "volume":     volume,
        "latency_ms": latency_ms,
        "retcode":    retcode,
        "message":    message,
        "strategy":   strategy,
        "mode":       mode,
    }


def _append_log(state: dict, entry: dict) -> None:
    """Append an execution log entry, keeping the last 50."""
    logs = state.get("execution_logs", [])
    logs.append(entry)
    state["execution_logs"] = logs[-50:]


# ── Telegram helpers ──────────────────────────────────────────────────────────

def _send(msg: str) -> None:
    """Send a Telegram message (no-op if MT5_TELEGRAM_ALERTS is False)."""
    if MT5_TELEGRAM_ALERTS:
        send_message(msg)


def _mode_tag(mode: str) -> str:
    return "🟢 DEMO LIVE" if mode == "demo_live" else "🔵 SIMULATION"


# ── Position management ───────────────────────────────────────────────────────

def check_open_positions(
    state: dict,
    risk_state: dict,
    strategy_state: dict,
    cooldown_state: dict,
    current_price: float,
    timestamp: str,
) -> None:
    """
    Evaluate every open MT5 position against the current price.

    In simulation mode: compares price to SL/TP and closes internally.
    In live demo mode:  also compares price to SL/TP; MT5 server closes
    positions automatically, but we sync here to keep our state accurate.

    For each position that has hit TP or SL:
      - Calls mt5_connector.close_trade()
      - Updates win/loss counts and P&L
      - Notifies risk engine, strategy manager, and cooldown manager
      - Sends a Telegram alert
      - Appends an execution log entry
    """
    still_open = []

    for pos in state.get("open_positions", []):
        direction   = pos["signal"]
        entry       = pos["entry_price"]
        stop_loss   = pos["stop_loss"]
        take_profit = pos["take_profit"]
        lot         = pos.get("volume", 0.01)
        ticket      = pos["ticket"]

        hit_tp = hit_sl = False
        if direction == "BUY":
            hit_tp = current_price >= take_profit
            hit_sl = current_price <= stop_loss
        elif direction == "SELL":
            hit_tp = current_price <= take_profit
            hit_sl = current_price >= stop_loss

        if not (hit_tp or hit_sl):
            still_open.append(pos)
            continue

        # ── Close the position ─────────────────────────────────────────────
        close_px = take_profit if hit_tp else stop_loss
        result_str = "WIN" if hit_tp else "LOSS"

        close_result = mt5_connector.close_trade(
            ticket=ticket,
            volume=lot,
            signal=direction,
            price=close_px,
        )

        pnl_pts = round(
            (close_px - entry) if direction == "BUY" else (entry - close_px), 2
        )
        pnl_usd = round(pnl_pts * PIP_VALUE_PER_LOT * lot, 2)

        # Update lifetime stats
        if hit_tp:
            state["wins"] += 1
        else:
            state["losses"] += 1
        state["total_pnl_usd"] = round(state["total_pnl_usd"] + pnl_usd, 2)

        # Notify risk engine
        risk_record_closed(risk_state, pnl_usd)

        # Notify strategy manager
        strat_name = pos.get("strategy")
        if strat_name:
            strategy_manager.record_trade_result(
                strategy_state, strat_name, "W" if hit_tp else "L", pnl_usd,
            )

        # Notify cooldown manager
        cooldown_manager.record_trade_closed(cooldown_state, result_str)

        # Archive closed position
        closed_pos = {
            **pos,
            "close_price":  close_px,
            "pnl_points":   pnl_pts,
            "pnl_usd":      pnl_usd,
            "result":       result_str,
            "closed_at":    timestamp,
            "close_latency_ms": close_result.get("latency_ms", 0.0),
        }
        closed = state.get("closed_positions", [])
        closed.append(closed_pos)
        state["closed_positions"] = closed[-100:]

        # Execution log entry
        _append_log(state, _log_entry(
            action="CLOSE",
            signal=direction, ticket=ticket,
            price=close_px, volume=lot,
            latency_ms=close_result.get("latency_ms", 0.0),
            retcode=close_result.get("retcode"),
            message=close_result.get("message", ""),
            strategy=strat_name,
            mode=close_result.get("mode", mt5_connector.get_mode()),
            timestamp=timestamp,
        ))

        # Telegram alert
        total_closed = state["wins"] + state["losses"]
        win_rate     = round(state["wins"] / total_closed * 100, 1) if total_closed else 0
        pnl_icon     = "🟢" if state["total_pnl_usd"] >= 0 else "🔴"
        mode_tag     = _mode_tag(close_result.get("mode", mt5_connector.get_mode()))

        _send(
            f"{'✅ MT5 TRADE CLOSED — WIN' if hit_tp else '❌ MT5 TRADE CLOSED — LOSS'}\n\n"
            f"🏷 Mode:        {mode_tag}\n"
            f"🆔 Ticket:      #{ticket}\n"
            f"📌 Direction:   {direction}\n"
            f"💰 Entry:       {entry}\n"
            f"🏁 Close:       {close_px}\n"
            f"📦 Volume:      {lot} lots\n"
            f"{'🎯 TP Hit' if hit_tp else '🛑 SL Hit'}\n"
            f"{'🟢' if pnl_usd >= 0 else '🔴'} P&L: "
            f"{'+' if pnl_usd >= 0 else ''}{pnl_usd} USD\n"
            f"⚡ Latency:     {close_result.get('latency_ms', 0.0):.0f} ms\n\n"
            f"── MT5 Statistics ──\n"
            f"📈 Closed:     {total_closed}\n"
            f"✅ Wins:       {state['wins']}\n"
            f"❌ Losses:     {state['losses']}\n"
            f"🎯 Win Rate:   {win_rate}%\n"
            f"{pnl_icon} Total P&L: ${state['total_pnl_usd']}\n\n"
            f"⏰ {timestamp}"
        )

        print(
            f"[MT5] Closed #{ticket} {direction} @ {close_px}  "
            f"P&L: {'+' if pnl_usd >= 0 else ''}{pnl_usd} USD  ({result_str})"
        )

    state["open_positions"] = still_open


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    mode_tag  = _mode_tag(mt5_connector.get_mode())

    # 1. Session check
    session_label, session_active = get_session()
    print(f"[MT5] Session: {session_label}")
    if not session_active:
        print("[MT5] Outside active trading session. Exiting.")
        return

    # 2. News filter
    print("[MT5] Checking economic calendar...")
    news_blocked, news_event, minutes_away = check_news_filter()
    if news_blocked:
        _send(
            f"🚫 MT5 — High-impact USD news detected — Trading paused\n\n"
            f"📰 Event:    {news_event}\n"
            f"⏱ Distance: ~{minutes_away} min\n"
            f"⏰ Time:     {timestamp}"
        )
        return

    # 3. Fetch market data
    print("[MT5] Downloading market data...")
    data_1h, data_15m, data_5m = fetch_live_data()
    if data_1h.empty or data_15m.empty or data_5m.empty:
        print("[MT5] Failed to fetch market data.")
        return

    # 4. Calculate indicators
    ema50_1h   = current_ema(data_1h["Close"],  EMA_FAST)
    ema200_1h  = current_ema(data_1h["Close"],  EMA_SLOW)
    atr        = current_atr(data_1h)
    ema50_15m  = current_ema(data_15m["Close"], EMA_FAST)
    ema200_15m = current_ema(data_15m["Close"], EMA_SLOW)
    rsi_5m     = current_rsi(data_5m["Close"])
    price      = round(data_5m["Close"].iloc[-1], 2)
    bullish_1h  = ema50_1h  > ema200_1h
    bullish_15m = ema50_15m > ema200_15m

    print(f"[MT5] Price: {price}  RSI(5M): {rsi_5m}  ATR: {atr}")

    # 5. Load all state files
    mt5_state      = load_state()
    strategy_state = strategy_manager.load_state()
    cooldown_state = cooldown_manager.load_state()

    # 6. Connect to MT5 (or confirm simulation) — must happen BEFORE reading
    #    account balance so that account_info() has an authenticated session.
    conn = mt5_connector.connect()
    mt5_state["connected"]          = conn["success"]
    mt5_state["mode"]               = conn["mode"]
    mt5_state["connection_message"] = conn["message"]
    if conn["success"] and conn.get("account"):
        mt5_state["account"]        = conn["account"]
    if conn["success"]:
        mt5_state["last_connected_at"] = timestamp
    print(f"[MT5] {conn['message']}  (latency: {conn['latency_ms']:.0f} ms)")

    # Read live account balance AFTER connect so the MT5 session is active.
    # In real mode this returns actual broker balance (e.g. $10 demo account).
    # In simulation mode this returns PAPER_STARTING_BALANCE as a placeholder.
    if conn["success"] and conn.get("account"):
        balance = conn["account"].get("balance", PAPER_STARTING_BALANCE)
    else:
        balance = mt5_connector.get_account_info().get("balance", PAPER_STARTING_BALANCE)
    risk_state = load_risk_state(balance)
    print(f"[MT5] Balance: ${balance}  Open positions: {len(mt5_state['open_positions'])}")

    if not conn["success"]:
        _send(
            f"⚠️ MT5 Connection Failed\n\n"
            f"📋 Error:  {conn['message']}\n"
            f"⏰ Time:   {timestamp}\n\n"
            f"Check your MT5_LOGIN / MT5_PASSWORD / MT5_SERVER in config.py."
        )
        _append_log(mt5_state, _log_entry(
            action="ERROR", message=f"Connection failed: {conn['message']}",
            latency_ms=conn["latency_ms"], mode=conn["mode"], timestamp=timestamp,
        ))
        save_state(mt5_state)
        return

    # Measure ping latency after a successful connection
    ping_ms = mt5_connector.ping()
    mt5_state["last_ping_ms"] = ping_ms
    if ping_ms is not None:
        print(f"[MT5] Ping: {ping_ms:.0f} ms")

    # 7. Detect regime (needed for cooldown + strategy selection)
    regime_info = detect_regime(data_1h)

    # 8. Check extreme-volatility cooldown
    atr_ratio_val = regime_info.get("atr_ratio", 1.0)
    cooldown_manager.check_volatility_cooldown(cooldown_state, atr_ratio=atr_ratio_val)

    # 9. Check and close open positions (SL/TP hit check)
    check_open_positions(
        mt5_state, risk_state, strategy_state, cooldown_state,
        current_price=price, timestamp=timestamp,
    )

    # 10. Risk-engine protection check
    allowed, reason = check_protection(risk_state)
    if not allowed:
        msg = (
            f"🛡 MT5 PROTECTION ACTIVE — No new trades\n\n"
            f"🏷 Mode:    {mode_tag}\n"
            f"⚠️  Reason: {reason}\n"
            f"⏰ Time:   {timestamp}\n\n"
            f"{risk_block(risk_state)}"
        )
        print(f"[MT5] Protection active: {reason}")
        _send(msg)
        _save_all(mt5_state, risk_state, strategy_state, cooldown_state)
        return

    # 11. Cooldown protection check
    if cooldown_manager.is_in_cooldown(cooldown_state):
        status = cooldown_manager.get_status(cooldown_state)
        msg = (
            f"⏳ MT5 COOLDOWN ACTIVE — No new trades\n\n"
            f"🏷 Mode:      {mode_tag}\n"
            f"📋 Reason:   {status['reason']}\n"
            f"⏳ Remaining: {status['minutes_remaining']:.0f} min\n"
            f"⏰ Time:     {timestamp}"
        )
        print(f"[MT5] Cooldown active: {status['reason']}")
        _send(msg)
        _save_all(mt5_state, risk_state, strategy_state, cooldown_state)
        return

    # 12. Strategy selection + signal generation
    selection = strategy_manager.select_strategy(
        strategy_state,
        regime=regime_info.get("regime",     "Unknown"),
        volatility=regime_info.get("volatility", "Unknown"),
    )
    print(f"[MT5] Strategy: {selection['display_name']}  — {selection['reason']}")

    if selection["strategy"] is None:
        signal = "NO TRADE"
    else:
        ctx = StrategyContext(
            price=price, rsi_5m=rsi_5m,
            bullish_1h=bullish_1h, bullish_15m=bullish_15m,
            atr=atr,
            regime=regime_info.get("regime",     "Unknown"),
            volatility=regime_info.get("volatility", "Unknown"),
            data_1h=data_1h,
        )
        signal = selection["strategy"].evaluate(ctx)

    print(f"[MT5] Signal: {signal}")

    # 13. Duplicate position check — never open two positions in the same direction
    already_open = any(p["signal"] == signal for p in mt5_state.get("open_positions", []))

    if signal == "NO TRADE" or already_open:
        action = "no_signal" if signal == "NO TRADE" else "duplicate"
        print(f"[MT5] No trade opened ({action}).")
        _save_all(mt5_state, risk_state, strategy_state, cooldown_state)
        return

    # 14. Calculate SL / TP and lot size
    stop_loss, take_profit = compute_sl_tp(signal, price, atr)
    lot_info = calculate_lot_size(balance, price, stop_loss)
    volume   = lot_info["lot"]

    # 15. Open the trade via MT5 connector
    print(f"[MT5] Opening {signal} @ {price}  SL:{stop_loss}  TP:{take_profit}  Vol:{volume}")
    open_result = mt5_connector.open_trade(
        signal=signal, price=price,
        stop_loss=stop_loss, take_profit=take_profit,
        volume=volume,
        comment=f"{mt5_connector.get_active_symbol()} bot — {selection.get('name','')}"
    )

    mt5_state["total_executed"] += 1

    if not open_result["success"]:
        # ── Execution error ────────────────────────────────────────────────
        mt5_state["total_errors"] += 1
        _append_log(mt5_state, _log_entry(
            action="ERROR", signal=signal,
            price=price, volume=volume,
            latency_ms=open_result.get("latency_ms", 0.0),
            retcode=open_result.get("retcode"),
            message=open_result.get("message", "Unknown error"),
            strategy=selection.get("name"),
            mode=open_result.get("mode", mt5_connector.get_mode()),
            timestamp=timestamp,
        ))
        _send(
            f"❌ MT5 EXECUTION ERROR\n\n"
            f"🏷 Mode:     {mode_tag}\n"
            f"📌 Signal:   {signal} {mt5_connector.get_active_symbol()}\n"
            f"📊 Symbol:   {mt5_connector.get_active_symbol()}\n"
            f"📦 Volume:   {volume} lots\n"
            f"🛑 SL:       {stop_loss}\n"
            f"🎯 TP:       {take_profit}\n"
            f"❗ Error:    {open_result.get('message', 'Unknown error')}\n"
            f"🔢 Retcode:  {open_result.get('retcode')}\n"
            f"💬 Broker:   {open_result.get('broker_comment', 'N/A')}\n"
            f"⚡ Latency:  {open_result.get('latency_ms', 0):.0f} ms\n"
            f"⏰ Time:     {timestamp}"
        )
        print(f"[MT5] Execution error: {open_result.get('message')}")
        _save_all(mt5_state, risk_state, strategy_state, cooldown_state)
        return

    # ── Trade opened successfully ──────────────────────────────────────────
    ticket   = open_result["ticket"]
    fill_px  = open_result["price"]
    latency  = open_result.get("latency_ms", 0.0)
    exec_mode = open_result.get("mode", mt5_connector.get_mode())

    # Record the position
    new_position = {
        "ticket":       ticket,
        "signal":       signal,
        "entry_price":  fill_px,
        "stop_loss":    stop_loss,
        "take_profit":  take_profit,
        "volume":       volume,
        "risk_usd":     lot_info["risk_amount"],
        "session":      session_label,
        "strategy":     selection.get("name"),
        "strategy_label": selection.get("display_name"),
        "regime":       regime_info.get("regime"),
        "regime_label": regime_info.get("label"),
        "opened_at":    timestamp,
        "open_latency_ms": latency,
    }
    mt5_state["open_positions"].append(new_position)

    # Execution log
    _append_log(mt5_state, _log_entry(
        action="OPEN", signal=signal,
        ticket=ticket, price=fill_px, volume=volume,
        latency_ms=latency,
        retcode=open_result.get("retcode"),
        message=open_result.get("message", ""),
        strategy=selection.get("name"),
        mode=exec_mode, timestamp=timestamp,
    ))

    # Notify risk engine, strategy manager, cooldown manager
    risk_record_opened(risk_state)
    strategy_manager.record_trade_opened(strategy_state, selection.get("name", ""))
    cooldown_manager.record_trade_opened(cooldown_state, timestamp)
    cooldown_manager.check_frequency_cooldown(cooldown_state)

    # Update average latency stat
    all_latencies = [
        e["latency_ms"]
        for e in mt5_state.get("execution_logs", [])
        if e.get("latency_ms") is not None and e.get("action") == "OPEN"
    ]
    mt5_state["avg_latency_ms"] = (
        round(sum(all_latencies) / len(all_latencies), 1) if all_latencies else 0.0
    )

    # Telegram alert
    total_closed = mt5_state["wins"] + mt5_state["losses"]
    win_rate     = round(mt5_state["wins"] / total_closed * 100, 1) if total_closed else 0
    direction_icon = "🟢" if signal == "BUY" else "🔴"

    _send(
        f"{direction_icon} MT5 TRADE OPENED — {signal} {mt5_connector.get_active_symbol()}\n\n"
        f"🏷 Mode:        {_mode_tag(exec_mode)}\n"
        f"🆔 Ticket:      #{ticket}\n"
        f"💰 Fill Price:  {fill_px}\n"
        f"🛑 Stop Loss:   {stop_loss}\n"
        f"🎯 Take Profit: {take_profit}\n"
        f"📦 Volume:      {volume} lots\n"
        f"💵 Risk:        ${lot_info['risk_amount']}\n"
        f"⚡ Latency:     {latency:.0f} ms\n"
        f"🕐 Session:     {session_label}\n"
        f"🧠 Strategy:    {selection.get('display_name', '—')}\n"
        f"🌐 Regime:      {regime_info.get('label', '—')}\n\n"
        f"── MT5 Statistics ──\n"
        f"📂 Open:       {len(mt5_state['open_positions'])}\n"
        f"📈 Closed:     {total_closed}\n"
        f"✅ Wins:       {mt5_state['wins']}\n"
        f"❌ Losses:     {mt5_state['losses']}\n"
        f"🎯 Win Rate:   {win_rate}%\n\n"
        f"⏰ {timestamp}"
    )
    print(f"[MT5] Trade #{ticket} opened: {signal} {volume} lots @ {fill_px}  ({latency:.0f} ms)")

    # 16. Persist everything
    _save_all(mt5_state, risk_state, strategy_state, cooldown_state)
    print(f"[MT5] State saved.")

    # Disconnect cleanly
    mt5_connector.disconnect()


def _save_all(
    mt5_state: dict,
    risk_state: dict,
    strategy_state: dict,
    cooldown_state: dict,
) -> None:
    """Persist all four state files in one call."""
    save_state(mt5_state)
    save_risk_state(risk_state)
    strategy_manager.save_state(strategy_state)
    cooldown_manager.save_state(cooldown_state)


if __name__ == "__main__":
    main()
