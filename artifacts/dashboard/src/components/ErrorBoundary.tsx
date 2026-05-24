// ─────────────────────────────────────────────────────────────────────────────
// ErrorBoundary — safe-mode module wrapper.
//
// If a wrapped panel throws, ONLY that panel is disabled.
// The rest of the dashboard keeps running.
// Shows a "Re-enable" retry UI. Writes the disabled module name to the
// Zustand store so Dashboard can avoid loading it until the user retries.
// ─────────────────────────────────────────────────────────────────────────────

import React from "react";
import { useBotStore } from "@/store/botStore";

// ── localStorage corruption cleaner ──────────────────────────────────────────
// Called once at app boot. Clears any stale / corrupted UI state that could
// cause React reconciliation errors on the next load.

const STALE_STORAGE_KEYS = [
  "bot-dashboard-ui", "bot-panel-state", "bot-modal-state",
  "bot-filter-state", "bot-tab-state",
];

export function clearCorruptedStorage(): void {
  try {
    for (const key of STALE_STORAGE_KEYS) {
      localStorage.removeItem(key);
      sessionStorage.removeItem(key);
    }
    const toRemove: string[] = [];
    for (let i = 0; i < sessionStorage.length; i++) {
      const k = sessionStorage.key(i);
      if (k && (k.startsWith("react-") || k.startsWith("__react"))) toRemove.push(k);
    }
    toRemove.forEach(k => sessionStorage.removeItem(k));
    if (import.meta.env.DEV) console.debug("[Boot] corrupted UI storage cleared");
  } catch { /* storage blocked in private mode — non-fatal */ }
}

// ── Types ─────────────────────────────────────────────────────────────────────

interface Props {
  children:  React.ReactNode;
  label:     string;
  fallback?: React.ReactNode;
}

interface State {
  hasError:   boolean;
  error:      Error | null;
  retryCount: number;
}

// ── ErrorBoundary ─────────────────────────────────────────────────────────────

export default class ErrorBoundary extends React.Component<Props, State> {
  state: State = { hasError: false, error: null, retryCount: 0 };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error };
  }

  override componentDidCatch(error: Error, info: React.ErrorInfo): void {
    // Disable this module in the store so Dashboard can gate it
    try { useBotStore.getState()._disableModule(this.props.label); } catch { /* ok */ }

    if (import.meta.env.DEV) {
      console.error(`[ErrorBoundary:${this.props.label}] caught`, error, info.componentStack);
    } else {
      console.error(`[ErrorBoundary:${this.props.label}]`, error.message);
    }
  }

  handleRetry = () => {
    try { useBotStore.getState()._enableModule(this.props.label); } catch { /* ok */ }
    this.setState(s => ({
      hasError: false, error: null,
      retryCount: s.retryCount + 1,
    }));
    if (import.meta.env.DEV)
      console.debug(`[ErrorBoundary:${this.props.label}] retry #${this.state.retryCount + 1}`);
  };

  override render(): React.ReactNode {
    if (!this.state.hasError) return this.props.children;
    if (this.props.fallback)  return this.props.fallback;

    const { error, retryCount } = this.state;
    const { label } = this.props;

    return (
      <div className="rounded-md border border-red-500/20 bg-red-500/5 p-4 text-xs font-mono">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="text-red-400 font-bold text-sm mb-0.5">
              ⚡ Module Crashed: {label}
            </div>
            <div className="text-red-300/70 break-all">
              {error?.message ?? "Unknown error"}
            </div>
          </div>
          <button
            onClick={this.handleRetry}
            className="shrink-0 text-[10px] uppercase tracking-wider px-2 py-1 rounded border border-red-500/30 text-red-400 hover:bg-red-500/10 transition-colors"
          >
            Re-enable{retryCount > 0 ? ` (${retryCount})` : ""}
          </button>
        </div>
      </div>
    );
  }
}
