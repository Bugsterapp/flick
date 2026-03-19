"use client";

import { useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { auditLogs as auditLogsApi, analysis as analysisApi } from "@/lib/api";
import {
  Filter,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Copy,
  Check,
  AlertCircle,
} from "lucide-react";

const STATUSES = ["success", "failed", "skipped", "skipped_duplicate"];
const PAGE_SIZE = 50;

function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    success: "bg-green-100 text-green-700",
    failed: "bg-red-100 text-red-700",
    skipped: "bg-gray-100 text-dark-600",
    skipped_duplicate: "bg-gray-100 text-dark-600",
  };
  const labels: Record<string, string> = {
    success: "Success",
    failed: "Failed",
    skipped: "Skipped",
    skipped_duplicate: "Duplicate",
  };
  return (
    <span className={`text-[10px] font-mono font-medium px-2 py-0.5 rounded-md uppercase tracking-wider whitespace-nowrap ${styles[status] || "bg-gray-100 text-dark-600"}`}>
      {labels[status] || status}
    </span>
  );
}

function DetectionBadge({ source }: { source: string | null }) {
  if (!source || source === "skipped") return <span className="text-dark-600/40 text-xs font-mono">-</span>;
  const styles: Record<string, string> = {
    heuristic: "bg-sky-100 text-sky-700",
    llm: "bg-purple-100 text-purple-700",
    none: "bg-gray-100 text-dark-600",
  };
  return (
    <span className={`text-[10px] font-mono font-medium px-2 py-0.5 rounded-md uppercase tracking-wider whitespace-nowrap ${styles[source] || "bg-gray-100 text-dark-600"}`}>
      {source}
    </span>
  );
}

function CopyableSessionId({ sessionId }: { sessionId: string }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = () => {
    navigator.clipboard.writeText(sessionId);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <button onClick={handleCopy} className="flex items-center gap-1 group text-left" title={sessionId}>
      <span className="font-mono text-xs text-dark-900 truncate max-w-[140px]">{sessionId}</span>
      {copied ? (
        <Check className="h-3 w-3 text-green-500 shrink-0" />
      ) : (
        <Copy className="h-3 w-3 text-dark-600/30 opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
      )}
    </button>
  );
}

function formatDuration(ms: number | null): string {
  if (ms === null || ms === undefined) return "-";
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatDate(iso: string | null): string {
  if (!iso) return "-";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "-";
  }
}

function formatSessionDuration(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return "-";
  const s = Math.round(Number(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}m ${rem}s`;
}

export default function AuditLogsPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();

  if (!isAdmin) return null;
  const [statusFilter, setStatusFilter] = useState("");
  const [runFilter, setRunFilter] = useState("");
  const [sessionIdFilter, setSessionIdFilter] = useState("");
  const [page, setPage] = useState(0);
  const [expandedError, setExpandedError] = useState<string | null>(null);

  const params: Record<string, string> = {
    limit: String(PAGE_SIZE),
    offset: String(page * PAGE_SIZE),
  };
  if (statusFilter) params.status = statusFilter;
  if (runFilter) params.run_id = runFilter;
  if (sessionIdFilter) params.session_id = sessionIdFilter;

  const { data: logs = [], isLoading, isFetching } = useQuery({
    queryKey: ["audit-logs", project?.id, params],
    queryFn: () => auditLogsApi.list(project.id, params),
    enabled: !!project?.id,
    placeholderData: keepPreviousData,
  });

  const { data: stats } = useQuery({
    queryKey: ["audit-logs-stats", project?.id],
    queryFn: () => auditLogsApi.stats(project.id),
    enabled: !!project?.id,
  });

  const { data: runs = [] } = useQuery({
    queryKey: ["analysis-runs", project?.id],
    queryFn: () => analysisApi.runs(project.id),
    enabled: !!project?.id,
  });

  const successRate = stats && stats.total > 0 ? Math.round((stats.success / stats.total) * 100) : 0;

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {/* Header */}
      <div className="shrink-0 px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Audit Logs</h1>
        <p className="text-sm text-dark-600 mt-0.5">Per-session processing history and diagnostics</p>
      </div>

      <div className="flex-1 overflow-auto p-6 md:p-10">
        {/* Stats */}
        {stats && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-6">
            {[
              { label: "Processed", value: stats.total, color: "text-dark-900" },
              { label: "Success", value: stats.success, color: "text-green-600" },
              { label: "Failed", value: stats.failed, color: "text-red-500" },
              { label: "Skipped", value: stats.skipped + stats.skipped_duplicate, color: "text-dark-600" },
              { label: "Rate", value: `${successRate}%`, color: "text-sky-500" },
            ].map((s) => (
              <div key={s.label} className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
                <p className="text-[10px] font-mono font-medium text-dark-600/70 uppercase tracking-wider">{s.label}</p>
                <p className={`text-2xl font-semibold font-mono mt-1 ${s.color}`}>{s.value}</p>
              </div>
            ))}
          </div>
        )}

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <Filter className="h-3.5 w-3.5 text-dark-600/40" />
          <div className="relative">
            <select
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
              className="appearance-none px-3 pr-7 py-1.5 border border-dark-900/10 rounded-lg bg-white text-xs font-medium text-dark-900 outline-none focus:ring-2 focus:ring-sky-500"
            >
              <option value="">All statuses</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s === "skipped_duplicate" ? "Duplicate" : s.charAt(0).toUpperCase() + s.slice(1)}
                </option>
              ))}
            </select>
            <ChevronDown className="h-3 w-3 text-dark-600/50 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
          </div>
          <div className="relative">
            <select
              value={runFilter}
              onChange={(e) => { setRunFilter(e.target.value); setPage(0); }}
              className="appearance-none px-3 pr-7 py-1.5 border border-dark-900/10 rounded-lg bg-white text-xs font-medium text-dark-900 outline-none focus:ring-2 focus:ring-sky-500"
            >
              <option value="">All runs</option>
              {runs.map((r: any) => (
                <option key={r.id} value={r.id}>
                  {new Date(r.started_at).toLocaleDateString()} — {r.status} ({r.sessions_total})
                </option>
              ))}
            </select>
            <ChevronDown className="h-3 w-3 text-dark-600/50 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
          </div>
          <input
            type="text"
            placeholder="Search session ID..."
            value={sessionIdFilter}
            onChange={(e) => { setSessionIdFilter(e.target.value); setPage(0); }}
            className="px-3 py-1.5 border border-dark-900/10 rounded-lg bg-white text-xs font-medium text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 w-44 placeholder:text-dark-600/40"
          />
          {(statusFilter || runFilter || sessionIdFilter) && (
            <button
              onClick={() => { setStatusFilter(""); setRunFilter(""); setSessionIdFilter(""); setPage(0); }}
              className="text-xs font-medium text-dark-600/60 hover:text-dark-900 transition-colors"
            >
              Clear
            </button>
          )}
        </div>

        {/* Table */}
        {isLoading ? (
          <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
            <div className="grid grid-cols-[160px_80px_50px_80px_110px_110px_70px_1fr] gap-3 px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
              {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
                <div key={i} className="h-3 w-16 bg-gray-200 rounded animate-pulse" />
              ))}
            </div>
            <div className="divide-y divide-dark-900/5">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="grid grid-cols-[160px_80px_50px_80px_110px_110px_70px_1fr] gap-3 px-4 py-3 items-center">
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((j) => (
                    <div key={j} className="h-3 bg-gray-100 rounded animate-pulse" />
                  ))}
                </div>
              ))}
            </div>
          </div>
        ) : logs.length === 0 ? (
          <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm p-16 text-center">
            <AlertCircle className="h-8 w-8 text-dark-600/30 mx-auto mb-3" />
            <h3 className="font-semibold text-dark-900 text-sm">No logs found</h3>
            <p className="text-xs text-dark-600/70 mt-1">
              {statusFilter || runFilter || sessionIdFilter
                ? "Try adjusting your filters"
                : "Run an analysis to start generating processing logs"}
            </p>
          </div>
        ) : (
          <div className={`bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden overflow-x-auto transition-opacity duration-200 ${isFetching ? "opacity-50 pointer-events-none" : "opacity-100"}`}>
            <div className="grid grid-cols-[160px_80px_50px_80px_110px_110px_70px_1fr_36px] gap-3 px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA] min-w-[900px]">
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Session</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Status</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-right">Bugs</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Source</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Session Date</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Processed</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-right">Time</span>
              <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">Error</span>
              <span />
            </div>

            <div className="divide-y divide-dark-900/5 min-w-[900px]">
              {logs.map((log: any) => (
                <div
                  key={log.id}
                  className="grid grid-cols-[160px_80px_50px_80px_110px_110px_70px_1fr_36px] gap-3 px-4 py-2.5 items-center hover:bg-[#FAFAFA] transition-colors"
                >
                  <CopyableSessionId sessionId={log.session_id} />
                  <StatusBadge status={log.status} />
                  <span className="text-xs font-mono font-medium text-dark-900 text-right">{log.issues_found}</span>
                  <DetectionBadge source={log.detection_source} />
                  <div className="text-xs text-dark-600/70 font-mono">
                    {formatDate(log.session_start_time)}
                    {log.session_duration != null && (
                      <span className="block text-[10px] text-dark-600/40 mt-0.5">{formatSessionDuration(log.session_duration)}</span>
                    )}
                  </div>
                  <span className="text-xs text-dark-600/70 font-mono">{formatDate(log.processed_at)}</span>
                  <span className="text-xs font-mono text-dark-600/70 text-right">{formatDuration(log.processing_duration_ms)}</span>
                  <div className="min-w-0">
                    {log.error_message ? (
                      <button
                        onClick={() => setExpandedError(expandedError === log.id ? null : log.id)}
                        className="text-left w-full"
                      >
                        <p className={`text-xs text-red-500 font-mono ${expandedError === log.id ? "" : "truncate"}`}>
                          {log.error_message}
                        </p>
                      </button>
                    ) : (
                      <span className="text-dark-600/30 text-xs font-mono">-</span>
                    )}
                  </div>
                  <div className="flex justify-end">
                    {log.replay_url ? (
                      <a
                        href={log.replay_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-sky-500 hover:text-sky-600 transition-colors"
                        title="Open replay"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    ) : (
                      <ExternalLink className="h-3.5 w-3.5 text-dark-600/20" />
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Pagination */}
        {logs.length > 0 && (
          <div className="flex items-center justify-between mt-4 px-1">
            <p className="text-sm text-dark-600/70 font-mono">
              Showing {page * PAGE_SIZE + 1}&ndash;{page * PAGE_SIZE + logs.length}
            </p>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage(Math.max(0, page - 1))}
                disabled={page === 0}
                className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <ChevronLeft className="h-4 w-4" />
                Previous
              </button>
              <span className="text-sm font-mono text-dark-600">Page {page + 1}</span>
              <button
                onClick={() => setPage(page + 1)}
                disabled={logs.length < PAGE_SIZE}
                className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Next
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
