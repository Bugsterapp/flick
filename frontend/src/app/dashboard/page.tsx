"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issues as issuesApi, analysis as analysisApi, integrations as intApi } from "@/lib/api";
import { IssueCard } from "@/components/IssueCard";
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
  const [sessionCount] = useState(10);
  const [toast, setToast] = useState("");

  const params: Record<string, string> = {};
  if (severityFilter) params.severity = severityFilter;
  if (typeFilter) params.type = typeFilter;
  if (statusFilter) params.status = statusFilter;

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
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Issues</h1>
          <p className="text-sm text-gray-500 mt-1">
            UX issues detected from session replay analysis
          </p>
        </div>

        {/* Analysis trigger */}
        <div className="flex items-center gap-3">
          <div className="px-3 py-2 border rounded-lg text-sm bg-gray-50 text-gray-700">
            Latest 10 sessions
          </div>
          <button
            onClick={() => startAnalysis.mutate()}
            disabled={isRunning || startAnalysis.isPending}
            className="inline-flex items-center gap-2 px-4 py-2 bg-brand-600 text-white text-sm font-medium rounded-lg hover:bg-brand-700 disabled:opacity-50"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analyzing ({latestRun.sessions_processed}/{latestRun.sessions_total})
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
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
        <div className="grid grid-cols-4 gap-4 mb-6">
          {[
            {
              label: "Total Issues",
              value: Object.values(stats.by_severity || {}).reduce(
                (a: number, b: any) => a + b,
                0
              ),
              color: "text-gray-900",
            },
            {
              label: "Critical",
              value: stats.by_severity?.critical || 0,
              color: "text-red-600",
            },
            {
              label: "High",
              value: stats.by_severity?.high || 0,
              color: "text-orange-600",
            },
            {
              label: "Open",
              value: stats.by_status?.open || 0,
              color: "text-blue-600",
            },
          ].map((s) => (
            <div key={s.label} className="bg-white border rounded-lg p-4">
              <p className="text-xs text-gray-500 uppercase tracking-wide">
                {s.label}
              </p>
              <p className={`text-2xl font-bold mt-1 ${s.color}`}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      {/* Filters */}
      <div className="flex items-center gap-3 mb-4">
        <Filter className="h-4 w-4 text-gray-400" />
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="px-3 py-1.5 border rounded-lg text-sm"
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
          className="px-3 py-1.5 border rounded-lg text-sm"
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
          className="px-3 py-1.5 border rounded-lg text-sm"
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="sent">Sent</option>
          <option value="resolved">Resolved</option>
        </select>
        <button
          onClick={() => {
            setSeverityFilter("");
            setTypeFilter("");
            setStatusFilter("");
          }}
          className="text-sm text-gray-500 hover:text-gray-700"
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
        <div className="text-center py-12 bg-white border rounded-lg">
          <AlertTriangle className="h-8 w-8 text-gray-300 mx-auto mb-3" />
          <h3 className="font-medium text-gray-600">No issues found</h3>
          <p className="text-sm text-gray-400 mt-1">
            {Object.keys(params).length > 0
              ? "Try adjusting your filters"
              : "Run an analysis to detect UX issues from your session replays"}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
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
            />
          ))}
        </div>
      )}
    </div>
  );
}
