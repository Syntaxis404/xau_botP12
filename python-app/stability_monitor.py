"""
stability_monitor.py
────────────────────
Sistema central de estabilidad y auto-recuperación para el bot XAUUSD.

Responsabilidades:
  - Monitoreo de componentes: MT5, bridge, Telegram, trading engine, watchdog
  - Heartbeat periódico (trades/heartbeat.json)
  - Reconexión automática MT5 con backoff y conteo de intentos
  - Detección de bridge caído / sincronización automática
  - Activación de SAFE MODE ante fallos críticos
  - Crash recovery: restaura estado y evita trades duplicados

Estado persistido:
  - trades/stability.json  — estado completo de componentes + safe mode
  - trades/heartbeat.json  — señal de vida compacta para el dashboard

Compatibilidad: Linux (simulación) y Windows (MT5 real). Todas las funciones
son no-bloqueantes y never-raise — los errores se registran pero no tumban
el watchdog.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Optional

# ── Rutas de archivos ─────────────────────────────────────────────────────────

STABILITY_FILE  = os.path.join("trades", "stability.json")
HEARTBEAT_FILE  = os.path.join("trades", "heartbeat.json")

# ── Umbrales configurables ────────────────────────────────────────────────────

HEARTBEAT_INTERVAL_S        = 60      # Escribir heartbeat cada N segundos
BRIDGE_STALE_THRESHOLD_S    = 600     # Bridge dato viejo (>10 min) = desconectado
BRIDGE_CRITICAL_THRESHOLD_S = 1800    # Bridge dato muy viejo (>30 min) = crítico
MT5_RECONNECT_MAX_RETRIES   = 5       # Intentos máximos antes de escalar
MT5_RECONNECT_BACKOFF_S     = [30, 60, 120, 300, 600]  # Backoff por intento (s)
SAFE_MODE_CONSEC_FAILS      = 3       # Fallos watchdog consecutivos para safe mode
SAFE_MODE_AUTO_CLEAR_S      = 1800    # Auto-limpiar safe mode tras 30 min (0 = nunca)
TELEGRAM_FAIL_THRESHOLD     = 3       # Fallos Telegram antes de marcar degraded
TRADING_ENGINE_STALE_S      = 900     # Sin ciclo en 15 min = trading engine muerto


# ── Helpers internos ──────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_ts() -> float:
    return time.time()


def _age_s(iso_str: Optional[str]) -> Optional[float]:
    """Segundos desde una cadena ISO UTC. None si el string es None/inválido."""
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return (_now_ts() - dt.timestamp())
    except Exception:
        return None


def _read_json(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def _write_json(path: str, data: dict) -> None:
    """Atomic write: write to .tmp then os.replace() to prevent partial reads."""
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        # Fallback to direct write if atomic replace fails
        try:
            with open(path, "w") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass
        try:
            os.unlink(tmp)
        except Exception:
            pass


# ── Estado por defecto ────────────────────────────────────────────────────────

def _default_state() -> dict:
    now = _now_iso()
    return {
        "safe_mode":             False,
        "safe_mode_reason":      None,
        "safe_mode_activated_at": None,
        "safe_mode_auto_clear_at": None,
        "components": {
            "watchdog": {
                "status":       "ok",
                "last_ok_at":   now,
                "failures":     0,
                "detail":       "Watchdog loop running",
            },
            "mt5": {
                "status":              "ok",
                "last_ok_at":          None,
                "reconnect_attempts":  0,
                "last_reconnect_at":   None,
                "last_reconnect_ok":   None,
                "detail":              "Not checked yet",
            },
            "bridge": {
                "status":        "ok",
                "last_sync_at":  None,
                "latency_ms":    None,
                "stale":         False,
                "detail":        "Not checked yet",
            },
            "telegram": {
                "status":   "ok",
                "failures": 0,
                "last_ok_at": None,
                "detail":   "Not checked yet",
            },
            "trading_engine": {
                "status":              "ok",
                "last_cycle_at":       None,
                "consecutive_failures": 0,
                "detail":              "Not started yet",
            },
        },
        "uptime_since":              None,
        "total_reconnect_attempts":  0,
        "cycle_count":               0,
        "last_updated":              now,
        "version":                   2,
    }


# ── StabilityMonitor ──────────────────────────────────────────────────────────

class StabilityMonitor:
    """
    Singleton que gestiona el estado de estabilidad del bot.

    Uso en watchdog.py:
        monitor = StabilityMonitor()
        monitor.mark_watchdog_alive()          # cada iteración del loop
        monitor.check_bridge()                 # cada ciclo de trading
        monitor.record_cycle_ok()             # tras ciclo exitoso
        monitor.record_cycle_fail(err)        # tras ciclo fallido
        monitor.update_heartbeat()             # cada HEARTBEAT_INTERVAL_S
        monitor.maybe_auto_clear_safe_mode()  # antes de cada ciclo
    """

    def __init__(self) -> None:
        state = _read_json(STABILITY_FILE)
        if not state or state.get("version", 0) < 2:
            state = _default_state()
        # Back-fill missing keys
        default = _default_state()
        for k, v in default.items():
            state.setdefault(k, v)
        for comp, vals in default["components"].items():
            state["components"].setdefault(comp, {})
            for fk, fv in vals.items():
                state["components"][comp].setdefault(fk, fv)

        self._state = state
        if self._state["uptime_since"] is None:
            self._state["uptime_since"] = _now_iso()

        self._last_heartbeat_ts = 0.0
        self._save()

    # ── Persistencia ──────────────────────────────────────────────────────────

    def _save(self) -> None:
        self._state["last_updated"] = _now_iso()
        _write_json(STABILITY_FILE, self._state)

    def get_state(self) -> dict:
        return dict(self._state)

    # ── Watchdog ──────────────────────────────────────────────────────────────

    def mark_watchdog_alive(self) -> None:
        """Llamar en cada iteración del loop principal del watchdog."""
        c = self._state["components"]["watchdog"]
        c["status"]     = "ok"
        c["last_ok_at"] = _now_iso()
        c["failures"]   = 0
        c["detail"]     = "Watchdog loop running"
        self._save()

    def record_watchdog_stall(self, reason: str = "") -> None:
        """Registrar una iteración fallida del watchdog (uso interno)."""
        c = self._state["components"]["watchdog"]
        c["failures"] = c.get("failures", 0) + 1
        c["detail"]   = reason or "Watchdog iteration stalled"
        fails = c["failures"]
        c["status"] = "critical" if fails >= SAFE_MODE_CONSEC_FAILS else "degraded"
        if fails >= SAFE_MODE_CONSEC_FAILS and not self._state["safe_mode"]:
            self.activate_safe_mode(f"Watchdog stalled {fails} consecutive times: {reason}")
        self._save()

    # ── Trading Engine ─────────────────────────────────────────────────────────

    def record_cycle_ok(self) -> None:
        """Llamar tras un ciclo de paper_trading.main() exitoso."""
        now = _now_iso()
        self._state["cycle_count"] = self._state.get("cycle_count", 0) + 1
        c = self._state["components"]["trading_engine"]
        c["status"]               = "ok"
        c["last_cycle_at"]        = now
        c["consecutive_failures"] = 0
        c["detail"]               = f"Last cycle OK at {now}"
        self._save()

    def record_cycle_fail(self, error: str) -> None:
        """Llamar tras un ciclo de paper_trading.main() fallido."""
        c = self._state["components"]["trading_engine"]
        c["consecutive_failures"] = c.get("consecutive_failures", 0) + 1
        fails = c["consecutive_failures"]
        c["status"] = "critical" if fails >= SAFE_MODE_CONSEC_FAILS else "degraded"
        c["detail"] = f"{fails} consecutive failure(s): {error[:200]}"
        if fails >= SAFE_MODE_CONSEC_FAILS and not self._state["safe_mode"]:
            self.activate_safe_mode(
                f"Trading engine crashed {fails} consecutive times: {error[:150]}"
            )
        self._save()

    # ── MT5 ───────────────────────────────────────────────────────────────────

    def record_mt5_ok(self, detail: str = "") -> None:
        """Llamar cuando MT5 se conecta/responde correctamente."""
        c = self._state["components"]["mt5"]
        c["status"]             = "ok"
        c["last_ok_at"]         = _now_iso()
        c["last_reconnect_ok"]  = True
        c["detail"]             = detail or "MT5 connected"
        self._save()

    def record_mt5_fail(self, detail: str = "") -> None:
        """Llamar cuando MT5 falla o se desconecta."""
        c = self._state["components"]["mt5"]
        c["status"]             = "degraded"
        c["last_reconnect_ok"]  = False
        c["detail"]             = detail or "MT5 connection failed"
        self._save()

    def record_mt5_reconnect_attempt(self, success: bool, detail: str = "") -> None:
        """Registrar un intento de reconexión MT5."""
        c = self._state["components"]["mt5"]
        c["reconnect_attempts"]  = c.get("reconnect_attempts", 0) + 1
        c["last_reconnect_at"]   = _now_iso()
        c["last_reconnect_ok"]   = success
        self._state["total_reconnect_attempts"] = (
            self._state.get("total_reconnect_attempts", 0) + 1
        )
        if success:
            c["status"]    = "ok"
            c["last_ok_at"] = _now_iso()
            c["detail"]    = f"Reconnected OK — {detail}" if detail else "Reconnected OK"
        else:
            attempts = c["reconnect_attempts"]
            c["status"] = "critical" if attempts >= MT5_RECONNECT_MAX_RETRIES else "degraded"
            c["detail"] = f"Attempt {attempts}/{MT5_RECONNECT_MAX_RETRIES} failed: {detail}"
            if attempts >= MT5_RECONNECT_MAX_RETRIES and not self._state["safe_mode"]:
                self.activate_safe_mode(
                    f"MT5 reconnect failed {attempts} times — last error: {detail}"
                )
        self._save()

    def get_mt5_reconnect_attempts(self) -> int:
        return self._state["components"]["mt5"].get("reconnect_attempts", 0)

    def reset_mt5_reconnect_attempts(self) -> None:
        self._state["components"]["mt5"]["reconnect_attempts"] = 0
        self._save()

    # ── Bridge ────────────────────────────────────────────────────────────────

    def check_bridge(self) -> dict:
        """
        Verifica el estado del bridge Windows→Replit.

        Lee mt5_bridge.json y calcula qué tan viejo es el dato.
        Retorna: {"stale": bool, "critical": bool, "age_s": float | None, "detail": str}
        """
        c = self._state["components"]["bridge"]
        bridge_file = os.path.join("trades", "mt5_bridge.json")

        if not os.path.exists(bridge_file):
            c["status"]  = "ok"
            c["stale"]   = False
            c["detail"]  = "No bridge (simulation mode)"
            self._save()
            return {"stale": False, "critical": False, "age_s": None,
                    "detail": "No bridge file — simulation mode"}

        data = _read_json(bridge_file)
        pushed_at = data.get("pushed_at") or data.get("checked_at")
        age_s = _age_s(pushed_at)
        latency_ms = data.get("response_ms")
        c["latency_ms"]   = latency_ms
        c["last_sync_at"] = pushed_at

        if age_s is None:
            c["status"] = "degraded"
            c["stale"]  = True
            c["detail"] = "Bridge timestamp missing or invalid"
            self._save()
            return {"stale": True, "critical": False, "age_s": None,
                    "detail": "Bridge timestamp missing"}

        stale    = age_s > BRIDGE_STALE_THRESHOLD_S
        critical = age_s > BRIDGE_CRITICAL_THRESHOLD_S

        if critical:
            c["status"] = "critical"
            c["stale"]  = True
            c["detail"] = f"Bridge CRITICAL: no data for {age_s/60:.0f} min"
            if not self._state["safe_mode"]:
                self.activate_safe_mode(
                    f"Bridge unresponsive for {age_s/60:.0f} min (>{BRIDGE_CRITICAL_THRESHOLD_S//60} min threshold)"
                )
        elif stale:
            c["status"] = "degraded"
            c["stale"]  = True
            c["detail"] = f"Bridge stale: last sync {age_s/60:.1f} min ago"
        else:
            c["status"]   = "ok"
            c["stale"]    = False
            c["last_sync_at"] = pushed_at
            c["detail"]   = f"Bridge OK — latency {latency_ms} ms, synced {age_s:.0f}s ago"

        self._save()
        return {
            "stale":    stale,
            "critical": critical,
            "age_s":    age_s,
            "detail":   c["detail"],
        }

    # ── Telegram ──────────────────────────────────────────────────────────────

    def record_telegram_ok(self) -> None:
        c = self._state["components"]["telegram"]
        c["status"]    = "ok"
        c["last_ok_at"] = _now_iso()
        c["failures"]  = 0
        c["detail"]    = "Telegram operational"
        self._save()

    def record_telegram_fail(self, detail: str = "") -> None:
        c = self._state["components"]["telegram"]
        c["failures"] = c.get("failures", 0) + 1
        fails = c["failures"]
        c["status"] = "degraded" if fails >= TELEGRAM_FAIL_THRESHOLD else "ok"
        c["detail"] = f"{fails} failure(s): {detail[:200]}"
        self._save()

    # ── Safe Mode ─────────────────────────────────────────────────────────────

    def activate_safe_mode(self, reason: str) -> None:
        """Activar SAFE MODE — bloquea nuevas operaciones."""
        if self._state["safe_mode"]:
            return  # Ya activo, no sobreescribir
        now = _now_iso()
        self._state["safe_mode"]             = True
        self._state["safe_mode_reason"]      = reason
        self._state["safe_mode_activated_at"] = now
        if SAFE_MODE_AUTO_CLEAR_S > 0:
            clear_ts = _now_ts() + SAFE_MODE_AUTO_CLEAR_S
            clear_dt = datetime.fromtimestamp(clear_ts, tz=timezone.utc)
            self._state["safe_mode_auto_clear_at"] = (
                clear_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            )
        else:
            self._state["safe_mode_auto_clear_at"] = None
        print(f"[STABILITY] ⚡ SAFE MODE ACTIVATED: {reason}")
        self._save()

    def clear_safe_mode(self, reason: str = "Manual clear") -> None:
        """Desactivar SAFE MODE."""
        self._state["safe_mode"]              = False
        self._state["safe_mode_reason"]       = None
        self._state["safe_mode_activated_at"] = None
        self._state["safe_mode_auto_clear_at"] = None
        # Reset component failure counters
        for comp in self._state["components"].values():
            if comp.get("status") in ("critical", "degraded"):
                comp["failures"]            = 0
                comp["consecutive_failures"] = 0
        print(f"[STABILITY] ✅ Safe mode cleared: {reason}")
        self._save()

    def is_safe_mode(self) -> bool:
        return bool(self._state.get("safe_mode", False))

    def maybe_auto_clear_safe_mode(self) -> bool:
        """
        Comprueba si el safe mode puede limpiarse automáticamente.
        Retorna True si se limpió en esta llamada.
        """
        if not self._state["safe_mode"]:
            return False
        auto_at = self._state.get("safe_mode_auto_clear_at")
        if not auto_at:
            return False
        age = _age_s(auto_at)
        # age_s devuelve segundos DESDE auto_clear_at; si ya pasó, age > 0
        # Nota: auto_clear_at es en el futuro, así que age_s será negativo hasta que llegue
        # Hacemos la comparación al revés: el tiempo actual supera auto_clear_at
        try:
            clear_dt = datetime.fromisoformat(auto_at.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= clear_dt:
                self.clear_safe_mode("Auto-clear timeout reached")
                return True
        except Exception:
            pass
        return False

    # ── Heartbeat ─────────────────────────────────────────────────────────────

    def update_heartbeat(self, force: bool = False) -> bool:
        """
        Escribir heartbeat.json si han pasado HEARTBEAT_INTERVAL_S segundos.
        Retorna True si se escribió el heartbeat.

        El heartbeat es un JSON compacto que el dashboard puede leer rápido
        para saber si el bot sigue vivo sin parsear el stability.json completo.
        """
        now_ts = _now_ts()
        if not force and (now_ts - self._last_heartbeat_ts) < HEARTBEAT_INTERVAL_S:
            return False

        self._last_heartbeat_ts = now_ts
        comps = self._state["components"]

        def _ok(comp_name: str) -> bool:
            return comps.get(comp_name, {}).get("status", "ok") == "ok"

        uptime_since = self._state.get("uptime_since")
        uptime_s = 0.0
        if uptime_since:
            age = _age_s(uptime_since)
            uptime_s = abs(age) if age is not None else 0.0

        heartbeat = {
            "bot_alive":      True,
            "watchdog_alive": _ok("watchdog"),
            "mt5_alive":      _ok("mt5"),
            "bridge_alive":   _ok("bridge"),
            "telegram_alive": _ok("telegram"),
            "engine_alive":   _ok("trading_engine"),
            "safe_mode":      self._state["safe_mode"],
            "cycle_count":    self._state.get("cycle_count", 0),
            "uptime_seconds": round(uptime_s),
            "last_heartbeat": _now_iso(),
        }
        _write_json(HEARTBEAT_FILE, heartbeat)
        return True

    # ── Resumen para logs ──────────────────────────────────────────────────────

    def status_line(self) -> str:
        """Una línea de estado para los logs del watchdog."""
        comps = self._state["components"]
        parts = []
        for name in ("watchdog", "mt5", "bridge", "telegram", "trading_engine"):
            s = comps.get(name, {}).get("status", "?")
            icon = "✅" if s == "ok" else ("⚠️" if s == "degraded" else "🆘")
            parts.append(f"{name}:{icon}")
        safe = " | ⚡SAFE MODE" if self._state["safe_mode"] else ""
        return "  ".join(parts) + safe
```
