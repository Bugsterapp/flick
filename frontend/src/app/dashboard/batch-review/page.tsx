"use client";

import { useQuery } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis } from "@/lib/api";
import { ClipboardList, CheckCircle2, AlertTriangle, Layers, Loader2 } from "lucide-react";

interface BatchReview {
  id: string;
  status: string;
  sessions_analyzed: number;
  sessions_with_issues: number;
  sessions_without_issues: number;
  groups_created: number;
  started_at: string;
  completed_at: string | null;
}

function formatDate(iso: string) {
  const d = new Date(iso);
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function StatusBadge({ status }: { status: string }) {
  const styles: Record<string, string> = {
    completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
    running: "bg-sky-50 text-sky-700 border-sky-200",
    failed: "bg-red-50 text-red-700 border-red-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-semibold rounded-md border ${
        styles[status] || "bg-gray-50 text-gray-600 border-gray-200"
      }`}
    >
      {status}
    </span>
  );
}

export default function BatchReviewPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();

  const { data, isLoading } = useQuery<BatchReview[]>({
    queryKey: ["batch-reviews", project?.id],
    queryFn: () => eventAnalysis.batchReviews(project.id),
    enabled: !!project?.id && isAdmin,
    staleTime: 30_000,
  });

  if (!isAdmin) return null;

  return (
    <div className="p-6 md:p-10 max-w-[1400px] mx-auto w-full">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-dark-900 flex items-center gap-2">
          <ClipboardList className="h-6 w-6 text-sky-500" />
          Batch Review
        </h1>
        <p className="text-sm text-dark-600/70 mt-1">
          Pipeline run statistics for session analysis batches
        </p>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center h-64 text-dark-600/50 gap-2">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading batch reviews...
        </div>
      ) : !data || data.length === 0 ? (
        <div className="flex items-center justify-center h-64 text-dark-600/50">
          No pipeline runs found. Run an analysis first.
        </div>
      ) : (
        <>
          {/* Summary cards */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-8">
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-medium text-dark-600/70 mb-1">
                <ClipboardList className="h-3.5 w-3.5" />
                Total Runs
              </div>
              <div className="text-2xl font-bold text-dark-900">{data.length}</div>
            </div>
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-medium text-dark-600/70 mb-1">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Sessions Analyzed
              </div>
              <div className="text-2xl font-bold text-dark-900">
                {data.reduce((sum, r) => sum + r.sessions_analyzed, 0).toLocaleString()}
              </div>
            </div>
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-medium text-dark-600/70 mb-1">
                <AlertTriangle className="h-3.5 w-3.5" />
                Sessions With Issues
              </div>
              <div className="text-2xl font-bold text-dark-900">
                {data.reduce((sum, r) => sum + r.sessions_with_issues, 0).toLocaleString()}
              </div>
            </div>
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-medium text-dark-600/70 mb-1">
                <Layers className="h-3.5 w-3.5" />
                Total Groups
              </div>
              <div className="text-2xl font-bold text-dark-900">
                {data.reduce((sum, r) => sum + r.groups_created, 0).toLocaleString()}
              </div>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white border border-dark-900/10 rounded-lg shadow-sm overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-dark-900/10 bg-dark-900/[0.02]">
                  <th className="text-left px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">Date</th>
                  <th className="text-left px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">Status</th>
                  <th className="text-right px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">Analyzed</th>
                  <th className="text-right px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">Without Issues</th>
                  <th className="text-right px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">With Issues</th>
                  <th className="text-right px-4 py-3 font-semibold text-dark-600/70 text-xs uppercase tracking-wider">Groups</th>
                </tr>
              </thead>
              <tbody>
                {data.map((run) => (
                  <tr key={run.id} className="border-b border-dark-900/5 last:border-0 hover:bg-dark-900/[0.015] transition-colors">
                    <td className="px-4 py-3 text-dark-900 font-medium tabular-nums">
                      {formatDate(run.started_at)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={run.status} />
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-dark-900">
                      {run.sessions_analyzed}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-emerald-600 font-medium">
                      {run.sessions_without_issues}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-amber-600 font-medium">
                      {run.sessions_with_issues}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-dark-900">
                      {run.groups_created}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
