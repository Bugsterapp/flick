"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issues as issuesApi, analysis as analysisApi, integrations as intApi } from "@/lib/api";
import { IssueCard } from "@/components/IssueCard";
import { formatSourceLabel } from "@/components/SourceBadge";
import {
  AlertTriangle,
  Play,
  Loader2,
  Filter,
} from "lucide-react";

const SEVERITY_ORDER = ["critical", "high", "medium", "low"];
const ISSUE_TYPES = [
  "rage_click",
  "dead_click",
  "error_state",
  "slow_page",
  "form_abandonment",
  "navigation_confusion",
  "broken_element",
  "api_failure",
];

function phaseLabel(phase?: string): string {
  const labels: Record<string, string> = {
    queued: "En cola",
    phase0_discovery: "Fase 0: Descubriendo sesiones",
    phase1_ingestion: "Fase 1: Ingestando replay",
    analysis: "Analizando sesión",
    persisting: "Guardando resultados",
    notifying: "Notificando integraciones",
    completed: "Completado",
    failed: "Fallido",
  };
  return labels[phase || ""] || "Procesando";
}

export default function DashboardPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [severityFilter, setSeverityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sessionIdFilter, setSessionIdFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [sessionCount] = useState(10);
  const [toast, setToast] = useState("");

  const params: Record<string, string> = {};
  if (severityFilter) params.severity = severityFilter;
  if (typeFilter) params.type = typeFilter;
  if (statusFilter) params.status = statusFilter;
  if (sessionIdFilter) params.session_id = sessionIdFilter;
  if (sourceFilter) params.source = sourceFilter;

  const { data: issuesList = [], isLoading } = useQuery({
    queryKey: ["issues", project?.id, params],
    queryFn: () => issuesApi.list(project.id, params),
    enabled: !!project?.id,
  });

  const { data: stats } = useQuery({
    queryKey: ["issues-stats", project?.id],
    queryFn: () => issuesApi.stats(project.id),
    enabled: !!project?.id,
  });

  const { data: runs = [] } = useQuery({
    queryKey: ["analysis-runs", project?.id],
    queryFn: () => analysisApi.runs(project.id),
    enabled: !!project?.id,
    refetchInterval: (query) => {
      const data = query.state.data as any[] | undefined;
      const hasRunning = data?.some((r: any) => r.status === "running");
      return hasRunning ? 3000 : false;
    },
  });

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
  });
  const isLinearConfigured = integrations.some((integration: any) => integration.type === "linear");
  const isSlackConfigured = integrations.some((integration: any) => integration.type === "slack");

  const startAnalysis = useMutation({
    mutationFn: () => analysisApi.start(project.id, sessionCount),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["analysis-runs"] });
    },
  });

  const sendLinear = useMutation({
    mutationFn: (issueId: string) => intApi.sendToLinear(project.id, issueId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["issues", project?.id] });
      const ref = data.linear_identifier || data.linear_issue_id;
      setToast(ref ? `Created Linear issue: ${ref}` : "Created Linear issue");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const sendSlack = useMutation({
    mutationFn: (issueId: string) => intApi.sendToSlack(project.id, issueId),
    onSuccess: () => {
      setToast("Sent to Slack!");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const deleteIssueMut = useMutation({
    mutationFn: (issueId: string) => issuesApi.delete(project.id, issueId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issues", project?.id] });
      queryClient.invalidateQueries({ queryKey: ["issues-stats", project?.id] });
      setToast("Issue deleted");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const latestRun = runs[0];
  const isRunning = latestRun?.status === "running";
  const phaseText = phaseLabel(latestRun?.current_phase);

  return (
    <div className="p-6 max-w-6xl">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-3xl font-semibold font-mono tracking-tight text-bugster-dark">Issues</h1>
          <p className="text-base text-gray-600 mt-1">
            UX issues detected from session replay analysis
          </p>
        </div>

        {/* Analysis trigger */}
        <div className="flex items-center gap-3">
          <div className="px-4 py-2 border border-bugster-dark rounded bg-[#FFF] text-bugster-dark font-medium text-sm">
            Latest 10 sessions
          </div>
          <button
            onClick={() => startAnalysis.mutate()}
            disabled={isRunning || startAnalysis.isPending}
            className="inline-flex items-center gap-2 px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 transition-colors border border-transparent"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analyzing ({latestRun.sessions_processed}/{latestRun.sessions_total})
              </>
            ) : (
              <>
                <Play className="h-4 w-4 fill-current" />
                Analyze Sessions
              </>
            )}
          </button>
        </div>
      </div>

      {/* Stats */}
      {latestRun?.status === "failed" && (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4">
          <p className="text-sm font-medium text-red-700">Analysis failed.</p>
          {latestRun?.phase_message && (
            <p className="mt-1 text-sm text-red-700">{latestRun.phase_message}</p>
          )}
          <p className="mt-1 text-sm text-red-700">
            PostHog denied access to session recordings. Verify your PostHog host, project ID,
            and Personal API key scopes, then run analysis again.
          </p>
        </div>
      )}
      {latestRun?.status === "running" && (
        <div className="mb-6 rounded-lg border border-blue-200 bg-blue-50 p-4">
          <p className="text-sm font-medium text-blue-800">Proceso en curso: {phaseText}</p>
          {latestRun?.phase_message && (
            <p className="mt-1 text-sm text-blue-700">{latestRun.phase_message}</p>
          )}
          <p className="mt-1 text-sm text-blue-700">
            Sesiones procesadas: {latestRun.sessions_processed}/{latestRun.sessions_total}
          </p>
          {latestRun?.current_session_id && (
            <p className="mt-1 text-xs text-blue-700">
              Session actual: {latestRun.current_session_id}
            </p>
          )}
        </div>
      )}
      {latestRun?.status === "completed" && (
        <div className="mb-6 rounded-lg border border-green-200 bg-green-50 p-4">
          <p className="text-sm font-medium text-green-700">Analysis completed.</p>
          {latestRun?.phase_message && (
            <p className="mt-1 text-sm text-green-700">{latestRun.phase_message}</p>
          )}
          <p className="mt-1 text-sm text-green-700">
            Processed {latestRun.sessions_processed}/{latestRun.sessions_total} sessions and found{" "}
            {latestRun.issues_found} issues.
          </p>
          {isSlackConfigured && latestRun.issues_found > 0 && (
            <p className="mt-1 text-sm text-green-700">
              Slack notifications sent.
            </p>
          )}
          {latestRun.issues_found === 0 && (
            <p className="mt-1 text-sm text-green-700">
              No actionable issues were detected in this batch. Try analyzing a larger sample or
              a different date window in PostHog.
            </p>
          )}
        </div>
      )}

      {stats && (
        <div className="grid grid-cols-4 gap-4 mb-8">
          {[
            {
              label: "TOTAL ISSUES",
              value: Object.values(stats.by_severity || {}).reduce(
                (a: number, b: any) => a + b,
                0
              ),
              color: "text-bugster-dark",
            },
            {
              label: "CRITICAL",
              value: stats.by_severity?.critical || 0,
              color: "text-bugster-red",
            },
            {
              label: "HIGH",
              value: stats.by_severity?.high || 0,
              color: "text-orange-500",
            },
            {
              label: "OPEN",
              value: stats.by_status?.open || 0,
              color: "text-bugster-blue",
            },
          ].map((s) => (
            <div key={s.label} className="bg-[#FFF] border border-bugster-dark rounded p-5 flex flex-col justify-between shadow-sm">
              <p className="text-xs font-mono text-gray-500 uppercase tracking-wider">
                {s.label}
              </p>
              <p className={`text-4xl font-semibold font-mono mt-2 ${s.color}`}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      {/* Source breakdown */}
      {stats?.by_source && Object.keys(stats.by_source).length > 0 && (
        <div className="mb-8">
          <h2 className="text-xs font-mono font-semibold uppercase text-gray-500 tracking-wider mb-3">
            Issues by Source
          </h2>
          <div className="flex flex-wrap gap-2">
            {Object.entries(stats.by_source as Record<string, number>)
              .sort(([, a], [, b]) => b - a)
              .map(([src, count]) => (
                <button
                  key={src}
                  onClick={() => setSourceFilter(sourceFilter === src ? "" : src)}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded border text-sm transition-colors ${
                    sourceFilter === src
                      ? "border-blue-500 bg-blue-50 text-blue-700"
                      : "border-gray-200 bg-white text-gray-700 hover:border-gray-300"
                  }`}
                >
                  <span className="font-medium">{formatSourceLabel(src)}</span>
                  <span className="text-xs bg-gray-100 px-1.5 py-0.5 rounded-full font-mono">
                    {count}
                  </span>
                </button>
              ))}
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="flex items-center gap-3 mb-6">
        <Filter className="h-4 w-4 text-gray-400" />
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium shadow-sm"
        >
          <option value="">All severities</option>
          {SEVERITY_ORDER.map((s) => (
            <option key={s} value={s}>
              {s.charAt(0).toUpperCase() + s.slice(1)}
            </option>
          ))}
        </select>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium shadow-sm"
        >
          <option value="">All types</option>
          {ISSUE_TYPES.map((t) => (
            <option key={t} value={t}>
              {t.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium shadow-sm"
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="sent">Sent</option>
          <option value="resolved">Resolved</option>
        </select>
        <select
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value)}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium shadow-sm"
        >
          <option value="">All sources</option>
          {stats?.by_source &&
            Object.keys(stats.by_source)
              .sort()
              .map((s) => (
                <option key={s} value={s}>
                  {formatSourceLabel(s)} ({stats.by_source[s]})
                </option>
              ))}
        </select>
        <input
          type="text"
          placeholder="Filter by session ID..."
          value={sessionIdFilter}
          onChange={(e) => setSessionIdFilter(e.target.value)}
          className="px-3 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue w-48 placeholder:text-gray-400 font-medium shadow-sm"
        />
        <button
          onClick={() => {
            setSeverityFilter("");
            setTypeFilter("");
            setStatusFilter("");
            setSessionIdFilter("");
            setSourceFilter("");
          }}
          className="text-sm font-medium text-gray-500 hover:text-bugster-dark transition-colors"
        >
          Clear
        </button>
      </div>

      {/* Issues list */}
      {isLoading ? (
        <div className="flex items-center justify-center py-12 text-gray-400">
          <Loader2 className="h-5 w-5 animate-spin mr-2" />
          Loading issues...
        </div>
      ) : issuesList.length === 0 ? (
        <div className="text-center py-12 bg-[#FFF] border border-bugster-dark rounded shadow-sm">
          <AlertTriangle className="h-8 w-8 text-gray-300 mx-auto mb-3" />
          <h3 className="font-medium text-bugster-dark">No issues found</h3>
          <p className="text-sm text-gray-500 mt-1">
            {Object.keys(params).length > 0
              ? "Try adjusting your filters"
              : "Run an analysis to detect UX issues from your session replays"}
          </p>
        </div>
      ) : (
        <div className="bg-[#FFF] border border-bugster-dark rounded shadow-sm overflow-hidden">
          {/* Table Header */}
          <div className="grid grid-cols-[1fr_200px_150px_auto] gap-4 p-4 border-b border-bugster-dark bg-gray-50/50">
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">Issue</div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider">Tags</div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider text-right">Last Seen</div>
            <div className="text-xs font-mono font-semibold text-gray-500 uppercase tracking-wider text-right w-[100px]">Actions</div>
          </div>
          <div className="divide-y divide-bugster-dark/20">
            {issuesList.map((issue: any) => (
              <IssueCard
                key={issue.id}
                issue={issue}
                onSendToLinear={
                  isLinearConfigured ? (issueId) => sendLinear.mutate(issueId) : undefined
                }
                isSendingToLinear={sendLinear.isPending && sendLinear.variables === issue.id}
                onSendToSlack={
                  isSlackConfigured ? (issueId) => sendSlack.mutate(issueId) : undefined
                }
                isSendingToSlack={sendSlack.isPending && sendSlack.variables === issue.id}
                onDelete={(issueId) => deleteIssueMut.mutate(issueId)}
                isDeleting={deleteIssueMut.isPending && deleteIssueMut.variables === issue.id}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
