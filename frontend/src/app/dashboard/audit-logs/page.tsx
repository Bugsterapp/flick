"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
    success: "bg-bugster-yellow text-bugster-dark",
    failed: "bg-bugster-red/20 text-bugster-dark",
    skipped: "bg-gray-100 text-bugster-dark",
    skipped_duplicate: "bg-bugster-purple/20 text-bugster-dark",
  };
  const labels: Record<string, string> = {
    success: "Success",
    failed: "Failed",
    skipped: "Skipped",
    skipped_duplicate: "Duplicate",
  };
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider whitespace-nowrap ${styles[status] || "bg-gray-100 text-bugster-dark"}`}
    >
      {labels[status] || status}
    </span>
  );
}

function DetectionBadge({ source }: { source: string | null }) {
  if (!source || source === "skipped") return <span className="text-gray-400">-</span>;
  const styles: Record<string, string> = {
    heuristic: "bg-bugster-blue/10 text-bugster-blue",
    llm: "bg-bugster-pink/30 text-bugster-dark",
    none: "bg-gray-50 text-gray-500",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full border border-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider whitespace-nowrap ${styles[source] || "bg-gray-50 text-gray-500"}`}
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

  const { data: logs = [], isLoading } = useQuery({
    queryKey: ["audit-logs", project?.id, params],
    queryFn: () => auditLogsApi.list(project.id, params),
    enabled: !!project?.id,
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
    <div className="p-6 max-w-7xl">
      {/* Header */}
      <div className="mb-8">
        <h1 className="text-3xl font-semibold font-mono tracking-tight text-bugster-dark">
          Audit Logs
        </h1>
        <p className="text-base text-gray-600 mt-1">
          Per-session processing history and diagnostics
        </p>
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-5 gap-4 mb-8">
          {[
            { label: "TOTAL PROCESSED", value: stats.total, color: "text-bugster-dark" },
            { label: "SUCCESS", value: stats.success, color: "text-green-600" },
            { label: "FAILED", value: stats.failed, color: "text-bugster-red" },
            { label: "SKIPPED", value: stats.skipped, color: "text-gray-500" },
            { label: "SUCCESS RATE", value: `${successRate}%`, color: "text-bugster-blue" },
          ].map((s) => (
            <div
              key={s.label}
              className="bg-[#FFF] border border-bugster-dark rounded p-5 flex flex-col justify-between"
            >
              <p className="text-xs font-mono text-gray-500 uppercase tracking-wider">
                {s.label}
              </p>
              <p className={`text-4xl font-semibold font-mono mt-2 ${s.color}`}>
                {s.value}
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Filters */}
      <div className="flex items-center gap-3 mb-6">
        <Filter className="h-4 w-4 text-gray-400" />
        <div className="relative">
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(0);
            }}
            className="appearance-none px-3 pr-8 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium"
          >
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s === "skipped_duplicate" ? "Duplicate" : s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select>
          <ChevronDown className="h-4 w-4 text-bugster-dark absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        </div>
        <div className="relative">
          <select
            value={runFilter}
            onChange={(e) => {
              setRunFilter(e.target.value);
              setPage(0);
            }}
            className="appearance-none px-3 pr-8 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium"
          >
            <option value="">All runs</option>
            {runs.map((r: any) => (
              <option key={r.id} value={r.id}>
                {new Date(r.started_at).toLocaleDateString()} — {r.status} ({r.sessions_total} sessions)
              </option>
            ))}
          </select>
          <ChevronDown className="h-4 w-4 text-bugster-dark absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        </div>
        <input
          type="text"
          placeholder="Search session ID..."
          value={sessionIdFilter}
          onChange={(e) => {
            setSessionIdFilter(e.target.value);
            setPage(0);
          }}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue w-52 placeholder:text-gray-400 font-medium"
        />
        <button
          onClick={() => {
            setStatusFilter("");
            setRunFilter("");
            setSessionIdFilter("");
            setPage(0);
          }}
          className="text-sm font-medium text-gray-500 hover:text-bugster-dark transition-colors"
        >
          Clear
        </button>
      </div>

      {/* Table */}
      {isLoading ? (
        <div className="flex items-center justify-center py-12 text-gray-400">
          <Loader2 className="h-5 w-5 animate-spin mr-2" />
          Loading audit logs...
        </div>
      ) : logs.length === 0 ? (
        <div className="text-center py-12 bg-[#FFF] border border-bugster-dark rounded">
          <AlertCircle className="h-8 w-8 text-gray-300 mx-auto mb-3" />
          <h3 className="font-medium text-bugster-dark">No logs found</h3>
          <p className="text-sm text-gray-500 mt-1">
            {Object.keys(params).length > 2
              ? "Try adjusting your filters"
              : "Run an analysis to start generating processing logs"}
          </p>
        </div>
      ) : (
        <div className="bg-[#FFF] border border-bugster-dark rounded overflow-hidden">
          {/* Table Header */}
          <div className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-4 py-3 border-b border-bugster-dark bg-gray-50/50">
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Session ID
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Status
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider text-right">
              Issues
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Source
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Session Date
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Processed At
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider text-right">
              Time
            </div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">
              Error
            </div>
            <div />
          </div>

          {/* Rows */}
          <div className="divide-y divide-bugster-dark/10">
            {logs.map((log: any) => (
              <div
                key={log.id}
                className="grid grid-cols-[160px_90px_70px_90px_120px_120px_80px_1fr_40px] gap-3 px-4 py-3 items-center hover:bg-bugster-yellow/10 transition-colors"
              >
                <CopyableSessionId sessionId={log.session_id} />
                <StatusBadge status={log.status} />
                <div className="text-sm font-mono text-right font-medium text-bugster-dark">
                  {log.issues_found}
                </div>
                <DetectionBadge source={log.detection_source} />
                <div className="text-xs text-gray-600" title={log.session_start_time}>
                  {formatDate(log.session_start_time)}
                  {log.session_duration != null && (
                    <span className="block text-[10px] text-gray-400 font-mono">
                      {formatSessionDuration(log.session_duration)}
                    </span>
                  )}
                </div>
                <div className="text-xs text-gray-600" title={log.processed_at}>
                  {formatDate(log.processed_at)}
                </div>
                <div className="text-xs font-mono text-right text-gray-500">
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
                        className={`text-xs text-bugster-red ${expandedError === log.id ? "" : "truncate"}`}
                      >
                        {log.error_message}
                      </p>
                    </button>
                  ) : (
                    <span className="text-gray-300 text-xs">-</span>
                  )}
                </div>
                <div className="flex justify-end">
                  {log.replay_url ? (
                    <a
                      href={log.replay_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-bugster-blue hover:text-blue-700 transition-colors"
                      title="Open replay"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  ) : (
                    <span className="text-gray-300">
                      <ExternalLink className="h-3.5 w-3.5" />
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
        <div className="flex items-center justify-between mt-4">
          <p className="text-sm text-gray-500 font-mono">
            Showing {page * PAGE_SIZE + 1}-{page * PAGE_SIZE + logs.length}
          </p>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage(Math.max(0, page - 1))}
              disabled={page === 0}
              className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-medium border border-bugster-dark rounded hover:bg-bugster-yellow/20 transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-bugster-dark"
            >
              <ChevronLeft className="h-4 w-4" />
              Prev
            </button>
            <button
              onClick={() => setPage(page + 1)}
              disabled={logs.length < PAGE_SIZE}
              className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-medium border border-bugster-dark rounded hover:bg-bugster-yellow/20 transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-bugster-dark"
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
