import { useMemo } from "react";
import {
  Play, Square, Pause, ShieldAlert, Send,
  Settings, Wrench, AlertTriangle, Radio,
  Clock,
} from "lucide-react";
import {
  Card, CardContent, CardHeader, CardTitle,
} from "@/components/ui/card";
import type { ActivityEvent } from "@/hooks/use-bot-data";

const EVENT_META: Record<string, {
  icon: React.ElementType;
  colour: string;
  dot: string;
}> = {
  bot_start:      { icon: Play,         colour: "text-emerald-400", dot: "bg-emerald-500" },
  bot_stop:       { icon: Square,       colour: "text-gray-400",    dot: "bg-gray-500"    },
  bot_pause:      { icon: Pause,        colour: "text-amber-400",   dot: "bg-amber-500"   },
  bot_resume:     { icon: Play,         colour: "text-blue-400",    dot: "bg-blue-500"    },
  emergency_stop: { icon: ShieldAlert,  colour: "text-red-400",     dot: "bg-red-500"     },
  telegram_test:  { icon: Send,         colour: "text-blue-400",    dot: "bg-blue-500"    },
  config_saved:   { icon: Settings,     colour: "text-blue-400",    dot: "bg-blue-500"    },
  env_repair:     { icon: Wrench,       colour: "text-amber-400",   dot: "bg-amber-500"   },
  bot_crash:      { icon: AlertTriangle,colour: "text-red-400",     dot: "bg-red-500"     },
  default:        { icon: Radio,        colour: "text-gray-400",    dot: "bg-gray-600"    },
};

function relativeTime(iso: string): string {
  const diff = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (diff < 5)  return "just now";
  if (diff < 60) return `${diff}s ago`;
  const m = Math.floor(diff / 60);
  if (m < 60)    return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24)    return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

const BORDER: Record<string, string> = {
  success: "border-l-emerald-500/60",
  info:    "border-l-blue-500/40",
  warning: "border-l-amber-500/60",
  error:   "border-l-red-500/60",
};

interface Props {
  events: ActivityEvent[] | null;
}

export default function ActivityTimeline({ events }: Props) {
  const items = useMemo(() => events ?? [], [events]);

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-3 flex flex-row items-center justify-between">
        <CardTitle className="text-xs font-semibold tracking-widest text-muted-foreground uppercase flex items-center gap-2">
          <Clock className="w-3.5 h-3.5" />
          Activity Log
        </CardTitle>
        {items.length > 0 && (
          <span className="text-[10px] text-muted-foreground">
            {items.length} event{items.length !== 1 ? "s" : ""}
          </span>
        )}
      </CardHeader>

      <CardContent className="pt-0">
        {items.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-8 text-center gap-2">
            <Radio className="w-8 h-8 text-muted-foreground/30" />
            <p className="text-xs text-muted-foreground">No activity yet</p>
            <p className="text-[10px] text-muted-foreground/60">
              Events appear here when you start the bot, send commands, or change settings.
            </p>
          </div>
        ) : (
          <div className="relative max-h-72 overflow-y-auto pr-1 space-y-0
                          scrollbar-thin scrollbar-thumb-border scrollbar-track-transparent">
            <div className="absolute left-[18px] top-2 bottom-2 w-px bg-border/40 pointer-events-none" />

            {items.map((ev, i) => {
              const meta = EVENT_META[ev.type] ?? EVENT_META.default;
              const Icon = meta.icon;
              const border = BORDER[ev.severity] ?? BORDER.info;

              return (
                <div
                  key={ev.id}
                  className={`relative flex gap-3 pl-1 pr-2 py-2.5 rounded-r-md
                              border-l-2 ${border}
                              ${i !== items.length - 1 ? "mb-1" : ""}`}
                >
                  <div className={`flex-shrink-0 w-8 h-8 rounded-full
                                  bg-card border border-border/60
                                  flex items-center justify-center z-10`}>
                    <Icon className={`w-3.5 h-3.5 ${meta.colour}`} />
                  </div>

                  <div className="flex-1 min-w-0 pt-0.5">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-medium text-foreground leading-tight">
                        {ev.label}
                      </p>
                      <span className="flex-shrink-0 text-[10px] text-muted-foreground/70 tabular-nums">
                        {relativeTime(ev.ts)}
                      </span>
                    </div>
                    {ev.detail && (
                      <p className="text-[11px] text-muted-foreground mt-0.5 leading-snug">
                        {ev.detail}
                      </p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
