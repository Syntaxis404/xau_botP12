"""
config_health.py
────────────────
Computes which credentials are configured and from which tier, then writes
the result to trades/config_health.json.

Called automatically at watchdog startup and on demand via the API.
Run standalone:  python config_health.py
"""

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
HEALTH_FILE = os.path.join(_HERE, "trades", "config_health.json")


def _source(env_key: str, save_key: str, saved: dict, fallback: str | int) -> str:
    """Return the tier this key is loaded from."""
    if os.getenv(env_key, ""):
        return "env"
    if saved.get(save_key or env_key, ""):
        return "saved"
    fb = str(fallback) if fallback else ""
    if fb and fb != "0":
        return "fallback"
    return "missing"


def compute_health() -> dict:
    """Compute config health without importing config (avoids side-effects)."""
    # Import saved_config directly (it doesn't import config)
    sys.path.insert(0, _HERE)
    from saved_config import load as _load  # type: ignore[import]
    saved = _load()

    # Pull fallback constants from config — but only what we need
    # (We do a restricted import to avoid triggering MT5 init)
    try:
        import importlib.util, types
        spec = importlib.util.spec_from_file_location("_cfg", os.path.join(_HERE, "config.py"))
        mod = types.ModuleType("_cfg")
        assert spec and spec.loader
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        tg_fb   = getattr(mod, "TELEGRAM_TOKEN_FALLBACK",   "")
        cid_fb  = getattr(mod, "TELEGRAM_CHAT_ID_FALLBACK", "")
        m5l_fb  = str(getattr(mod, "MT5_LOGIN_FALLBACK",    0))
        m5p_fb  = getattr(mod, "MT5_PASSWORD_FALLBACK",     "")
        m5s_fb  = getattr(mod, "MT5_SERVER_FALLBACK",       "")
    except Exception:
        tg_fb = cid_fb = m5l_fb = m5p_fb = m5s_fb = ""

    def src(env_key, save_key, fallback):
        if os.getenv(env_key, ""):
            return "env"
        if saved.get(save_key or env_key, ""):
            return "saved"
        if str(fallback) and str(fallback) != "0":
            return "fallback"
        return "missing"

    tg_token_src   = src("TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", tg_fb)
    tg_chat_src    = src("TELEGRAM_CHAT_ID",   "TELEGRAM_CHAT_ID",   cid_fb)
    mt5_login_src  = src("MT5_LOGIN",          "MT5_LOGIN",          m5l_fb)
    mt5_pass_src   = src("MT5_PASSWORD",       "MT5_PASSWORD",       m5p_fb)
    mt5_server_src = src("MT5_SERVER",         "MT5_SERVER",         m5s_fb)

    missing = [
        k for k, s in [
            ("TELEGRAM_BOT_TOKEN", tg_token_src),
            ("TELEGRAM_CHAT_ID",   tg_chat_src),
        ] if s == "missing"
    ]

    mt5_configured = mt5_login_src != "missing"

    health = {
        "telegram": {
            "token_source":   tg_token_src,
            "chat_id_source": tg_chat_src,
            "configured":     tg_token_src != "missing" and tg_chat_src != "missing",
        },
        "mt5": {
            "login_source":    mt5_login_src,
            "password_source": mt5_pass_src,
            "server_source":   mt5_server_src,
            "configured":      mt5_configured,
        },
        "missing_critical": missing,
        "overall": (
            "complete" if not missing else
            "partial"  if len(missing) < 2 else
            "empty"
        ),
        "checked_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
    }
    return health


def write_health() -> dict:
    """Compute and persist the config health file."""
    os.makedirs(os.path.join(_HERE, "trades"), exist_ok=True)
    health = compute_health()
    with open(HEALTH_FILE, "w") as f:
        json.dump(health, f, indent=2)
    return health


if __name__ == "__main__":
    h = write_health()
    print(json.dumps(h, indent=2))
