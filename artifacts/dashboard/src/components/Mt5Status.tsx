import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  CheckCircle2, AlertTriangle, RefreshCw,
  Wifi, WifiOff, Server, ChevronDown, Monitor,
} from "lucide-react";
import { format } from "date-fns";
import type { Mt5Status } from "@/hooks/use-bot-data";

interface Mt5StatusProps {
  mt5: Mt5Status | null;
  onCheck: () => Promise<{ success: boolean; result?: Mt5Status; error?: string }>;
}

const StatusDot = ({ ok, pulse = false }: { ok: boolean | null; pulse?: boolean }) => (
  <span className={`w-2 h-2 rounded-full shrink-0 ${
    ok === null ? "bg-gray-600" :
    ok ? `bg-emerald-500 ${pulse ? "animate-pulse" : ""}` : "bg-red-500"
  }`} />
);

const Row = ({ label, ok, value }: { label: string; ok: boolean | null; value?: string }) => (
  <div className="flex items-center justify-between py-1.5 border-b border-border/20 last:border-0">
    <div className="flex items-center gap-2 text-xs">
      <StatusDot ok={ok} pulse={ok === true} />
      <span className={ok === null ? "text-muted-foreground" : ok ? "text-gray-300" : "text-red-400"}>
        {label}
      </span>
    </div>
    {value != null && <span className="text-xs text-muted-foreground font-mono">{value}</span>}
  </div>
);

export default function Mt5Status({ mt5, onCheck }: Mt5StatusProps) {
  const [checking, setChecking] = useState(false);
  const [showSteps, setShowSteps] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCheck = async () => {
    setChecking(true);
    setError(null);
    const result = await onCheck();
    if (!result.success && !result.result) {
      setError(result.error ?? "Unknown error");
    }
    setChecking(false);
  };

  const mode              = mt5?.mode ?? "unknown";
  const isSimMode         = mode === "simulation";
  const isConnected       = mt5?.connected === true;
  const isExternalWindows = mode === "external_windows" || mode === "hybrid";
  const isUnavail         = !isExternalWindows && (mode === "unavailable" || mode === "unknown");
  const notChecked        = mt5 == null || mt5.checked_at == null;

  const headerBadge = (() => {
    if (notChecked)                              return { label: "Not Checked",   cls: "bg-gray-500/10   text-gray-400   border-gray-500/20" };
    if (isExternalWindows && isConnected)        return { label: "Bridge Active", cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" };
    if (isExternalWindows)                       return { label: "External MT5",  cls: "bg-blue-500/10   text-blue-400   border-blue-500/20" };
    if (isSimMode)                               return { label: "Simulation",    cls: "bg-amber-500/10  text-amber-400  border-amber-500/20" };
    if (isConnected)                             return { label: "Connected",     cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" };
    return                                              { label: "Unavailable",   cls: "bg-red-500/10    text-red-400    border-red-500/20" };
  })();

  const usd = (v?: number | null) =>
    v == null ? "--" : new Intl.NumberFormat("en-US", {
      style: "currency", currency: mt5?.account?.currency ?? "USD", minimumFractionDigits: 2,
    }).format(v);

  // ── Stable "main panel" slot — always one of these states ─────────────────
  // Using a function to avoid multiple adjacent conditionals (causes insertBefore errors)
  const mainPanel = (() => {
    if (isExternalWindows && isConnected && mt5?.account) {
      // Bridge active with live account data from Windows bot
      return (
        <div className="rounded border border-emerald-500/20 bg-emerald-500/5 p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs text-emerald-400 font-semibold mb-1">
            <Wifi className="w-3.5 h-3.5" /> Bridge Local Activo — MT5 Windows conectado
          </div>
          <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-xs">
            <div>
              <div className="text-muted-foreground mb-0.5">Account</div>
              <div className="font-semibold text-gray-200">#{mt5.account.login}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Broker Server</div>
              <div className="font-semibold text-gray-200">{mt5.account.server}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Balance</div>
              <div className="font-semibold text-emerald-400">{usd(mt5.account.balance)}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Equity</div>
              <div className="font-semibold text-gray-200">{usd(mt5.account.equity)}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Leverage</div>
              <div className="font-semibold text-gray-200">1:{mt5.account.leverage}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Mode</div>
              <div className="font-semibold text-amber-400">{mt5.account.trade_mode}</div>
            </div>
          </div>
          {mt5.symbol_info != null && (
            <div className="pt-2 border-t border-emerald-500/20 text-xs text-muted-foreground flex items-center gap-1.5">
              <CheckCircle2 className="w-3 h-3 text-emerald-400" />
              XAUUSD: Bid {mt5.symbol_info.bid} · Ask {mt5.symbol_info.ask} · Spread {mt5.symbol_info.spread}
            </div>
          )}
          {mt5.response_ms != null && (
            <div className="text-[10px] text-muted-foreground/60">Response time: {mt5.response_ms} ms</div>
          )}
        </div>
      );
    }

    if (isExternalWindows) {
      // Hybrid mode waiting for Windows bot to sync
      return (
        <div className="rounded border border-blue-500/20 bg-blue-500/5 p-3 text-xs space-y-1.5">
          <div className="text-blue-400 font-semibold flex items-center gap-1.5">
            <Monitor className="w-3.5 h-3.5 shrink-0" /> Hybrid Connection — External MT5 (Windows)
          </div>
          <div className="text-gray-400 leading-relaxed">
            Este servidor corre en Linux. La conexión MT5 funciona desde tu máquina Windows local.
            El bot de Windows escribe su estado en{" "}
            <code className="text-blue-300/80 bg-blue-500/10 px-1 rounded">mt5_status.json</code>{" "}
            y el dashboard lo lee desde aquí.
          </div>
          <div className="text-blue-300/70 bg-blue-500/5 border border-blue-500/15 rounded px-2 py-1.5 leading-relaxed mt-1">
            ✅ Telegram activo &nbsp;·&nbsp; ✅ Dashboard activo &nbsp;·&nbsp; ✅ Config cargada
            &nbsp;·&nbsp; ⏳ Esperando datos del bot Windows
          </div>
          {mt5?.reason != null && (
            <div className="text-muted-foreground text-[10px] leading-relaxed opacity-70">{mt5.reason}</div>
          )}
        </div>
      );
    }

    if (!isExternalWindows && isConnected && mt5?.account) {
      // Direct MT5 connection (Windows native run)
      return (
        <div className="rounded border border-emerald-500/20 bg-emerald-500/5 p-3 space-y-2">
          <div className="flex items-center gap-1.5 text-xs text-emerald-400 font-semibold mb-1">
            <Wifi className="w-3.5 h-3.5" /> MT5 Connected Successfully
          </div>
          <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-xs">
            <div>
              <div className="text-muted-foreground mb-0.5">Account</div>
              <div className="font-semibold text-gray-200">#{mt5.account.login}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Broker Server</div>
              <div className="font-semibold text-gray-200">{mt5.account.server}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Balance</div>
              <div className="font-semibold text-emerald-400">{usd(mt5.account.balance)}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Equity</div>
              <div className="font-semibold text-gray-200">{usd(mt5.account.equity)}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Leverage</div>
              <div className="font-semibold text-gray-200">1:{mt5.account.leverage}</div>
            </div>
            <div>
              <div className="text-muted-foreground mb-0.5">Mode</div>
              <div className="font-semibold text-amber-400">{mt5.account.trade_mode}</div>
            </div>
          </div>
          {mt5.symbol_info != null && (
            <div className="pt-2 border-t border-emerald-500/20 text-xs text-muted-foreground flex items-center gap-1.5">
              <CheckCircle2 className="w-3 h-3 text-emerald-400" />
              XAUUSD: Bid {mt5.symbol_info.bid} · Ask {mt5.symbol_info.ask} · Spread {mt5.symbol_info.spread}
              {mt5.symbol_info.note != null && (
                <span className="text-amber-400/70 ml-1">({mt5.symbol_info.note})</span>
              )}
            </div>
          )}
          {mt5.response_ms != null && (
            <div className="text-[10px] text-muted-foreground/60">Response time: {mt5.response_ms} ms</div>
          )}
        </div>
      );
    }

    if (isSimMode) {
      return (
        <div className="rounded border border-amber-500/20 bg-amber-500/5 p-3 text-xs text-amber-400/90 space-y-1">
          <div className="font-semibold flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" /> Paper Trading Mode
          </div>
          <div className="opacity-80 leading-relaxed">{mt5?.reason}</div>
          {mt5?.detail != null && mt5.detail !== "" && (
            <div className="opacity-60 text-[10px] leading-relaxed">{mt5.detail}</div>
          )}
        </div>
      );
    }

    if (!notChecked && isUnavail) {
      return (
        <div className="rounded border border-red-500/20 bg-red-500/5 p-3 text-xs space-y-1.5">
          <div className="text-red-400 font-semibold flex items-center gap-1.5">
            <WifiOff className="w-3.5 h-3.5 shrink-0" /> MT5 Not Available
          </div>
          <div className="text-gray-400 leading-relaxed">{mt5?.reason}</div>
          {mt5?.limitation != null && mt5.limitation !== "" && (
            <div className="text-amber-400/80 bg-amber-500/5 border border-amber-500/20 rounded px-2 py-1.5 leading-relaxed mt-1">
              ℹ️ {mt5.limitation}
            </div>
          )}
          {mt5?.detail != null && mt5.detail !== "" && (
            <div className="text-red-400/60 text-[10px] font-mono break-all leading-relaxed">
              {mt5.detail.slice(0, 300)}
            </div>
          )}
        </div>
      );
    }

    if (notChecked) {
      return (
        <div className="text-xs text-muted-foreground bg-muted/30 rounded border border-border/30 px-3 py-2">
          MT5 diagnostics have not been run yet.
          Click <strong>Run Diagnostics</strong> to check connectivity.
        </div>
      );
    }

    return null;
  })();

  // Dynamic symbol name — use whatever the broker reported (e.g. "XAUUSDm")
  const detectedSymbol = mt5?.symbol_info?.name ?? mt5?.symbol_info?.description?.split(" ")[0] ?? "XAUUSD";

  // ── Stable "diagnostic rows" slot ─────────────────────────────────────────
  const rowsSection = isExternalWindows ? (
    <div>
      <Row label="Dashboard (Replit/Linux)" ok={true}  value="Running" />
      <Row label="Telegram Bot"             ok={true}  value="Active" />
      <Row label="Config Loaded"            ok={true}  value="OK" />
      <Row label="MT5 Bridge (Windows)"     ok={isConnected} value={isConnected ? "Synced" : "Waiting"} />
      <Row label="Account Data"             ok={mt5?.account_detected ?? false}
           value={mt5?.account != null ? `#${mt5.account.login}` : undefined} />
      <Row label={`${detectedSymbol} Symbol`} ok={mt5?.symbol_detected ?? false}
           value={mt5?.symbol_info != null ? `${mt5.symbol_info.bid} / ${mt5.symbol_info.ask}` : undefined} />
    </div>
  ) : (
    <div>
      <Row label="MT5 Package Available"    ok={mt5 != null ? mt5.available        : null} />
      <Row label="Terminal Initialized"     ok={mt5 != null ? mt5.initialized      : null} />
      <Row label="Broker Connected"         ok={mt5 != null ? mt5.connected        : null} />
      <Row label="Account Detected"         ok={mt5 != null ? mt5.account_detected : null}
           value={mt5?.account != null ? `#${mt5.account.login}` : undefined} />
      <Row label={`${detectedSymbol} Symbol`} ok={mt5 != null ? mt5.symbol_detected : null}
           value={mt5?.symbol_info != null ? `${mt5.symbol_info.bid} / ${mt5.symbol_info.ask}` : undefined} />
    </div>
  );

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-2 flex flex-row items-center justify-between">
        <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
          <Server className="w-3.5 h-3.5" /> MT5 Connection
        </CardTitle>
        <div className="flex items-center gap-2">
          {mt5 != null && (
            <Badge variant="outline" className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${headerBadge.cls}`}>
              {headerBadge.label}
            </Badge>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">

        {/* Diagnostic rows — always rendered, structure stable */}
        {rowsSection}

        {/* Main status panel — single conditional slot, no adjacent &&s */}
        {mainPanel}

        {/*
          Collapsible diagnostic steps — always rendered, shown via className.
          {mt5 != null && mt5.steps.length > 0 && <div>} as a conditional sibling
          in space-y-3 (between mainPanel and the footer) caused insertBefore
          when mt5 first loaded with steps.
        */}
        <div className={mt5 != null && mt5.steps.length > 0 ? "block" : "hidden"}>
          <button
            onClick={() => setShowSteps(s => !s)}
            className="flex items-center gap-1.5 text-[10px] text-muted-foreground hover:text-gray-300 transition-colors"
          >
            <ChevronDown className={`w-3 h-3 transition-transform duration-150 ${showSteps ? "rotate-180" : ""}`} />
            {showSteps ? "Hide" : "Show"} diagnostic steps ({mt5?.steps.length ?? 0})
          </button>
          <div
            className="mt-2 space-y-0 border border-border/30 rounded overflow-hidden"
            style={{ display: showSteps ? "block" : "none" }}
          >
            {mt5?.steps.map((step) => (
              <div
                key={step.name}
                className="flex items-start gap-2 px-2 py-1.5 text-[10px] font-mono border-b border-border/20 last:border-0 bg-background/40 hover:bg-white/[0.02]"
              >
                <span className={`w-2 h-2 rounded-full shrink-0 mt-1 ${step.ok ? "bg-emerald-400" : "bg-red-400"}`} />
                <div>
                  <span className="text-gray-400 font-semibold mr-1.5">{step.name}:</span>
                  <span className={step.ok ? "text-gray-300" : "text-red-300"}>{step.message}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex items-center justify-between pt-1 border-t border-border/20">
          <div className="text-[10px] text-muted-foreground/60">
            {mt5?.checked_at != null
              ? (() => { try { return `Last checked: ${format(new Date(mt5.checked_at), "HH:mm:ss 'UTC'")}`; } catch { return `Last checked: ${mt5.checked_at}`; } })()
              : mt5?.platform != null ? `Platform: ${mt5.platform}` : ""}
            {mt5?.response_ms != null && !isConnected ? ` · ${mt5.response_ms} ms` : ""}
          </div>
          <Button
            size="sm"
            variant="outline"
            className="text-xs gap-1.5 h-7"
            disabled={checking}
            onClick={handleCheck}
          >
            <RefreshCw className={`w-3 h-3 ${checking ? "animate-spin" : ""}`} />
            {checking ? "Checking…" : "Run Diagnostics"}
          </Button>
        </div>

        {/*
          Always rendered — shown via className.
          Conditional last child in space-y-3 caused insertBefore
          when the first MT5 check returned an error.
        */}
        <div className={error != null
          ? "text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded px-3 py-2"
          : "hidden"}>
          {error}
        </div>

      </CardContent>
    </Card>
  );
}
