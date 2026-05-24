import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { CheckCircle2, AlertTriangle, XCircle, Package, RefreshCcw } from "lucide-react";
import type { EnvHealth as EnvHealthData } from "@/hooks/use-bot-data";

interface Props {
  envHealth: EnvHealthData | null;
}

function statusColors(status: string) {
  switch (status) {
    case "healthy":  return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
    case "repaired": return "bg-blue-500/10   text-blue-400   border-blue-500/20";
    case "checking": return "bg-amber-500/10  text-amber-400  border-amber-500/20";
    case "failed":   return "bg-red-500/10    text-red-400    border-red-500/20";
    default:         return "bg-gray-500/10   text-gray-400   border-gray-500/20";
  }
}

function statusIcon(status: string) {
  switch (status) {
    case "healthy":  return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />;
    case "repaired": return <RefreshCcw   className="w-3.5 h-3.5 text-blue-400" />;
    case "checking": return <RefreshCcw   className="w-3.5 h-3.5 text-amber-400 animate-spin" />;
    case "failed":   return <XCircle      className="w-3.5 h-3.5 text-red-400" />;
    default:         return <AlertTriangle className="w-3.5 h-3.5 text-gray-400" />;
  }
}

export default function EnvHealth({ envHealth }: Props) {
  const status = envHealth?.status ?? "unknown";
  const repairedPkgs = envHealth?.packages.filter(p => p.installed_this_session) ?? [];
  const failedPkgs   = envHealth?.packages.filter(p => !p.available && p.critical) ?? [];

  return (
    <Card className="border-border/50 bg-card/50 shadow-none">
      <CardHeader className="pb-2 flex flex-row items-center justify-between">
        <div className="flex items-center gap-2">
          <Package className="w-3.5 h-3.5 text-muted-foreground" />
          <CardTitle className="text-xs text-muted-foreground uppercase tracking-widest">
            Python Environment
          </CardTitle>
        </div>
        {/*
          Always rendered — shown via className.
          {envHealth && <Badge>} as a conditional sibling in the CardHeader flex
          caused insertBefore when envHealth first loaded.
        */}
        <Badge variant="outline" className={`text-[10px] rounded-sm px-1.5 py-0 ${statusColors(status)} ${envHealth ? "" : "hidden"}`}>
          {status.toUpperCase()}
        </Badge>
      </CardHeader>

      <CardContent>
        {!envHealth ? (
          <Skeleton className="h-24 w-full" />
        ) : (
          <div className="space-y-3">

            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              {statusIcon(status)}
              <span>
                {status === "healthy"  && "All packages available"}
                {status === "repaired" && `${repairedPkgs.length} package(s) auto-installed`}
                {status === "checking" && "Checking environment…"}
                {status === "failed"   && `${failedPkgs.length} critical package(s) missing`}
                {status === "unknown"  && "Run the bot to check environment"}
              </span>
              {envHealth.python_version && (
                <span className="ml-auto opacity-60">Python {envHealth.python_version}</span>
              )}
            </div>

            {/*
              All four sections always rendered — shown via className.
              Four adjacent {cond && <div>} siblings in space-y-3 caused
              insertBefore whenever any of these data arrays first became non-empty.
            */}
            <div className={envHealth.packages.length > 0 ? "grid grid-cols-2 sm:grid-cols-3 gap-1.5" : "hidden"}>
              {envHealth.packages.map(pkg => (
                <div
                  key={pkg.name}
                  className={`flex items-center gap-1.5 px-2 py-1.5 rounded text-[11px] border ${
                    pkg.available
                      ? pkg.installed_this_session
                        ? "border-blue-500/20 bg-blue-500/5 text-blue-300"
                        : "border-border/40 bg-background/40 text-gray-300"
                      : pkg.critical
                        ? "border-red-500/20 bg-red-500/5 text-red-400"
                        : "border-border/30 bg-background/20 text-gray-500"
                  }`}
                >
                  {pkg.available ? (
                    <CheckCircle2 className={`w-3 h-3 shrink-0 ${pkg.installed_this_session ? "text-blue-400" : "text-emerald-500/70"}`} />
                  ) : (
                    <XCircle className={`w-3 h-3 shrink-0 ${pkg.critical ? "text-red-400" : "text-gray-600"}`} />
                  )}
                  <span className="font-mono truncate">{pkg.name}</span>
                  {/* stable last slot: "NEW" | "opt" | empty — computed, not conditional siblings */}
                  <span className={`ml-auto text-[9px] shrink-0 ${
                    pkg.installed_this_session ? "text-blue-400"
                    : !pkg.available && !pkg.critical ? "text-gray-600"
                    : "hidden"
                  }`}>
                    {pkg.installed_this_session ? "NEW" : "opt"}
                  </span>
                </div>
              ))}
            </div>

            <div className={envHealth.repair_log.length > 0 ? "border-t border-border/30 pt-2 space-y-0.5" : "hidden"}>
              <div className="text-[10px] text-muted-foreground uppercase tracking-wider mb-1.5">Repair Log</div>
              <div className="max-h-[80px] overflow-y-auto space-y-0.5">
                {envHealth.repair_log.map((entry, i) => (
                  <div key={i} className={`text-[11px] font-mono px-1 ${
                    entry.startsWith("Installed") ? "text-blue-400"
                    : entry.startsWith("Install failed") ? "text-red-400"
                    : "text-muted-foreground"
                  }`}>
                    {entry}
                  </div>
                ))}
              </div>
            </div>

            <div className={failedPkgs.length > 0
              ? "flex items-start gap-2 p-2.5 bg-red-500/10 border border-red-500/20 rounded text-xs"
              : "hidden"}>
              <AlertTriangle className="w-3.5 h-3.5 text-red-400 mt-0.5 shrink-0" />
              <div>
                <div className="text-red-400 font-bold mb-0.5">Critical packages unavailable</div>
                <div className="text-red-300/80">
                  {failedPkgs.map(p => p.name).join(", ")} — the bot may not start correctly.
                  Run <code className="font-mono">pip install -r python-app/requirements.txt</code> manually.
                </div>
              </div>
            </div>

            <div className={envHealth.checked_at ? "text-[10px] text-muted-foreground/50 pt-0.5" : "hidden"}>
              Last checked: {envHealth.checked_at}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
