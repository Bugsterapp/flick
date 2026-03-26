"use client";

import { memo, useState, useEffect, useRef, useCallback } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Globe, Loader2, Terminal, Wifi } from "lucide-react";
import { eventAnalysis } from "@/lib/api";

function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "--:--:--";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function formatDurationMs(ms: number | null | undefined): string {
  if (ms == null) return "-";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function formatTime(epochMs: number): string {
  return new Date(epochMs).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

const LEVEL_STYLES: Record<string, string> = {
  error: "text-red-600 bg-red-50 border-red-200",
  warn: "text-yellow-700 bg-yellow-50 border-yellow-200",
  info: "text-blue-600 bg-blue-50 border-blue-200",
  log: "text-dark-600/70 bg-dark-100/50 border-dark-200/50",
};

function statusColor(status: number | null | undefined): string {
  if (!status) return "text-dark-600/50";
  if (status >= 500) return "text-red-600";
  if (status >= 400) return "text-yellow-700";
  return "text-green-600";
}

interface ConsoleEntry {
  timestamp: number;
  level: string;
  message: string;
  trace?: string | null;
}

interface NetworkRequest {
  timestamp: number;
  url: string;
  method: string;
  status?: number | null;
  duration_ms?: number | null;
  request_size?: number | null;
  response_size?: number | null;
}

function ConsoleLogsList({ entries }: { entries: ConsoleEntry[] }) {
  const [expandedTrace, setExpandedTrace] = useState<number | null>(null);

  if (!entries.length) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Terminal className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No console logs captured</p>
      </div>
    );
  }

  return (
    <div className="max-h-80 overflow-y-auto space-y-1">
      {entries.map((entry, i) => {
        const styles = LEVEL_STYLES[entry.level] || LEVEL_STYLES.log;
        const hasTrace = !!entry.trace;
        return (
          <div key={i} className={`rounded border px-3 py-2 text-xs font-mono ${styles}`}>
            <div className="flex items-start gap-2">
              <span className="text-[10px] opacity-60 shrink-0 pt-0.5">
                {formatTime(entry.timestamp)}
              </span>
              <span className="uppercase text-[10px] font-bold shrink-0 pt-0.5">
                {entry.level}
              </span>
              <span className="break-all flex-1">{entry.message}</span>
              {hasTrace && (
                <button
                  onClick={() => setExpandedTrace(expandedTrace === i ? null : i)}
                  className="shrink-0 opacity-60 hover:opacity-100"
                >
                  {expandedTrace === i ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                </button>
              )}
            </div>
            {hasTrace && expandedTrace === i && (
              <pre className="mt-2 text-[10px] opacity-70 whitespace-pre-wrap break-all border-t border-current/10 pt-2">
                {typeof entry.trace === "string" ? entry.trace : JSON.stringify(entry.trace, null, 2)}
              </pre>
            )}
          </div>
        );
      })}
    </div>
  );
}

function NetworkRequestsList({ requests }: { requests: NetworkRequest[] }) {
  if (!requests.length) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Wifi className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No network requests captured</p>
      </div>
    );
  }

  return (
    <div className="max-h-80 overflow-y-auto">
      <table className="w-full text-xs font-mono table-fixed">
        <thead>
          <tr className="text-left text-[10px] text-dark-600/50 uppercase tracking-wider border-b border-dark-900/10">
            <th className="py-1.5 pr-2 w-16">Time</th>
            <th className="py-1.5 pr-2 w-16">Method</th>
            <th className="py-1.5 pr-2">URL</th>
            <th className="py-1.5 pr-2 text-right">Status</th>
            <th className="py-1.5 text-right">Duration</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((req, i) => (
            <tr key={i} className="border-b border-dark-900/5 hover:bg-white/50">
              <td className="py-1.5 pr-2 text-dark-600/50 whitespace-nowrap">
                {formatTime(req.timestamp)}
              </td>
              <td className="py-1.5 pr-2">
                <span className="px-1.5 py-0.5 rounded bg-dark-100/50 text-dark-600/80 text-[10px] font-bold">
                  {req.method}
                </span>
              </td>
              <td className="py-1.5 pr-2 truncate max-w-[300px]" title={req.url}>
                {req.url}
              </td>
              <td className={`py-1.5 pr-2 text-right font-bold ${statusColor(req.status)}`}>
                {req.status ?? "-"}
              </td>
              <td className="py-1.5 text-right text-dark-600/60">
                {formatDurationMs(req.duration_ms)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FetchingPlaceholder() {
  return (
    <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
      <Loader2 className="h-5 w-5 mb-2 animate-spin" />
      <p className="text-xs font-mono">Fetching from PostHog recording...</p>
    </div>
  );
}

interface ContextTabsProps {
  summary: any;
  meta: any;
  projectId?: string;
  sessionId?: string;
}

export const ContextTabs = memo(function ContextTabs({ summary, meta, projectId, sessionId }: ContextTabsProps) {
  const [contextTab, setContextTab] = useState<"session" | "console" | "network">("session");
  const queryClient = useQueryClient();
  const fetchAttempted = useRef(false);

  const [localConsole, setLocalConsole] = useState<ConsoleEntry[]>(meta.console_logs || []);
  const [localNetwork, setLocalNetwork] = useState<NetworkRequest[]>(meta.network_requests || []);

  useEffect(() => {
    setLocalConsole(meta.console_logs || []);
    setLocalNetwork(meta.network_requests || []);
    fetchAttempted.current = false;
  }, [sessionId]);

  const isEmpty = localConsole.length === 0 && localNetwork.length === 0;
  const canFetch = !!projectId && !!sessionId && isEmpty && !fetchAttempted.current;

  const fetchContext = useMutation({
    mutationFn: () => eventAnalysis.fetchSessionContext(projectId!, sessionId!),
    onSuccess: (data: any) => {
      const newMeta = data?.session_metadata || {};
      setLocalConsole(newMeta.console_logs || []);
      setLocalNetwork(newMeta.network_requests || []);
      queryClient.invalidateQueries({ queryKey: ["session-summary", projectId, sessionId] });
    },
  });

  const triggerFetch = useCallback(() => {
    if (canFetch && !fetchContext.isPending) {
      fetchAttempted.current = true;
      fetchContext.mutate();
    }
  }, [canFetch, fetchContext]);

  useEffect(() => {
    if (canFetch) {
      triggerFetch();
    }
  }, [canFetch, triggerFetch]);

  const consoleLogs = localConsole;
  const networkRequests = localNetwork;

  const tabs = [
    { id: "session" as const, label: "Session", icon: Globe, count: 0 },
    { id: "console" as const, label: "Console", icon: Terminal, count: consoleLogs.length },
    { id: "network" as const, label: "Network", icon: Wifi, count: networkRequests.length },
  ];

  return (
    <div className="border-t border-dark-900/10">
      <div className="flex items-center border-b border-dark-900/10 bg-[#FAFAFA]">
        {tabs.map((tab) => {
          const active = contextTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setContextTab(tab.id)}
              className={`flex items-center justify-center gap-1.5 px-4 py-2.5 text-xs font-mono font-medium uppercase tracking-wider transition-colors border-b-2 ${
                active
                  ? "border-dark-900 text-dark-900 bg-white"
                  : "border-transparent text-dark-600/60 hover:text-dark-900 hover:bg-white/50"
              }`}
            >
              <tab.icon className="w-3.5 h-3.5" />
              {tab.label}
              {tab.count > 0 && (
                <span className="ml-1 px-1.5 py-0.5 rounded-full bg-dark-900/10 text-[10px] leading-none">
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="bg-[#FAFAFA] p-5">
        {contextTab === "session" && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 text-sm">
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Time
              </span>
              <span className="font-medium text-dark-900">
                {summary.created_at
                  ? new Date(summary.created_at).toLocaleString()
                  : "-"}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Duration
              </span>
              <span className="font-medium text-dark-900 font-mono">
                {formatDuration(meta.duration)}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                User
              </span>
              <span className="font-medium text-dark-900 truncate block" title={meta.distinct_id}>
                {meta.person_display || meta.distinct_id || "Anonymous"}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Start URL
              </span>
              <span className="font-medium text-dark-900 truncate block text-xs" title={meta.start_url}>
                {meta.start_url || "-"}
              </span>
            </div>
          </div>
        )}

        {contextTab === "console" && (
          fetchContext.isPending ? <FetchingPlaceholder /> : <ConsoleLogsList entries={consoleLogs} />
        )}

        {contextTab === "network" && (
          fetchContext.isPending ? <FetchingPlaceholder /> : <NetworkRequestsList requests={networkRequests} />
        )}
      </div>
    </div>
  );
});
