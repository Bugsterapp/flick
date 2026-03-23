"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { insights as insightsApi } from "@/lib/api";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Lightbulb,
  Loader2,
  Minus,
  RefreshCw,
  Sparkles,
  TrendingDown,
  Users,
  Zap,
  BarChart3,
  ShieldAlert,
  Frown,
  LogOut,
} from "lucide-react";

type PeriodType = "weekly" | "daily";

function formatDate(dateStr: string) {
  return new Date(dateStr + "T00:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/** Extract a human-readable page name from a URL path */
function humanizePagePath(path: string): string {
  if (!path || path === "/") return "Home";
  // Take the last meaningful segment
  const segments = path.split("/").filter(Boolean);
  const last = segments[segments.length - 1] || "Page";
  // Convert kebab-case/snake_case to title case, strip long IDs
  if (/^[a-f0-9-]{20,}$/.test(last)) {
    // It's an ID — use the segment before it
    const label = segments[segments.length - 2] || "Page";
    return label
      .replace(/[-_]/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }
  return last
    .replace(/[-_]/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function ChangeIndicator({ change }: { change: string }) {
  if (change === "up")
    return (
      <span className="inline-flex items-center gap-0.5 text-red-600 text-xs font-medium bg-red-50 px-1.5 py-0.5 rounded">
        <ArrowUp className="h-3 w-3" /> worsening
      </span>
    );
  if (change === "down")
    return (
      <span className="inline-flex items-center gap-0.5 text-green-600 text-xs font-medium bg-green-50 px-1.5 py-0.5 rounded">
        <ArrowDown className="h-3 w-3" /> improving
      </span>
    );
  if (change === "new")
    return (
      <span className="text-xs font-medium text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded">
        new
      </span>
    );
  return (
    <span className="inline-flex items-center gap-0.5 text-dark-600/50 text-xs bg-gray-50 px-1.5 py-0.5 rounded">
      <Minus className="h-3 w-3" /> stable
    </span>
  );
}

function SeverityDot({ severity }: { severity: string }) {
  const colors: Record<string, string> = {
    critical: "bg-red-500",
    high: "bg-orange-400",
    medium: "bg-yellow-400",
    low: "bg-blue-300",
  };
  return (
    <div
      className={`w-2 h-2 rounded-full ${colors[severity] || "bg-gray-300"}`}
    />
  );
}

/** Map friction type to a left-border color */
function frictionBorderColor(type?: string): string {
  switch (type) {
    case "error":
      return "border-l-red-400";
    case "confusion":
      return "border-l-amber-400";
    case "performance":
      return "border-l-orange-400";
    case "form_issue":
      return "border-l-yellow-400";
    default:
      return "border-l-gray-300";
  }
}

function SessionDrawer({
  sessionIds,
  projectId,
}: {
  sessionIds: string[];
  projectId: string;
}) {
  const [open, setOpen] = useState(false);
  const { data: sessions, isLoading } = useQuery({
    queryKey: ["insight-sessions", projectId, sessionIds.join(",")],
    queryFn: () =>
      insightsApi.getSessions(projectId, {
        session_ids: sessionIds.join(","),
        limit: 20,
      }),
    enabled: open && sessionIds.length > 0,
  });

  if (!sessionIds.length) return null;

  return (
    <div className="mt-2">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1 text-xs text-sky-600 hover:text-sky-700 font-medium cursor-pointer"
      >
        {open ? (
          <ChevronDown className="h-3 w-3" />
        ) : (
          <ChevronRight className="h-3 w-3" />
        )}
        {sessionIds.length} session{sessionIds.length !== 1 ? "s" : ""}{" "}
        affected
      </button>

      {open && (
        <div className="mt-2 space-y-1.5 pl-4 border-l-2 border-sky-100">
          {isLoading ? (
            <div className="text-xs text-dark-600/50 py-2">
              Loading sessions...
            </div>
          ) : (
            sessions?.map((s: any) => (
              <div
                key={s.session_id}
                className="flex items-center justify-between bg-vanilla-50 rounded-lg px-3 py-2"
              >
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-medium text-dark-900 truncate">
                    {s.distinct_id || s.session_id.slice(0, 12)}
                  </div>
                  <div className="text-[10px] text-dark-600/60 truncate mt-0.5">
                    {s.summary_text?.slice(0, 100)}
                  </div>
                </div>
                {s.replay_url && (
                  <a
                    href={s.replay_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="ml-2 text-sky-500 hover:text-sky-600 shrink-0"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function EmptyState({ totalSummaries }: { totalSummaries: number }) {
  if (totalSummaries < 10) {
    return (
      <div className="flex flex-col items-center justify-center h-64 text-center">
        <Lightbulb className="h-10 w-10 text-dark-600/20 mb-3" />
        <h3 className="text-sm font-semibold text-dark-900 mb-1">
          Not enough data yet
        </h3>
        <p className="text-xs text-dark-600/60 max-w-sm">
          Insights require at least 10 analyzed sessions. Run more analyses to
          start seeing patterns.
        </p>
        <p className="text-xs text-dark-600/40 mt-2">
          {totalSummaries} session{totalSummaries !== 1 ? "s" : ""} analyzed so
          far
        </p>
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center justify-center h-64 text-center">
      <Lightbulb className="h-10 w-10 text-dark-600/20 mb-3" />
      <h3 className="text-sm font-semibold text-dark-900 mb-1">
        No report for this period
      </h3>
      <p className="text-xs text-dark-600/60 max-w-sm">
        Click &ldquo;Generate&rdquo; to create an insight report for this
        period.
      </p>
    </div>
  );
}

/** Split text into segments, bolding numbers and stat phrases */
function BoldedText({ text, className }: { text: string; className?: string }) {
  const parts = text.split(/(\d+%?|\d+\s+(?:users?|sessions?))/gi);
  return (
    <span>
      {parts.map((part, i) =>
        /^(\d+%?|\d+\s+(?:users?|sessions?))$/i.test(part) ? (
          <strong key={i} className={className || "font-semibold"}>
            {part}
          </strong>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </span>
  );
}

/** Parse the headline narrative into bullet-style highlights with bold key facts */
function NarrativeHighlights({ text }: { text: string }) {
  const sentences = text
    .split(/(?<=[.!])\s+/)
    .filter((s) => s.trim().length > 0);

  if (sentences.length <= 1) {
    return (
      <p className="text-sm text-dark-900 leading-relaxed">
        <BoldedText text={text} className="font-semibold text-dark-900" />
      </p>
    );
  }

  return (
    <ul className="space-y-1.5">
      {sentences.map((sentence, i) => (
        <li key={i} className="flex items-start gap-2 text-sm text-dark-900">
          <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
          <BoldedText text={sentence.trim()} />
        </li>
      ))}
    </ul>
  );
}

/** Stat card with unified icon treatment and optional color accent */
function StatCard({
  label,
  value,
  icon: Icon,
  color = "text-dark-900",
  accentBg = "bg-gray-50",
}: {
  label: string;
  value: number;
  icon: React.ComponentType<{ className?: string }>;
  color?: string;
  accentBg?: string;
}) {
  return (
    <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
      <div className="text-xs font-medium text-dark-600/70 mb-1 flex items-center gap-1.5">
        <span className={`p-1 rounded ${accentBg}`}>
          <Icon className="h-3.5 w-3.5" />
        </span>
        {label}
      </div>
      <div className={`text-2xl font-bold ${color}`}>{value}</div>
    </div>
  );
}

export default function InsightsPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();
  const queryClient = useQueryClient();

  const [period, setPeriod] = useState<PeriodType>("weekly");
  const [dateOffset, setDateOffset] = useState(0);
  const [generateError, setGenerateError] = useState<string | null>(null);

  if (!isAdmin) return null;

  const targetDate = new Date();
  targetDate.setDate(
    targetDate.getDate() - dateOffset * (period === "weekly" ? 7 : 1)
  );
  const dateStr = targetDate.toISOString().split("T")[0];

  const { data: report, isLoading } = useQuery({
    queryKey: ["insight-report", project?.id, period, dateStr],
    queryFn: () =>
      insightsApi.getReport(project.id, { period, date: dateStr }),
    enabled: !!project?.id,
  });

  const { data: stats } = useQuery({
    queryKey: ["insight-stats", project?.id],
    queryFn: () => insightsApi.stats(project.id),
    enabled: !!project?.id,
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      insightsApi.generate(project.id, { period, date: dateStr }),
    onSuccess: () => {
      setGenerateError(null);
      queryClient.invalidateQueries({
        queryKey: ["insight-report", project?.id],
      });
    },
    onError: (err: Error) => {
      setGenerateError(err.message || "Failed to generate insights");
    },
  });

  const sessionStats = report?.session_stats || {};
  const sentimentBreakdown = sessionStats.sentiment_breakdown || {};
  const outcomeBreakdown = sessionStats.outcome_breakdown || {};

  // Sort friction points by users_affected descending for visual hierarchy
  const sortedFrictionPoints = [...(report?.top_friction_points || [])].sort(
    (a: any, b: any) => (b.users_affected || 0) - (a.users_affected || 0)
  );
  const maxUsersAffected = sortedFrictionPoints[0]?.users_affected || 1;

  return (
    <div className="p-6 md:p-10 max-w-[1200px] mx-auto w-full">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-dark-900 flex items-center gap-2">
            <Lightbulb className="h-6 w-6 text-amber-500" />
            Insights
          </h1>
          <p className="text-sm text-dark-600/70 mt-1">
            AI-generated summary of what happened across your sessions
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={period}
            onChange={(e) => {
              setPeriod(e.target.value as PeriodType);
              setDateOffset(0);
            }}
            className="px-3 py-1.5 text-sm border border-dark-900/10 rounded-lg bg-white font-medium"
          >
            <option value="weekly">Weekly</option>
            <option value="daily">Daily</option>
          </select>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setDateOffset(dateOffset + 1)}
              className="px-2 py-1.5 text-sm border border-dark-900/10 rounded-lg bg-white hover:bg-gray-50 cursor-pointer"
            >
              &larr;
            </button>
            <span className="px-2 text-sm font-medium text-dark-900 min-w-[100px] text-center">
              {report
                ? `${formatDate(report.period_start)} — ${formatDate(report.period_end)}`
                : formatDate(dateStr)}
            </span>
            <button
              onClick={() => setDateOffset(Math.max(0, dateOffset - 1))}
              disabled={dateOffset === 0}
              className="px-2 py-1.5 text-sm border border-dark-900/10 rounded-lg bg-white hover:bg-gray-50 disabled:opacity-30 cursor-pointer disabled:cursor-default"
            >
              &rarr;
            </button>
          </div>
          <button
            onClick={() => generateMutation.mutate()}
            disabled={generateMutation.isPending}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 disabled:opacity-50 cursor-pointer disabled:cursor-default"
          >
            {generateMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            {report ? "Regenerate" : "Generate"}
          </button>
        </div>
      </div>

      {generateError && (
        <div className="flex items-center gap-2 px-3 py-2 text-sm font-medium text-red-700 bg-red-50 border border-red-200 rounded-lg">
          <AlertTriangle className="h-4 w-4 flex-shrink-0" />
          {generateError}
        </div>
      )}

      {isLoading ? (
        <div className="flex items-center justify-center h-64 text-dark-600/50">
          <Loader2 className="h-5 w-5 animate-spin mr-2" /> Loading insights...
        </div>
      ) : !report ? (
        <EmptyState totalSummaries={stats?.total_summaries ?? 0} />
      ) : (
        <div className="space-y-6">
          {/* Headline Narrative — bullet-style highlights */}
          <div className="bg-gradient-to-br from-amber-50 to-vanilla-50 border border-amber-200/50 rounded-xl p-6 shadow-sm">
            <div className="flex items-start gap-3">
              <Sparkles className="h-5 w-5 text-amber-500 mt-0.5 shrink-0" />
              <div>
                <h2 className="text-sm font-semibold text-dark-900 mb-2">
                  Summary
                </h2>
                <NarrativeHighlights text={report.headline_narrative} />
              </div>
            </div>
          </div>

          {/* Stats Row — unified icon treatment with color accents */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <StatCard
              label="Sessions"
              value={report.sessions_analyzed}
              icon={Users}
              color="text-dark-900"
              accentBg="bg-sky-50"
            />
            <StatCard
              label="Issues"
              value={report.issues_found}
              icon={AlertTriangle}
              color="text-dark-900"
              accentBg="bg-violet-50"
            />
            <StatCard
              label="Frustrated"
              value={
                (sentimentBreakdown.frustrated || 0) +
                (sentimentBreakdown.blocked || 0)
              }
              icon={Frown}
              color="text-red-600"
              accentBg="bg-red-50"
            />
            <StatCard
              label="Abandoned"
              value={outcomeBreakdown.abandoned || 0}
              icon={LogOut}
              color="text-amber-600"
              accentBg="bg-amber-50"
            />
          </div>

          {/* Top Friction Points — left border by type, visual weight by impact */}
          {sortedFrictionPoints.length > 0 && (
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-dark-900/5">
                <h2 className="text-sm font-semibold text-dark-900 flex items-center gap-2">
                  <Zap className="h-4 w-4 text-amber-500" />
                  Top Friction Points
                </h2>
              </div>
              <div className="divide-y divide-dark-900/5">
                {sortedFrictionPoints.map((fp: any, i: number) => {
                  const isHighImpact =
                    fp.users_affected >= maxUsersAffected * 0.6;
                  return (
                    <div
                      key={i}
                      className={`px-5 py-4 border-l-4 ${frictionBorderColor(fp.friction_type)} ${isHighImpact ? "bg-gray-50/50" : ""}`}
                    >
                      <div className="flex items-start justify-between">
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 mb-1 flex-wrap">
                            <span
                              className="text-xs bg-gray-100 px-2 py-0.5 rounded font-medium text-gray-700"
                              title={fp.page}
                            >
                              {humanizePagePath(fp.page)}
                            </span>
                            <ChangeIndicator
                              change={fp.change_vs_previous}
                            />
                          </div>
                          <p
                            className={`text-sm text-dark-900 ${isHighImpact ? "font-medium" : ""}`}
                          >
                            {fp.description}
                          </p>
                          <div className="flex items-center gap-3 mt-1.5">
                            <span className="text-xs text-dark-600/60 flex items-center gap-0.5">
                              <Users className="h-3 w-3" />
                              {fp.users_affected} users
                            </span>
                            {fp.friction_type && (
                              <span className="text-xs text-dark-600/60 bg-gray-50 px-1.5 py-0.5 rounded">
                                {fp.friction_type.replace(/_/g, " ")}
                              </span>
                            )}
                            {/* Impact bar */}
                            <div className="flex-1 max-w-[80px]">
                              <div className="h-1 bg-gray-100 rounded-full overflow-hidden">
                                <div
                                  className="h-full bg-amber-400 rounded-full"
                                  style={{
                                    width: `${Math.round((fp.users_affected / maxUsersAffected) * 100)}%`,
                                  }}
                                />
                              </div>
                            </div>
                          </div>
                        </div>
                      </div>
                      {fp.session_ids && (
                        <SessionDrawer
                          sessionIds={fp.session_ids}
                          projectId={project.id}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Drop-off Highlights */}
          {report.drop_off_highlights?.length > 0 && (
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-dark-900/5">
                <h2 className="text-sm font-semibold text-dark-900 flex items-center gap-2">
                  <TrendingDown className="h-4 w-4 text-red-500" />
                  Drop-off Highlights
                </h2>
              </div>
              <div className="divide-y divide-dark-900/5">
                {report.drop_off_highlights.map((d: any, i: number) => (
                  <div
                    key={i}
                    className="px-5 py-4 border-l-4 border-l-red-300"
                  >
                    <div className="flex items-start justify-between">
                      <div className="min-w-0 flex-1">
                        <span
                          className="text-xs bg-red-50 text-red-700 px-2 py-0.5 rounded font-medium"
                          title={d.page}
                        >
                          {humanizePagePath(d.page)}
                        </span>
                        <p className="text-sm text-dark-900 mt-1.5">
                          {d.description}
                        </p>
                        <span className="text-xs text-dark-600/60 mt-1 inline-flex items-center gap-0.5">
                          <Users className="h-3 w-3" />
                          {d.users_affected} users
                        </span>
                      </div>
                    </div>
                    {d.session_ids && (
                      <SessionDrawer
                        sessionIds={d.session_ids}
                        projectId={project.id}
                      />
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Critical Issues */}
          {report.critical_issues?.length > 0 && (
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-dark-900/5">
                <h2 className="text-sm font-semibold text-dark-900 flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-red-500" />
                  Critical Issues
                </h2>
              </div>
              <div className="divide-y divide-dark-900/5">
                {report.critical_issues.map((issue: any, i: number) => (
                  <div
                    key={i}
                    className="px-5 py-3 flex items-center justify-between"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <SeverityDot severity={issue.severity} />
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-dark-900 truncate">
                          {issue.title}
                        </div>
                        <div className="text-xs text-dark-600/60 mt-0.5">
                          {issue.type?.replace(/_/g, " ")} ·{" "}
                          {issue.occurrence_count} occurrences ·{" "}
                          {issue.users_affected} users
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
