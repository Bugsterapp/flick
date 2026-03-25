"use client";

import { useEffect, useMemo, useState, useRef, useCallback, memo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import {
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  Filter,
  Loader2,
  Network,
  Play,
} from "lucide-react";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function phaseLabel(phase?: string): string {
  const labels: Record<string, string> = {
    queued: "Queued",
    event_discovery: "Discovering sessions",
    event_summarisation: "Summarizing sessions",
    event_summarisation_and_validation: "Summarizing & validating sessions",
    pattern_extraction: "Extracting patterns",
    completed: "Completed",
    failed: "Failed",
  };
  return labels[phase || ""] || "Processing";
}

const SEVERITY_RANK: Record<string, number> = {
  critical: 3,
  warning: 2,
  info: 1,
};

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

const EXAMPLES_PER_PAGE = 4;

// ---------------------------------------------------------------------------
// Filter types
// ---------------------------------------------------------------------------

type SeverityFilterKey = "all" | "critical" | "warning" | "info";
type TypeFilterKey = "all" | "abandonment" | "confusion" | "exception";

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function DashboardPage() {
  const project = useProject();
  const { isAuthenticated, isAdmin } = useDashboardAuth();
  const queryClient = useQueryClient();
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [sessionCount, setSessionCount] = useState(25);
  const [toast, setToast] = useState("");
  const [severityFilter, setSeverityFilter] = useState<SeverityFilterKey>("all");
  const [typeFilter, setTypeFilter] = useState<TypeFilterKey>("all");
  const [expandedPattern, setExpandedPattern] = useState<string | null>(null);

  const [showSeverityMenu, setShowSeverityMenu] = useState(false);
  const [showTypeMenu, setShowTypeMenu] = useState(false);
  const severityRef = useRef<HTMLDivElement>(null);
  const typeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (severityRef.current && !severityRef.current.contains(event.target as Node)) {
        setShowSeverityMenu(false);
      }
      if (typeRef.current && !typeRef.current.contains(event.target as Node)) {
        setShowTypeMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Reset selection when project changes
  useEffect(() => {
    setSelectedReportId(null);
    setExpandedPattern(null);
  }, [project?.id]);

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

  // Analysis runs (admin only)
  const { data: runs = [] } = useQuery({
    queryKey: ["analysis-runs", project?.id],
    queryFn: () => eventAnalysis.runs(project.id),
    enabled: !!project?.id && isAuthenticated && isAdmin,
    refetchInterval: (query) => {
      const data = query.state.data as any[] | undefined;
      return data?.some((r: any) => r.status === "running") ? 3000 : false;
    },
  });

  const latestRun = runs[0];
  const isRunning = latestRun?.status === "running";

  const startAnalysis = useMutation({
    mutationFn: () =>
      eventAnalysis.start(project.id, sessionCount, false),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["analysis-runs"] });
    },
    onError: (err: any) => {
      const detail = err?.detail;
      if (typeof detail === "object" && detail?.remaining_seconds != null) {
        const mins = Math.floor(detail.remaining_seconds / 60);
        const secs = detail.remaining_seconds % 60;
        setToast(`Analysis in progress. Try again in ${mins}m ${secs}s.`);
      } else {
        setToast(`Error: ${err.message || "Failed to start analysis"}`);
      }
      setTimeout(() => setToast(""), 6000);
    },
  });

  // Derived data
  const patterns: any[] = selectedReport?.patterns?.patterns || [];
  const sessionsAnalyzed = selectedReport?.sessions_analyzed || 0;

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

  const handleTogglePattern = useCallback((patternId: string) => {
    setExpandedPattern((prev) => (prev === patternId ? null : patternId));
  }, []);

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
        <h3 className="text-sm font-medium text-dark-900">No issues found yet</h3>
        <p className="text-xs text-dark-600/60 mt-1 max-w-xs">
          Run an Event Summary analysis with 5+ sessions to generate cross-session
          issue reports.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {/* Header */}
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-dark-900 text-white px-4 py-2.5 rounded-lg shadow-lg text-sm font-medium">
          {toast}
        </div>
      )}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Active Issues</h1>
          <p className="text-sm text-dark-600 mt-0.5">
            Cross-session issues extracted from event-based analysis
          </p>
        </div>
        {isAdmin && (
          isRunning ? (
            <div className="flex items-center gap-3 border border-dark-900/10 rounded-lg px-3 py-1.5 bg-vanilla-100">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-500 shrink-0" />
              <div className="min-w-[160px]">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-[10px] font-mono font-medium text-dark-900 uppercase tracking-wider">
                    {phaseLabel(latestRun?.current_phase)}
                  </span>
                  <span className="text-[10px] font-mono font-semibold text-dark-600/70">
                    {latestRun?.sessions_processed}/{latestRun?.sessions_total}
                  </span>
                </div>
                <div className="w-full h-1 bg-dark-900/5 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-sky-500 rounded-full transition-all duration-500"
                    style={{ width: `${Math.max(3, ((latestRun?.sessions_processed ?? 0) / Math.max(1, latestRun?.sessions_total ?? 1)) * 100)}%` }}
                  />
                </div>
              </div>
            </div>
          ) : (
            <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
              <input
                type="number"
                min={1}
                max={500}
                value={sessionCount}
                onChange={(e) => setSessionCount(Math.max(1, Math.min(500, Number(e.target.value) || 1)))}
                className="w-[52px] px-2 py-1.5 text-xs font-mono font-medium text-dark-900 text-center bg-white outline-none border-r border-dark-900/10 focus:bg-vanilla-100 transition-colors [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
              />
              <button
                onClick={() => startAnalysis.mutate()}
                disabled={startAnalysis.isPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-dark-900 text-white hover:bg-sky-500 disabled:opacity-50 transition-colors"
              >
                {startAnalysis.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5 fill-current" />
                )}
                Analyze
              </button>
            </div>
          )
        )}
      </div>

      {/* Toolbar: Filters */}
      {reports.length > 0 && (
        <div className="shrink-0 flex items-center gap-3 px-6 md:px-10 py-3 bg-white border-b border-dark-900/10">
          <div className="relative" ref={severityRef}>
            <button
              onClick={() => {
                setShowSeverityMenu(!showSeverityMenu);
                setShowTypeMenu(false);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                severityFilter !== "all"
                  ? "bg-sky-50 border-sky-200 text-sky-700"
                  : "bg-white border-dark-900/10 text-dark-600 hover:bg-dark-900/5"
              }`}
            >
              Severity: {severityFilter === "all" ? "All" : severityFilter.charAt(0).toUpperCase() + severityFilter.slice(1)}
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {showSeverityMenu && (
              <div className="absolute top-full left-0 mt-1 w-40 bg-white border border-dark-900/10 rounded-lg shadow-lg py-1 z-50">
                {[
                  { key: "all", label: "All severities" },
                  { key: "critical", label: "Critical" },
                  { key: "warning", label: "Warning" },
                  { key: "info", label: "Info" },
                ].map((opt) => (
                  <button
                    key={opt.key}
                    onClick={() => {
                      setSeverityFilter(opt.key as SeverityFilterKey);
                      setShowSeverityMenu(false);
                    }}
                    className={`w-full text-left px-3 py-2 text-xs hover:bg-vanilla-100 transition-colors ${
                      severityFilter === opt.key ? "text-sky-600 font-semibold" : "text-dark-900"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="relative" ref={typeRef}>
            <button
              onClick={() => {
                setShowTypeMenu(!showTypeMenu);
                setShowSeverityMenu(false);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                typeFilter !== "all"
                  ? "bg-sky-50 border-sky-200 text-sky-700"
                  : "bg-white border-dark-900/10 text-dark-600 hover:bg-dark-900/5"
              }`}
            >
              Type: {typeFilter === "all" ? "All" : typeFilter.charAt(0).toUpperCase() + typeFilter.slice(1)}
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {showTypeMenu && (
              <div className="absolute top-full left-0 mt-1 w-40 bg-white border border-dark-900/10 rounded-lg shadow-lg py-1 z-50">
                {[
                  { key: "all", label: "All types" },
                  { key: "abandonment", label: "Abandonment" },
                  { key: "confusion", label: "Confusion" },
                  { key: "exception", label: "Exception" },
                ].map((opt) => (
                  <button
                    key={opt.key}
                    onClick={() => {
                      setTypeFilter(opt.key as TypeFilterKey);
                      setShowTypeMenu(false);
                    }}
                    className={`w-full text-left px-3 py-2 text-xs hover:bg-vanilla-100 transition-colors ${
                      typeFilter === opt.key ? "text-sky-600 font-semibold" : "text-dark-900"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {(reportLoading || (reports.length > 0 && !selectedReportId)) ? (
          <div className="flex items-center justify-center h-48">
            <Loader2 className="h-6 w-6 animate-spin text-dark-600/40" />
          </div>
        ) : (
          <div className="max-w-[1400px] mx-auto w-full">
            {sortedPatterns.length === 0 ? (
              <div className="text-center py-12 text-sm text-dark-600/60">
                No issues match the current filter.
              </div>
            ) : (
              <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
                <div className="grid grid-cols-[1fr_100px_120px_60px_24px] gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
                  <span className="text-xs font-medium text-dark-600/70 pl-2">
                    Issue
                  </span>
                  <span className="text-xs font-medium text-dark-600/70 text-center">
                    Severity
                  </span>
                  <span className="text-xs font-medium text-dark-600/70 text-center">
                    Issue type
                  </span>
                  <span className="text-xs font-medium text-dark-600/70 text-center">
                    Users
                  </span>
                  <div className="w-6" />
                </div>
                <div className="divide-y divide-dark-900/5">
                  {sortedPatterns.map((pattern: any) => (
                    <PatternCard
                      key={pattern.pattern_id}
                      pattern={pattern}
                      sessionsAnalyzed={sessionsAnalyzed}
                      reportId={selectedReportId!}
                      isExpanded={expandedPattern === pattern.pattern_id}
                      onToggle={handleTogglePattern}
                    />
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// PatternCard
// ---------------------------------------------------------------------------

const PatternCard = memo(function PatternCard({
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
  onToggle: (patternId: string) => void;
}) {
  const [examplesShown, setExamplesShown] = useState(EXAMPLES_PER_PAGE);
  const examples: any[] = pattern.examples || [];

  // Calculate unique users (by distinct_id) across examples for this pattern
  const uniqueUsers = useMemo(() => {
    const users = new Set<string>();
    for (const ex of examples) {
      const uid = ex.person_display || ex.distinct_id || ex.session_id;
      if (uid) users.add(uid);
    }
    return users.size;
  }, [examples]);

  return (
    <div className="group border-b border-dark-900/5 last:border-0 hover:bg-vanilla-200/50 transition-colors">
      <div
        className="grid grid-cols-[1fr_100px_120px_60px_24px] gap-4 items-center px-4 py-3 cursor-pointer"
        onClick={() => onToggle(pattern.pattern_id)}
      >
        <div className="min-w-0 flex flex-col pl-2">
          <h3 className="text-sm font-medium text-dark-900 truncate">
            {pattern.name}
          </h3>
          <span className="text-[11px] text-dark-600/70 font-mono truncate mt-0.5">
            {pattern.description || "No description"}
          </span>
        </div>

        <div className="flex justify-center">
          <SeverityBadge severity={pattern.severity} />
        </div>

        <div className="flex justify-center">
          {pattern.pattern_type ? (
            <TypeBadge type={pattern.pattern_type} />
          ) : (
            <span className="text-xs text-dark-600/40">-</span>
          )}
        </div>

        <span className="text-[11px] font-mono text-dark-900 text-center">
          {uniqueUsers}
        </span>

        <div className="flex justify-end transition-opacity">
          <ChevronRight
            className={cn(
              "h-4 w-4 text-dark-400 transition-transform duration-200",
              isExpanded && "rotate-90 text-dark-900"
            )}
          />
        </div>
      </div>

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
});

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
            className="w-full text-left p-3 bg-white rounded-lg border border-dark-900/10 hover:bg-vanilla-100 transition-all group"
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
                    className="inline-flex items-center gap-1 text-[10px] font-medium text-dark-600 hover:text-dark-900 transition-colors"
                  >
                    <ExternalLink className="h-3 w-3" />
                    Replay
                  </a>
                )}
                <ChevronRight className="h-4 w-4 text-dark-600/30 group-hover:text-dark-900 transition-colors" />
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
      </div>
    </div>
  );
}
