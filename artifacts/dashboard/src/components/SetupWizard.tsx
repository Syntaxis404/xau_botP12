import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { CheckCircle2, AlertTriangle, Settings2, Send, Eye, EyeOff, ExternalLink } from "lucide-react";
import type { SetupStatus, SetupSavePayload } from "@/hooks/use-bot-data";

interface SetupWizardProps {
  setup:      SetupStatus | null;
  onSave:     (payload: SetupSavePayload) => Promise<{ success: boolean; message?: string; error?: string }>;
  onValidate: () => Promise<{ success: boolean; telegram_ok?: boolean; error?: string }>;
}

type SourceBadgeProps = { source: "env" | "saved" | "fallback" | "missing" | string };
const SourceBadge = ({ source }: SourceBadgeProps) => {
  const cfg: Record<string, { label: string; cls: string }> = {
    env:      { label: "Replit Secret", cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
    saved:    { label: "Saved",         cls: "bg-blue-500/10    text-blue-400    border-blue-500/20"    },
    fallback: { label: "Fallback",      cls: "bg-amber-500/10   text-amber-400   border-amber-500/20"   },
    missing:  { label: "Missing",       cls: "bg-red-500/10     text-red-400     border-red-500/20"      },
  };
  const { label, cls } = cfg[source] ?? cfg.missing;
  return (
    <Badge variant="outline" className={`rounded-sm text-[9px] uppercase px-1 py-0 ${cls}`}>
      {label}
    </Badge>
  );
};

const CredRow = ({ label, source, masked }: { label: string; source: string; masked: string | null }) => (
  <div className="flex items-center justify-between text-xs py-1.5 border-b border-border/20 last:border-0">
    <span className={`${source === "missing" ? "text-red-400" : "text-gray-300"}`}>{label}</span>
    <div className="flex items-center gap-2">
      {masked && <span className="font-mono text-[10px] text-muted-foreground">{masked}</span>}
      <SourceBadge source={source} />
    </div>
  </div>
);

export default function SetupWizard({ setup, onSave, onValidate }: SetupWizardProps) {
  const [open, setOpen]             = useState(false);
  const [saving, setSaving]         = useState(false);
  const [validating, setValidating] = useState(false);
  const [result, setResult]         = useState<{ text: string; ok: boolean } | null>(null);
  const [showPass, setShowPass]     = useState(false);

  const [form, setForm] = useState<SetupSavePayload>({
    telegram_token: "", chat_id: "", mt5_login: "", mt5_password: "", mt5_server: "",
  });

  const missing = setup?.missing_critical ?? [];
  const overall = setup?.overall ?? "empty";
  const hasWarning = missing.length > 0;

  const handleSave = async () => {
    setSaving(true);
    setResult(null);
    const r = await onSave(form);
    setSaving(false);
    setResult({ text: r.message ?? r.error ?? (r.success ? "Saved." : "Failed."), ok: r.success });
  };

  const handleValidate = async () => {
    setValidating(true);
    setResult(null);
    const r = await onValidate();
    setValidating(false);
    if (r.telegram_ok) {
      setResult({ text: "✓ Telegram connected — test message sent!", ok: true });
    } else {
      setResult({ text: r.error ?? "Telegram validation failed.", ok: false });
    }
  };

  const field = (
    id: keyof SetupSavePayload,
    label: string,
    placeholder: string,
    opts?: { type?: string; hint?: string }
  ) => (
    <div className="space-y-1">
      <label className="text-xs text-muted-foreground font-medium">{label}</label>
      <div className="relative">
        <input
          type={opts?.type === "password" && !showPass ? "password" : "text"}
          value={form[id] ?? ""}
          onChange={e => setForm(f => ({ ...f, [id]: e.target.value }))}
          placeholder={placeholder}
          className="w-full bg-background border border-border/60 rounded px-3 py-1.5 text-xs font-mono text-gray-300 placeholder:text-muted-foreground/50 focus:outline-none focus:ring-1 focus:ring-primary/40 pr-8"
        />
        {opts?.type === "password" && (
          <button
            type="button"
            onClick={() => setShowPass(s => !s)}
            className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-gray-300"
          >
            {showPass ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
          </button>
        )}
      </div>
      {opts?.hint && <p className="text-[10px] text-muted-foreground/70 leading-relaxed">{opts.hint}</p>}
    </div>
  );

  return (
    <>
      <Card className={`border-border/50 shadow-none ${hasWarning ? "bg-amber-500/5 border-amber-500/20" : "bg-card/50"}`}>
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest flex items-center gap-2">
            <Settings2 className="w-3.5 h-3.5" /> Configuration
          </CardTitle>
          <div className="flex items-center gap-2">
            {setup ? (
              <Badge
                variant="outline"
                className={`rounded-sm text-[10px] uppercase px-1.5 py-0 ${
                  overall === "complete" ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" :
                  overall === "partial"  ? "bg-amber-500/10  text-amber-400  border-amber-500/20"    :
                                          "bg-red-500/10     text-red-400    border-red-500/20"
                }`}
              >
                {overall === "complete" ? "All Set" : overall === "partial" ? "Partial" : "Setup Needed"}
              </Badge>
            ) : null}
          </div>
        </CardHeader>

        <CardContent>
          {setup ? (
            <div className="space-y-3">
              {hasWarning && (
                <div className="flex items-start gap-2 text-xs text-amber-400 bg-amber-500/8 border border-amber-500/20 rounded px-3 py-2">
                  <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                  <div>
                    <div className="font-semibold mb-0.5">Missing credentials</div>
                    <div className="opacity-80 leading-relaxed">
                      {missing.map(k => <code key={k} className="font-mono text-[10px] mr-1">{k}</code>)}
                      — the bot can't send Telegram alerts without these.
                      Click <strong>Open Setup</strong> to add them.
                    </div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-8">
                <div>
                  <div className="text-[10px] text-muted-foreground uppercase tracking-wider mb-1">Telegram</div>
                  <CredRow label="Bot Token" source={setup.telegram.token.source}   masked={setup.telegram.token.masked}   />
                  <CredRow label="Chat ID"   source={setup.telegram.chat_id.source} masked={setup.telegram.chat_id.masked} />
                </div>
                <div className="mt-3 sm:mt-0">
                  <div className="text-[10px] text-muted-foreground uppercase tracking-wider mb-1">MT5 Demo Account</div>
                  <CredRow label="Login"    source={setup.mt5.login.source}    masked={setup.mt5.login.masked}    />
                  <CredRow label="Password" source={setup.mt5.password.source} masked={setup.mt5.password.masked} />
                  <CredRow label="Server"   source={setup.mt5.server.source}   masked={setup.mt5.server.masked}   />
                </div>
              </div>

              <div className="flex items-center gap-2 pt-1 border-t border-border/20">
                <Button
                  size="sm"
                  variant="outline"
                  className="text-xs gap-1.5 h-7"
                  onClick={() => { setOpen(true); setResult(null); }}
                >
                  <Settings2 className="w-3 h-3" />
                  {hasWarning ? "Open Setup" : "Edit Credentials"}
                </Button>
                {/*
                  Always rendered — shown via className.
                  Conditional second button after the Edit button caused insertBefore
                  when hasWarning changed (e.g., after credentials were saved).
                */}
                <Button
                  size="sm"
                  variant="outline"
                  className={`text-xs gap-1.5 h-7 text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10 ${!hasWarning ? "" : "hidden"}`}
                  disabled={validating}
                  onClick={handleValidate}
                >
                  <Send className="w-3 h-3" />
                  {validating ? "Testing…" : "Test Telegram"}
                </Button>
              </div>

              <div className="flex flex-wrap items-center gap-3 text-[10px] text-muted-foreground/60 pt-1">
                <span className="flex items-center gap-1"><span className="inline-block w-1.5 h-1.5 rounded-full bg-emerald-500" /> Replit Secret (most secure)</span>
                <span className="flex items-center gap-1"><span className="inline-block w-1.5 h-1.5 rounded-full bg-blue-400"  /> Saved by wizard</span>
                <span className="flex items-center gap-1"><span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-400" /> Hardcoded fallback</span>
              </div>
            </div>
          ) : (
            <div className="text-xs text-muted-foreground animate-pulse">Loading configuration status…</div>
          )}
        </CardContent>
      </Card>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-base">
              <Settings2 className="w-4 h-4" /> Bot Configuration Setup
            </DialogTitle>
            <DialogDescription className="text-sm text-muted-foreground pt-1 space-y-1">
              <p>
                Enter your credentials below. They'll be saved to a local file and loaded automatically
                every time the bot starts — even if you move this project to a new Replit account.
              </p>
              <p className="text-[11px] text-amber-400/80">
                For maximum security, add credentials as Replit Secrets instead — they take priority over saved values.
              </p>
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-5 py-2">
            <div>
              <div className="flex items-center gap-2 mb-3">
                <div className="text-xs font-semibold text-gray-200 uppercase tracking-wider">Telegram Alerts</div>
                <a
                  href="https://t.me/BotFather"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[10px] text-muted-foreground hover:text-primary flex items-center gap-0.5"
                >
                  <ExternalLink className="w-2.5 h-2.5" /> Get token from @BotFather
                </a>
              </div>
              <div className="space-y-3">
                {field("telegram_token", "Bot Token", "110201543:AAHdqTcvCH1vGWJxfSeofSz...", {
                  hint: "Get this from @BotFather on Telegram. Looks like: 123456789:ABCdef..."
                })}
                {field("chat_id", "Chat ID", "123456789", {
                  hint: "Your Telegram user/group ID. Find it at api.telegram.org/bot<TOKEN>/getUpdates after sending any message to your bot."
                })}
              </div>
            </div>

            <div>
              <div className="text-xs font-semibold text-gray-200 uppercase tracking-wider mb-3">
                MT5 Demo Account <span className="text-muted-foreground font-normal normal-case">(optional — only needed for live MT5 execution)</span>
              </div>
              <div className="space-y-3">
                {field("mt5_login", "Account Number", "12345678", {
                  hint: "Your MetaTrader 5 demo account login number. Leave blank to run in simulation-only mode."
                })}
                {field("mt5_password", "Password", "••••••••", {
                  type: "password",
                  hint: "Your MT5 account password."
                })}
                {field("mt5_server", "Broker Server", "MetaQuotes-Demo", {
                  hint: "The server name shown in MT5 at login, e.g. 'MetaQuotes-Demo' or 'ICMarkets-Demo02'."
                })}
              </div>
            </div>
          </div>

          {result && (
            <div className={`text-xs rounded px-3 py-2 flex items-center gap-2 ${
              result.ok
                ? "text-emerald-400 bg-emerald-500/10 border border-emerald-500/20"
                : "text-red-400    bg-red-500/10    border border-red-500/20"
            }`}>
              {result.ok
                ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
              {result.text}
            </div>
          )}

          <DialogFooter className="gap-2 flex-wrap">
            <Button variant="outline" size="sm" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="gap-1.5 text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10"
              disabled={validating}
              onClick={handleValidate}
            >
              <Send className="w-3.5 h-3.5" />
              {validating ? "Testing…" : "Test Telegram"}
            </Button>
            <Button
              size="sm"
              disabled={saving}
              onClick={handleSave}
              className="gap-1.5"
            >
              {saving ? "Saving…" : "Save Credentials"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
