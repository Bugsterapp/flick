"use client";

import { useState } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { auditLogs as auditLogsApi, analysis as analysisApi } from "@/lib/api";
import {
  Loader2,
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
    success: "bg-green-50 text-green-700 border-green-200",
    failed: "bg-red-50 text-red-700 border-red-200",
    skipped: "bg-vanilla-100 text-dark-600 border-dark-900/10",
    skipped_duplicate: "bg-vanilla-100 text-dark-600 border-dark-900/10",
  };
  const labels: Record<string, string> = {
    success: "Success",
    failed: "Failed",
    skipped: "Skipped",
    skipped_duplicate: "Duplicate",
  };
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-[6px] border text-[10px] font-mono font-bold uppercase tracking-wider whitespace-nowrap ${styles[status] || "bg-vanilla-100 text-dark-600 border-dark-900/10"}`}
    >
      {labels[status] || status}
    </span>
  );
}

function DetectionBadge({ source }: { source: string | null }) {
  if (!source || source === "skipped") return <span className="text-dark-400 font-mono text-xs">-</span>;
  const styles: Record<string, string> = {
    heuristic: "bg-sky-50 text-sky-600 border-sky-200",
    llm: "bg-purple-50 text-purple-600 border-purple-200",
    none: "bg-vanilla-100 text-dark-600 border-dark-900/10",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-[6px] border text-[10px] font-mono font-bold uppercase tracking-wider whitespace-nowrap ${styles[source] || "bg-vanilla-100 text-dark-600 border-dark-900/10"}`}
    >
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
    <button
      onClick={handleCopy}
      className="flex items-center gap-1 group text-left"
      title={sessionId}
    >
      <span className="font-mono text-xs truncate max-w-[140px]">{sessionId}</span>
      {copied ? (
        <Check className="h-3 w-3 text-green-500 shrink-0" />
      ) : (
        <Copy className="h-3 w-3 text-gray-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0" />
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

import { Button } from "@/components/landing/ui/button";

export default function AuditLogsPage() {
  const project = useProject();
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

  const successRate =
    stats && stats.total > 0
      ? Math.round((stats.success / stats.total) * 100)
      : 0;

  return (
      <div className="p-6 md:p-10 max-w-[1400px] w-full mx-auto">
      {/* Header */}
      <div className="mb-10">
        <h1 className="text-3xl font-bold font-mono tracking-tight text-dark-900">
          Audit Logs
        </h1>
        <p className="text-base font-sans text-dark-600 mt-1">
          Per-session processing history and diagnostics
        </p>
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4 md:gap-6 mb-10">
          {[
            { label: "TOTAL PROCESSED", value: stats.total, color: "text-dark-900" },
            { label: "SUCCESS", value: stats.success, color: "text-green-600" },
            { label: "FAILED", value: stats.failed, color: "text-red-500" },
            { label: "SKIPPED", value: stats.skipped, color: "text-dark-600" },
            { label: "SUCCESS RATE", value: `${successRate}%`, color: "text-sky-500" },
          ].map((s) => (
            <div
              key={s.label}
              className="bg-white border-[1px] border-dark-900/10 rounded-[16px] p-6 flex flex-col justify-between shadow-sm"
            >
              <p className="text-xs font-mono font-medium text-dark-600 uppercase tracking-wider">
                {s.label}
              </p>
              <p className={`text-4xl font-bold font-mono mt-3 ${s.color}`}>
                {s.value}
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 mb-8">
        <Filter className="h-4 w-4 text-dark-400" />
        <div className="relative">
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(0);
            }}
            className="appearance-none px-4 pr-8 py-2 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 outline-none focus:ring-2 focus:ring-sky-500/50 font-medium transition-shadow"
          >
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s === "skipped_duplicate" ? "Duplicate" : s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select>
          <ChevronDown className="h-4 w-4 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        </div>
        <div className="relative">
          <select
            value={runFilter}
            onChange={(e) => {
              setRunFilter(e.target.value);
              setPage(0);
            }}
            className="appearance-none px-4 pr-8 py-2 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 outline-none focus:ring-2 focus:ring-sky-500/50 font-medium transition-shadow"
          >
            <option value="">All runs</option>
            {runs.map((r: any) => (
              <option key={r.id} value={r.id}>
                {new Date(r.started_at).toLocaleDateString()} — {r.status} ({r.sessions_total} sessions)
              </option>
            ))}
          </select>
          <ChevronDown className="h-4 w-4 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        </div>
        <input
          type="text"
          placeholder="Search session ID..."
          value={sessionIdFilter}
          onChange={(e) => {
            setSessionIdFilter(e.target.value);
            setPage(0);
          }}
          className="px-4 py-2 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 outline-none focus:ring-2 focus:ring-sky-500/50 w-52 placeholder:text-dark-400 font-medium transition-shadow"
        />
        <button
          onClick={() => {
            setStatusFilter("");
            setRunFilter("");
            setSessionIdFilter("");
            setPage(0);
          }}
          className="text-sm font-medium font-sans text-dark-600 hover:text-dark-900 transition-colors ml-2"
        >
          Clear
        </button>
      </div>

      {/* Table */}
      {isLoading ? (
        <div className="bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm overflow-hidden overflow-x-auto">
          <div className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-6 py-4 border-b border-dark-900/10 bg-vanilla-100 min-w-[1000px]">
            <div className="h-4 w-20 bg-gray-200 rounded animate-pulse" />
            <div className="h-4 w-12 bg-gray-200 rounded animate-pulse" />
            <div className="h-4 w-10 bg-gray-200 rounded animate-pulse justify-self-end" />
            <div className="h-4 w-12 bg-gray-200 rounded animate-pulse" />
            <div className="h-4 w-16 bg-gray-200 rounded animate-pulse" />
            <div className="h-4 w-16 bg-gray-200 rounded animate-pulse" />
            <div className="h-4 w-10 bg-gray-200 rounded animate-pulse justify-self-end" />
            <div className="h-4 w-24 bg-gray-200 rounded animate-pulse" />
            <div />
          </div>
          <div className="divide-y divide-dark-900/10 min-w-[1000px]">
            {[...Array(5)].map((_, i) => (
              <div key={i} className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-6 py-4 items-center">
                <div className="h-4 w-28 bg-gray-100 rounded animate-pulse" />
                <div className="h-5 w-16 bg-gray-100 rounded-full animate-pulse" />
                <div className="h-4 w-6 bg-gray-100 rounded animate-pulse justify-self-end" />
                <div className="h-5 w-20 bg-gray-100 rounded animate-pulse" />
                <div className="h-4 w-20 bg-gray-100 rounded animate-pulse" />
                <div className="h-4 w-20 bg-gray-100 rounded animate-pulse" />
                <div className="h-4 w-10 bg-gray-100 rounded animate-pulse justify-self-end" />
                <div className="h-4 w-32 bg-gray-100 rounded animate-pulse" />
                <div className="w-8 h-8 rounded-lg bg-gray-100 animate-pulse justify-self-end" />
              </div>
            ))}
          </div>
        </div>
      ) : logs.length === 0 ? (
        <div className="text-center py-20 bg-white border-[1.5px] border-dark-900/10 rounded-[20px] shadow-sm">
          <AlertCircle className="h-10 w-10 text-dark-400 mx-auto mb-4" />
          <h3 className="font-bold font-mono text-lg text-dark-900">No logs found</h3>
          <p className="text-sm text-dark-600 mt-2 font-sans">
            {Object.keys(params).length > 2
              ? "Try adjusting your filters"
              : "Run an analysis to start generating processing logs"}
          </p>
        </div>
      ) : (
        <div className={`bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm overflow-hidden overflow-x-auto transition-opacity duration-200 ${isFetching ? 'opacity-50 pointer-events-none' : 'opacity-100'}`}>
          {/* Table Header */}
          <div className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-6 py-4 border-b border-dark-900/10 bg-vanilla-100 min-w-[1000px]">
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Session ID
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Status
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider text-right">
              Issues
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Source
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Session Date
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Processed At
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider text-right">
              Time
            </div>
            <div className="text-xs font-mono font-bold text-dark-600 uppercase tracking-wider">
              Error
            </div>
            <div />
          </div>

          {/* Rows */}
          <div className="divide-y divide-dark-900/10 min-w-[1000px]">
            {logs.map((log: any) => (
              <div
                key={log.id}
                className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-6 py-4 items-center hover:bg-vanilla-100/50 transition-colors"
              >
                <CopyableSessionId sessionId={log.session_id} />
                <StatusBadge status={log.status} />
                <div className="text-sm font-mono text-right font-medium text-dark-900">
                  {log.issues_found}
                </div>
                <DetectionBadge source={log.detection_source} />
                <div className="text-xs text-dark-600 font-sans" title={log.session_start_time}>
                  {formatDate(log.session_start_time)}
                  {log.session_duration != null && (
                    <span className="block text-[10px] text-dark-400 font-mono mt-0.5">
                      {formatSessionDuration(log.session_duration)}
                    </span>
                  )}
                </div>
                <div className="text-xs text-dark-600 font-sans" title={log.processed_at}>
                  {formatDate(log.processed_at)}
                </div>
                <div className="text-xs font-mono text-right text-dark-600">
                  {formatDuration(log.processing_duration_ms)}
                </div>
                <div className="min-w-0">
                  {log.error_message ? (
                    <button
                      onClick={() =>
                        setExpandedError(expandedError === log.id ? null : log.id)
                      }
                      className="text-left w-full"
                    >
                      <p
                        className={`text-xs text-red-500 font-sans ${expandedError === log.id ? "" : "truncate"}`}
                      >
                        {log.error_message}
                      </p>
                    </button>
                  ) : (
                    <span className="text-dark-400 font-mono text-xs">-</span>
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
                      <ExternalLink className="h-4 w-4" />
                    </a>
                  ) : (
                    <span className="text-dark-400">
                      <ExternalLink className="h-4 w-4" />
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Pagination */}
      {logs.length > 0 && (
        <div className="flex items-center justify-between mt-6">
          <p className="text-sm font-sans font-medium text-dark-600">
            Showing <span className="font-mono">{page * PAGE_SIZE + 1}</span> to <span className="font-mono">{page * PAGE_SIZE + logs.length}</span>
          </p>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage(Math.max(0, page - 1))}
              disabled={page === 0}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-sans font-medium border border-dark-900/10 rounded-lg hover:bg-vanilla-100 transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-dark-900 bg-white shadow-sm"
            >
              <ChevronLeft className="h-4 w-4" />
              Prev
            </button>
            <button
              onClick={() => setPage(page + 1)}
              disabled={logs.length < PAGE_SIZE}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-sans font-medium border border-dark-900/10 rounded-lg hover:bg-vanilla-100 transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-dark-900 bg-white shadow-sm"
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
