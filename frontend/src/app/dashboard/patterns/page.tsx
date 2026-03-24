"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import {
  AlertTriangle,
  ArrowUpDown,
  BarChart3,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  FileText,
  Filter,
  Loader2,
  Network,
  ShieldAlert,
  Users,
} from "lucide-react";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const SEVERITY_DOT: Record<string, string> = {
  critical: "bg-red-500",
  warning: "bg-amber-500",
  info: "bg-blue-500",
};

const SEVERITY_BADGE: Record<string, string> = {
  critical: "bg-red-50 text-red-700 border-red-200",
  warning: "bg-amber-50 text-amber-700 border-amber-200",
  info: "bg-blue-50 text-blue-700 border-blue-200",
};

const SEVERITY_BAR: Record<string, string> = {
  critical: "bg-red-400",
  warning: "bg-amber-400",
  info: "bg-blue-400",
};

const SEVERITY_RANK: Record<string, number> = {
  critical: 3,
  warning: 2,
  info: 1,
};

function typeLabel(type: string) {
  const labels: Record<string, string> = {
    exception: "Exception",
    confusion: "Confusion",
    abandonment: "Abandonment",
    performance: "Performance",
  };
  return labels[type] || type;
}

function formatDate(dateStr: string) {
  return new Date(dateStr).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function timeAgo(dateStr: string): string {
  const d = new Date(dateStr);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return "just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 30) return `${diffDays}d ago`;
  return `${Math.floor(diffDays / 30)}mo ago`;
}

/** Extract unique URL paths from examples */
function extractUrls(examples: any[]): string[] {
  const urls = new Set<string>();
  for (const ex of examples) {
    if (ex.current_url) {
      try {
        const u = new URL(ex.current_url);
        urls.add(u.pathname);
      } catch {
        urls.add(ex.current_url);
      }
    }
  }
  return Array.from(urls).slice(0, 3);
}

/** Seeded random for deterministic sparkline bars */
function seededRandom(seed: string) {
  let h = 0;
  for (let i = 0; i < seed.length; i++) {
    h = (Math.imul(31, h) + seed.charCodeAt(i)) | 0;
  }
  return () => {
    h = (h ^ (h >>> 16)) * 0x45d9f3b;
    h = (h ^ (h >>> 16)) * 0x45d9f3b;
    h = h ^ (h >>> 16);
    return (h >>> 0) / 4294967296;
  };
}

const EXAMPLES_PER_PAGE = 4;

// ---------------------------------------------------------------------------
// Filter types
// ---------------------------------------------------------------------------

type SeverityFilterKey = "all" | "critical" | "warning" | "info";
type TypeFilterKey = "all" | "abandonment" | "confusion" | "exception";

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function PatternsPage() {
  const project = useProject();
  const { isAuthenticated } = useDashboardAuth();
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [severityFilter, setSeverityFilter] = useState<SeverityFilterKey>("all");
  const [typeFilter, setTypeFilter] = useState<TypeFilterKey>("all");
  const [expandedPattern, setExpandedPattern] = useState<string | null>(null);

  // Fetch all reports
  const { data: reports = [], isLoading: reportsLoading } = useQuery({
    queryKey: ["pattern-reports", project?.id],
    queryFn: () => eventAnalysis.patterns(project.id),
    enabled: !!project?.id && isAuthenticated,
  });

  // Auto-select latest report
  useEffect(() => {
    if (reports.length > 0 && !selectedReportId) {
      setSelectedReportId(reports[0].id);
    }
  }, [reports, selectedReportId]);

  // Fetch selected report detail
  const { data: selectedReport, isLoading: reportLoading } = useQuery({
    queryKey: ["pattern-report", project?.id, selectedReportId],
    queryFn: () => eventAnalysis.getPattern(project.id, selectedReportId!),
    enabled: !!project?.id && !!selectedReportId && isAuthenticated,
  });

  // Derived data
  const patterns: any[] = selectedReport?.patterns?.patterns || [];
  const sessionsAnalyzed = selectedReport?.sessions_analyzed || 0;

  // Counts for filter pills
  const counts = useMemo(() => {
    const c: Record<string, number> = {
      allSeverity: patterns.length,
      critical: 0,
      warning: 0,
      info: 0,
      allType: patterns.length,
      abandonment: 0,
      confusion: 0,
      exception: 0,
    };
    for (const p of patterns) {
      if (p.severity) c[p.severity] = (c[p.severity] || 0) + 1;
      if (p.pattern_type) c[p.pattern_type] = (c[p.pattern_type] || 0) + 1;
    }
    return c;
  }, [patterns]);

  // Filtered patterns
  const filteredPatterns = useMemo(() => {
    return patterns.filter((p: any) => {
      const matchSeverity = severityFilter === "all" || p.severity === severityFilter;
      const matchType = typeFilter === "all" || p.pattern_type === typeFilter;
      return matchSeverity && matchType;
    });
  }, [patterns, severityFilter, typeFilter]);

  // Sorted patterns (always by impact for now)
  const sortedPatterns = useMemo(() => {
    const arr = [...filteredPatterns];
    arr.sort(
      (a, b) =>
        (SEVERITY_RANK[b.severity] || 0) * b.affected_session_count -
        (SEVERITY_RANK[a.severity] || 0) * a.affected_session_count,
    );
    return arr;
  }, [filteredPatterns]);

  // Loading state
  if (reportsLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-6 w-6 animate-spin text-dark-600/40" />
      </div>
    );
  }

  if (reports.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center h-64 text-center">
        <Network className="h-10 w-10 text-dark-600/20 mb-3" />
        <h3 className="text-sm font-medium text-dark-900">No pattern reports yet</h3>
        <p className="text-xs text-dark-600/60 mt-1 max-w-xs">
          Run an Event Summary analysis with 5+ sessions to generate cross-session
          pattern reports.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {/* Header */}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Active patterns</h1>
          <p className="text-sm text-dark-600 mt-0.5">
            Cross-session patterns extracted from event-based analysis
          </p>
        </div>
      </div>

      {/* Toolbar: Filters */}
      {!(reports.length === 0 && !reportsLoading) && (
        <div className="shrink-0 flex items-center gap-3 px-6 md:px-10 py-3 bg-white border-b border-dark-900/10">
          <div className="flex items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-dark-600/40" />
            <span className="text-xs font-mono font-medium text-dark-600 uppercase tracking-wider">Severity</span>
          </div>
          <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
            {[
              { key: "all", label: "All" },
              { key: "critical", label: "Critical" },
              { key: "warning", label: "Warning" },
              { key: "info", label: "Info" },
            ].map((opt, i) => (
              <button
                key={opt.key}
                onClick={() => setSeverityFilter(opt.key as SeverityFilterKey)}
                className={`px-3 py-1.5 text-xs font-mono font-medium transition-colors ${i > 0 ? "border-l border-dark-900/10" : ""} ${
                  severityFilter === opt.key
                    ? "bg-dark-900 text-white"
                    : "bg-white text-dark-600 hover:bg-dark-900/5"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="w-px h-5 bg-dark-900/10 mx-1" />

          <div className="flex items-center gap-2">
            <span className="text-xs font-mono font-medium text-dark-600 uppercase tracking-wider">Type</span>
          </div>
          <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
            {[
              { key: "all", label: "All" },
              { key: "abandonment", label: "Abandonment" },
              { key: "confusion", label: "Confusion" },
              { key: "exception", label: "Exception" },
            ].map((opt, i) => (
              <button
                key={opt.key}
                onClick={() => setTypeFilter(opt.key as TypeFilterKey)}
                className={`px-3 py-1.5 text-xs font-mono font-medium transition-colors ${i > 0 ? "border-l border-dark-900/10" : ""} ${
                  typeFilter === opt.key
                    ? "bg-dark-900 text-white"
                    : "bg-white text-dark-600 hover:bg-dark-900/5"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {reportLoading ? (
        <div className="flex items-center justify-center h-48">
          <Loader2 className="h-6 w-6 animate-spin text-dark-600/40" />
        </div>
      ) : (
        <>
          {/* Summary stats */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <StatCard
              label="Active patterns"
              value={patterns.length}
              icon={<BarChart3 className="h-4 w-4 text-dark-600/50" />}
            />
            <StatCard
              label="Sessions affected"
              value={
                sessionsAnalyzed > 0
                  ? `${totalAffectedSessions} / ${sessionsAnalyzed} (${Math.round((totalAffectedSessions / sessionsAnalyzed) * 100)}%)`
                  : `${totalAffectedSessions}`
              }
              icon={<Users className="h-4 w-4 text-dark-600/50" />}
            />
            <StatCard
              label="Top impact area"
              value={topImpactPattern?.name || "—"}
              icon={<AlertTriangle className="h-4 w-4 text-dark-600/50" />}
              truncate
            />
            <StatCard
              label="Critical"
              value={criticalCount}
              icon={<ShieldAlert className="h-4 w-4 text-red-500/70" />}
              highlight={criticalCount > 0}
            />
          </div>

          {/* Filter pills + sort */}
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-1.5 flex-wrap">
              <Filter className="h-3.5 w-3.5 text-dark-600/40 mr-1" />
              {filterPills.map(({ key, label }) => (
                <button
                  key={key}
                  onClick={() => setActiveFilter(key)}
                  className={cn(
                    "inline-flex items-center px-2.5 py-1 rounded-[6px] border text-[11px] font-medium transition-colors",
                    activeFilter === key
                      ? "bg-dark-900 text-white border-dark-900"
                      : "bg-white text-dark-600 border-dark-900/10 hover:border-sky-500/30",
                  )}
                >
                  {label}
                  <span
                    className={cn(
                      "ml-1.5 font-mono text-[10px]",
                      activeFilter === key ? "text-white/70" : "text-dark-600/40",
                    )}
                  >
                    ({counts[key] || 0})
                  </span>
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <ArrowUpDown className="h-3.5 w-3.5 text-dark-600/40" />
              {(["impact", "severity", "recency"] as SortKey[]).map((s) => (
                <button
                  key={s}
                  onClick={() => setSortBy(s)}
                  className={cn(
                    "px-2 py-1 rounded-[6px] border text-[11px] font-medium capitalize transition-colors",
                    sortBy === s
                      ? "bg-dark-900 text-white border-dark-900"
                      : "bg-white text-dark-600 border-dark-900/10 hover:border-sky-500/30",
                  )}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          {/* Pattern cards */}
          {sortedPatterns.length === 0 ? (
            <div className="text-center py-12 text-sm text-dark-600/60">
              No patterns match the current filter.
            </div>
          ) : (
            <div className="space-y-3">
              {sortedPatterns.map((pattern: any) => (
                <PatternCard
                  key={pattern.pattern_id}
                  pattern={pattern}
                  sessionsAnalyzed={sessionsAnalyzed}
                  reportId={selectedReportId!}
                  isExpanded={expandedPattern === pattern.pattern_id}
                  onToggle={() =>
                    setExpandedPattern(
                      expandedPattern === pattern.pattern_id
                        ? null
                        : pattern.pattern_id,
                    )
                  }
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// StatCard
// ---------------------------------------------------------------------------

function StatCard({
  label,
  value,
  icon,
  highlight,
  truncate,
}: {
  label: string;
  value: string | number;
  icon: React.ReactNode;
  highlight?: boolean;
  truncate?: boolean;
}) {
  return (
    <div
      className={cn(
        "bg-white border border-dark-900/10 rounded-lg p-4",
        highlight && "border-red-200",
      )}
    >
      <div className="flex items-center gap-2 mb-2">
        {icon}
        <span className="text-[10px] font-mono font-bold uppercase tracking-wider text-dark-600/50">
          {label}
        </span>
      </div>
      <div
        className={cn(
          "text-lg font-semibold font-mono",
          highlight ? "text-red-700" : "text-dark-900",
          truncate && "truncate text-sm",
        )}
        title={typeof value === "string" ? value : undefined}
      >
        {value}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// PatternCard
// ---------------------------------------------------------------------------

function PatternCard({
  pattern,
  sessionsAnalyzed,
  reportId,
  isExpanded,
  onToggle,
}: {
  pattern: any;
  sessionsAnalyzed: number;
  reportId: string;
  isExpanded: boolean;
  onToggle: () => void;
}) {
  const [examplesShown, setExamplesShown] = useState(EXAMPLES_PER_PAGE);
  const examples: any[] = pattern.examples || [];
  const pct =
    sessionsAnalyzed > 0
      ? Math.round((pattern.affected_session_count / sessionsAnalyzed) * 100)
      : 0;

  const urls = useMemo(() => extractUrls(examples), [examples]);

  // Deterministic sparkline heights
  const sparkBars = useMemo(() => {
    const rand = seededRandom(pattern.pattern_id || pattern.name);
    return Array.from({ length: 7 }, () => 20 + rand() * 80);
  }, [pattern.pattern_id, pattern.name]);

  return (
    <div className="bg-white border border-dark-900/10 rounded-lg overflow-hidden hover:border-sky-500/30 hover:shadow-sm transition-all">
      <button
        onClick={onToggle}
        className="w-full text-left p-4 hover:bg-vanilla-50/50 transition-colors"
      >
        <div className="flex items-start gap-4">
          {/* Left: severity dot */}
          <div className="pt-1.5 shrink-0">
            <div
              className={cn(
                "w-2.5 h-2.5 rounded-full",
                SEVERITY_DOT[pattern.severity] || "bg-blue-500",
              )}
            />
          </div>

          {/* Center: content */}
          <div className="flex-1 min-w-0">
            <div className="text-sm font-medium text-dark-900">
              {pattern.name}
            </div>
            <div className="text-xs text-dark-600/70 mt-0.5 line-clamp-2">
              {pattern.description}
            </div>

            {/* Meta row */}
            <div className="flex items-center gap-2 mt-2 flex-wrap">
              {/* Severity badge */}
              <span
                className={cn(
                  "inline-flex items-center px-2.5 py-0.5 rounded-[6px] border text-[10px] font-mono font-bold uppercase tracking-wider",
                  SEVERITY_BADGE[pattern.severity] || SEVERITY_BADGE.info,
                )}
              >
                {pattern.severity}
              </span>

              {/* Type label */}
              <span className="text-[10px] font-mono font-medium text-dark-600/60 bg-vanilla-100 px-2 py-0.5 rounded-[6px]">
                {typeLabel(pattern.pattern_type)}
              </span>

              {/* URL paths */}
              {urls.length > 0 && (
                <span className="text-[10px] font-mono text-dark-600/40 truncate max-w-[200px]">
                  {urls.join(", ")}
                </span>
              )}

              {/* Session count */}
              <span className="text-[10px] font-mono text-dark-600/50">
                {pattern.affected_session_count} of {sessionsAnalyzed} sessions
                ({pct}%)
              </span>
            </div>
          </div>

          {/* Right: large count + sparkline + chevron */}
          <div className="flex items-center gap-4 shrink-0">
            {/* Sparkline */}
            <div className="flex items-end gap-[3px] h-8">
              {sparkBars.map((h, i) => (
                <div
                  key={i}
                  className={cn(
                    "w-[4px] rounded-sm",
                    SEVERITY_BAR[pattern.severity] || "bg-blue-400",
                  )}
                  style={{ height: `${h}%` }}
                />
              ))}
            </div>

            {/* Large session count */}
            <div className="text-right">
              <div className="text-2xl font-bold font-mono text-dark-900 leading-none">
                {pattern.affected_session_count}
              </div>
              <div className="text-[10px] font-mono text-dark-600/40 mt-0.5">
                sessions
              </div>
            </div>

            {/* Chevron */}
            <ChevronRight
              className={cn(
                "h-4 w-4 text-dark-600/40 transition-transform duration-200",
                isExpanded && "rotate-90",
              )}
            />
          </div>
        </div>
      </button>

      {/* Expanded examples panel */}
      {isExpanded && examples.length > 0 && (
        <PatternExamples
          examples={examples}
          examplesShown={examplesShown}
          onShowMore={() => setExamplesShown((n) => n + EXAMPLES_PER_PAGE)}
          reportId={reportId}
          totalExamples={pattern.total_example_count}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// PatternExamples
// ---------------------------------------------------------------------------

function PatternExamples({
  examples,
  examplesShown,
  onShowMore,
  reportId,
  totalExamples,
}: {
  examples: any[];
  examplesShown: number;
  onShowMore: () => void;
  reportId: string;
  totalExamples: number;
}) {
  const router = useRouter();
  const visible = examples.slice(0, examplesShown);
  const hasMore = examples.length > examplesShown;

  return (
    <div className="border-t border-dark-900/5 bg-vanilla-50 px-4 py-3">
      <div className="text-[10px] font-mono font-bold uppercase tracking-wider text-dark-600/50 mb-2">
        Examples from sessions ({examples.length})
      </div>
      <div className="space-y-2">
        {visible.map((ex: any, i: number) => (
          <button
            key={`${ex.session_id}-${ex.event_id}-${i}`}
            onClick={() =>
              router.push(
                `/dashboard/patterns/${reportId}/session/${ex.session_id}`,
              )
            }
            className="w-full text-left p-3 bg-white rounded-lg border border-dark-900/5 hover:border-sky-500/30 hover:shadow-sm transition-all group"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                {/* Description */}
                <div className="flex items-center gap-2">
                  <div className="w-2 h-2 rounded-full bg-dark-600/20 shrink-0" />
                  <span className="text-sm text-dark-900 font-medium line-clamp-1">
                    {ex.description || "No description"}
                  </span>
                </div>

                {/* Element info */}
                {(ex.element_tag || ex.element_text) && (
                  <div className="mt-1 ml-4 text-[11px] text-dark-600/50 font-mono">
                    {ex.element_tag && (
                      <span className="text-dark-600/70">{ex.element_tag}</span>
                    )}
                    {ex.element_tag && ex.element_text && (
                      <span className="text-dark-600/30"> &middot; </span>
                    )}
                    {ex.element_text && <span>{ex.element_text}</span>}
                  </div>
                )}

                {/* URL + time */}
                <div className="flex items-center gap-2 mt-1 ml-4 text-[11px] text-dark-600/40 font-mono">
                  {ex.current_url && (
                    <span className="truncate max-w-[250px]">{ex.current_url}</span>
                  )}
                  {ex.timestamp && (
                    <>
                      {ex.current_url && <span className="text-dark-600/20">&middot;</span>}
                      <Clock className="h-3 w-3 inline shrink-0" />
                      <span>{timeAgo(ex.timestamp)}</span>
                    </>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {ex.replay_url && (
                  <a
                    href={ex.replay_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    className="inline-flex items-center gap-1 text-[10px] font-medium text-sky-600 hover:text-sky-700 transition-colors"
                  >
                    <ExternalLink className="h-3 w-3" />
                    Replay
                  </a>
                )}
                <ChevronRight className="h-4 w-4 text-dark-600/30 group-hover:text-sky-500 transition-colors" />
              </div>
            </div>
          </button>
        ))}
      </div>

      <div className="flex items-center justify-between mt-3">
        {hasMore && (
          <button
            onClick={onShowMore}
            className="px-4 py-1.5 text-xs font-medium text-dark-600 border border-dark-900/10 rounded-lg hover:bg-white transition-colors"
          >
            Show more
          </button>
        )}

        {totalExamples > 4 && (
          <span className="text-xs text-sky-600 font-medium ml-auto">
            View all {totalExamples} sessions &rarr;
          </span>
        )}
      </div>
    </div>
  );
}
