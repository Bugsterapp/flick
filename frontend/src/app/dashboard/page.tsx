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
  const [showExecutionModeMenu, setShowExecutionModeMenu] = useState(false);
  const [showRunMenu, setShowRunMenu] = useState(false);
  
  const [executionModeFilter, setExecutionModeFilter] = useState<string>("all");
  const [runSessionCount, setRunSessionCount] = useState<number>(25);
  const [runExecutionMode, setRunExecutionMode] = useState<string>("event_summary");
  const [runForceReprocess, setRunForceReprocess] = useState<boolean>(false);
  const [runReextractOnly, setRunReextractOnly] = useState<boolean>(false);
  
  const severityRef = useRef<HTMLDivElement>(null);
  const typeRef = useRef<HTMLDivElement>(null);
  const executionModeRef = useRef<HTMLDivElement>(null);
  const runMenuRef = useRef<HTMLDivElement>(null);

  const startAnalysis = useMutation({
    mutationFn: () => eventAnalysis.start(project!.id, runSessionCount, runForceReprocess, undefined, project?.analysis_filters ?? undefined, runExecutionMode, runReextractOnly),
    onSuccess: () => {
      setShowRunMenu(false);
      // Wait a moment then invalidate
      setTimeout(() => {
        queryClient.invalidateQueries({ queryKey: ["pattern-reports", project?.id] });
      }, 2000);
    },
  });

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (severityRef.current && !severityRef.current.contains(event.target as Node)) {
        setShowSeverityMenu(false);
      }
      if (typeRef.current && !typeRef.current.contains(event.target as Node)) {
        setShowTypeMenu(false);
      }
      if (executionModeRef.current && !executionModeRef.current.contains(event.target as Node)) {
        setShowExecutionModeMenu(false);
      }
      if (runMenuRef.current && !runMenuRef.current.contains(event.target as Node)) {
        setShowRunMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Reset selection when project or execution mode filter changes
  useEffect(() => {
    setSelectedReportId(null);
    setExpandedPattern(null);
  }, [project?.id, executionModeFilter]);

  // Fetch all reports
  const { data: reports = [], isLoading: reportsLoading } = useQuery({
    queryKey: ["pattern-reports", project?.id, executionModeFilter],
    queryFn: () => eventAnalysis.patterns(project!.id, executionModeFilter),
    enabled: !!project?.id && isAuthenticated,
  });

  const researchAgentReportIds = useMemo(
    () => reports.filter((r) => r.execution_mode === "research_agent").map((r) => r.id),
    [reports],
  );

  const latestGenericReportId = useMemo(
    () => reports.find((r) => r.execution_mode !== "research_agent")?.id ?? null,
    [reports],
  );

  // Auto-select: pick the latest generic report so both worlds are visible
  useEffect(() => {
    if (reports.length > 0 && !selectedReportId) {
      setSelectedReportId(latestGenericReportId ?? reports[0].id);
    }
  }, [reports, selectedReportId, latestGenericReportId]);

  // Fetch selected report detail (generic or whichever is selected)
  const { data: selectedReport, isLoading: reportLoading } = useQuery({
    queryKey: ["pattern-report", project?.id, selectedReportId],
    queryFn: () => eventAnalysis.getPattern(project.id, selectedReportId!),
    enabled: !!project?.id && !!selectedReportId && isAuthenticated,
  });

  // Also fetch research agent report(s) so their patterns are always visible
  const raReportId = researchAgentReportIds[0] ?? null;
  const { data: raReport } = useQuery({
    queryKey: ["pattern-report", project?.id, raReportId],
    queryFn: () => eventAnalysis.getPattern(project!.id, raReportId!),
    enabled:
      !!project?.id &&
      !!raReportId &&
      raReportId !== selectedReportId &&
      isAuthenticated,
  });

  // Build tagged pattern lists for RA and generic reports separately.
  const tag = useCallback(
    (list: any[], reportId: string) =>
      list.map((p: any) => ({ ...p, _reportId: reportId })),
    [],
  );

  const raPatterns: any[] = useMemo(() => {
    if (raReportId && raReportId === selectedReportId && selectedReport)
      return tag(selectedReport.patterns?.patterns || [], selectedReport.id);
    if (raReportId && raReport)
      return tag(raReport.patterns?.patterns || [], raReportId);
    return [];
  }, [raReportId, raReport, selectedReportId, selectedReport, tag]);

  const genericPatterns: any[] = useMemo(() => {
    if (!selectedReport || raReportId === selectedReportId) return [];
    return tag(selectedReport.patterns?.patterns || [], selectedReport.id);
  }, [selectedReport, raReportId, selectedReportId, tag]);

  const sessionsAnalyzed =
    (raReport?.sessions_analyzed || 0) +
    (selectedReport && raReportId !== selectedReportId ? selectedReport.sessions_analyzed || 0 : 0);

  const patterns = useMemo(
    () => [...raPatterns, ...genericPatterns],
    [raPatterns, genericPatterns],
  );

  const applyFilters = useCallback(
    (list: any[]) =>
      list.filter((p: any) => {
        const matchSeverity = severityFilter === "all" || p.severity === severityFilter;
        const matchType = typeFilter === "all" || p.pattern_type === typeFilter;
        return matchSeverity && matchType;
      }),
    [severityFilter, typeFilter],
  );

  const sortByImpact = useCallback(
    (list: any[]) =>
      [...list].sort(
        (a, b) =>
          (SEVERITY_RANK[b.severity] || 0) * b.affected_session_count -
          (SEVERITY_RANK[a.severity] || 0) * a.affected_session_count,
      ),
    [],
  );

  const sortedRaPatterns = useMemo(
    () => sortByImpact(applyFilters(raPatterns)),
    [raPatterns, applyFilters, sortByImpact],
  );

  const sortedGenericPatterns = useMemo(
    () => sortByImpact(applyFilters(genericPatterns)),
    [genericPatterns, applyFilters, sortByImpact],
  );

  const sortedPatterns = useMemo(
    () => [...sortedRaPatterns, ...sortedGenericPatterns],
    [sortedRaPatterns, sortedGenericPatterns],
  );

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

  const hasReports = reports.length > 0;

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
        <div className="relative" ref={runMenuRef}>
          <button
            onClick={() => setShowRunMenu(!showRunMenu)}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-semibold text-white bg-dark-900 rounded-xl hover:bg-dark-700 transition-colors active:scale-[0.97]"
          >
            Run Analysis
            <ChevronDown className="h-4 w-4 opacity-70" />
          </button>
          
          {showRunMenu && (
            <div className="absolute right-0 mt-2 w-72 bg-white border border-dark-900/10 rounded-xl shadow-xl p-4 z-50">
              <h3 className="text-sm font-semibold text-dark-900 mb-3">Start Analysis Run</h3>
              
              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-medium text-dark-600 mb-1.5">Execution Mode</label>
                  <select 
                    value={runExecutionMode}
                    onChange={(e) => setRunExecutionMode(e.target.value)}
                    className="w-full text-sm border border-dark-900/10 rounded-lg p-2 focus:outline-none focus:ring-2 focus:ring-dark-900/10 bg-white"
                  >
                    <option value="event_summary">Event Summary (LLM)</option>
                    <option value="embeddings">Embeddings + Clustering</option>
                  </select>
                </div>
                
                <div>
                  <label className="block text-xs font-medium text-dark-600 mb-1.5">Session Count</label>
                  <input 
                    type="number"
                    value={runSessionCount}
                    onChange={(e) => setRunSessionCount(parseInt(e.target.value, 10) || 25)}
                    className="w-full text-sm border border-dark-900/10 rounded-lg p-2 focus:outline-none focus:ring-2 focus:ring-dark-900/10 bg-white"
                    min="1"
                    max="500"
                  />
                </div>

                <label className="flex items-center gap-2.5 cursor-pointer">
                  <button
                    type="button"
                    role="switch"
                    aria-checked={runForceReprocess}
                    onClick={() => setRunForceReprocess(!runForceReprocess)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                      runForceReprocess ? "bg-sky-500" : "bg-vanilla-200"
                    }`}
                  >
                    <span
                      className={`pointer-events-none inline-block h-3.5 w-3.5 mt-[1px] ml-[1px] rounded-full bg-white shadow-sm ring-1 ring-dark-900/5 transition-transform ${
                        runForceReprocess ? "translate-x-[14px]" : "translate-x-0"
                      }`}
                    />
                  </button>
                  <span className="text-xs font-medium text-dark-600">Re-analyze existing sessions</span>
                </label>

                <label className="flex items-center gap-2.5 cursor-pointer">
                  <button
                    type="button"
                    role="switch"
                    aria-checked={runReextractOnly}
                    onClick={() => setRunReextractOnly(!runReextractOnly)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                      runReextractOnly ? "bg-sky-500" : "bg-vanilla-200"
                    }`}
                  >
                    <span
                      className={`pointer-events-none inline-block h-3.5 w-3.5 mt-[1px] ml-[1px] rounded-full bg-white shadow-sm ring-1 ring-dark-900/5 transition-transform ${
                        runReextractOnly ? "translate-x-[14px]" : "translate-x-0"
                      }`}
                    />
                  </button>
                  <span className="text-xs font-medium text-dark-600">Use latest summaries (skip re-summarization)</span>
                </label>
                
                {startAnalysis.isSuccess && (
                  <div className="px-3 py-2 bg-green-50 border border-green-200 rounded-lg text-xs text-green-700 font-medium">
                    Analysis started. Results will appear shortly.
                  </div>
                )}
                
                <button
                  onClick={() => startAnalysis.mutate()}
                  disabled={startAnalysis.isPending}
                  className="w-full inline-flex justify-center items-center gap-2 px-4 py-2 text-sm font-semibold text-white bg-dark-900 rounded-lg hover:bg-dark-700 transition-colors disabled:opacity-50"
                >
                  {startAnalysis.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                  Start
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Toolbar: Filters */}
      <div className="shrink-0 flex items-center gap-3 px-6 md:px-10 py-3 bg-white border-b border-dark-900/10">
        <div className="relative" ref={executionModeRef}>
          <button
            onClick={() => {
              setShowExecutionModeMenu(!showExecutionModeMenu);
              setShowSeverityMenu(false);
              setShowTypeMenu(false);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
              executionModeFilter !== "all"
                ? "bg-sky-50 border-sky-200 text-sky-700"
                : "bg-white border-dark-900/10 text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            Mode: {executionModeFilter === "all" ? "All" : executionModeFilter === "event_summary" ? "Event Summary" : executionModeFilter === "research_agent" ? "Research Agents" : "Embeddings"}
            <ChevronDown className="h-3 w-3 opacity-50" />
          </button>
          {showExecutionModeMenu && (
            <div className="absolute top-full left-0 mt-1 w-48 bg-white border border-dark-900/10 rounded-lg shadow-lg py-1 z-50">
              {[
                { key: "all", label: "All modes" },
                { key: "event_summary", label: "Event Summary" },
                { key: "embeddings", label: "Embeddings" },
                { key: "research_agent", label: "Research Agents" },
              ].map((opt) => (
                <button
                  key={opt.key}
                  onClick={() => {
                    setExecutionModeFilter(opt.key);
                    setShowExecutionModeMenu(false);
                  }}
                  className={`w-full text-left px-3 py-2 text-xs hover:bg-vanilla-100 transition-colors ${
                    executionModeFilter === opt.key ? "text-sky-600 font-semibold" : "text-dark-900"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {hasReports && (
          <>
            <div className="relative" ref={severityRef}>
              <button
                onClick={() => {
                  setShowSeverityMenu(!showSeverityMenu);
                  setShowTypeMenu(false);
                  setShowExecutionModeMenu(false);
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
                  setShowExecutionModeMenu(false);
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
          </>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {!hasReports ? (
          <div className="flex flex-col items-center justify-center h-64 text-center">
            <Network className="h-10 w-10 text-dark-600/20 mb-3" />
            <h3 className="text-sm font-medium text-dark-900">No issues found yet</h3>
            <p className="text-xs text-dark-600/60 mt-1 max-w-xs">
              Click &ldquo;Run Analysis&rdquo; above to start an analysis run and generate
              cross-session issue reports.
            </p>
          </div>
        ) : (reportLoading || !selectedReportId) ? (
          <div className="flex items-center justify-center h-48">
            <Loader2 className="h-6 w-6 animate-spin text-dark-600/40" />
          </div>
        ) : (
          <div className="max-w-[1400px] mx-auto w-full space-y-8">
            {sortedPatterns.length === 0 ? (
              <div className="text-center py-12 text-sm text-dark-600/60">
                No issues match the current filter.
              </div>
            ) : (
              <>
                {sortedRaPatterns.length > 0 && (
                  <IssueTable
                    label="Research Agent Issues"
                    patterns={sortedRaPatterns}
                    sessionsAnalyzed={sessionsAnalyzed}
                    selectedReportId={selectedReportId!}
                    expandedPattern={expandedPattern}
                    onToggle={handleTogglePattern}
                  />
                )}
                {sortedGenericPatterns.length > 0 && (
                  <IssueTable
                    label="Cross-session Issues"
                    patterns={sortedGenericPatterns}
                    sessionsAnalyzed={sessionsAnalyzed}
                    selectedReportId={selectedReportId!}
                    expandedPattern={expandedPattern}
                    onToggle={handleTogglePattern}
                  />
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// IssueTable
// ---------------------------------------------------------------------------

function IssueTable({
  label,
  patterns,
  sessionsAnalyzed,
  selectedReportId,
  expandedPattern,
  onToggle,
}: {
  label: string;
  patterns: any[];
  sessionsAnalyzed: number;
  selectedReportId: string;
  expandedPattern: string | null;
  onToggle: (patternId: string) => void;
}) {
  return (
    <div>
      <h2 className="text-xs font-mono font-bold uppercase tracking-wider text-dark-600/50 mb-2 pl-1">
        {label}
      </h2>
      <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
        <div className="grid grid-cols-[1fr_100px_120px_80px_60px_24px] gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
          <span className="text-xs font-medium text-dark-600/70 pl-2">Issue</span>
          <span className="text-xs font-medium text-dark-600/70 text-center">Severity</span>
          <span className="text-xs font-medium text-dark-600/70 text-center">Issue type</span>
          <span className="text-xs font-medium text-dark-600/70 text-center">Last seen</span>
          <span className="text-xs font-medium text-dark-600/70 text-center">Users</span>
          <div className="w-6" />
        </div>
        <div className="divide-y divide-dark-900/5">
          {patterns.map((pattern: any) => (
            <PatternCard
              key={pattern.pattern_id}
              pattern={pattern}
              sessionsAnalyzed={sessionsAnalyzed}
              reportId={pattern._reportId || selectedReportId}
              isExpanded={expandedPattern === pattern.pattern_id}
              onToggle={onToggle}
            />
          ))}
        </div>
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

  const uniqueUsers = useMemo(() => {
    const users = new Set<string>();
    for (const ex of examples) {
      const uid = ex.person_display || ex.distinct_id || ex.session_id;
      if (uid) users.add(uid);
    }
    return users.size;
  }, [examples]);

  const { lastSeenLabel, lastSeenTooltip } = useMemo(() => {
    let newestSession: string | null = null;
    let newestProcessed: string | null = null;
    for (const ex of examples) {
      const sessionTs = ex.session_start_time || ex.timestamp;
      if (sessionTs && (!newestSession || sessionTs > newestSession)) newestSession = sessionTs;
      if (ex.timestamp && (!newestProcessed || ex.timestamp > newestProcessed)) newestProcessed = ex.timestamp;
    }
    return {
      lastSeenLabel: newestSession ? timeAgo(newestSession) : "-",
      lastSeenTooltip: newestProcessed
        ? `Processed ${timeAgo(newestProcessed)}`
        : undefined,
    };
  }, [examples]);

  return (
    <div className="group border-b border-dark-900/5 last:border-0 hover:bg-vanilla-200/50 transition-colors">
      <div
        className="grid grid-cols-[1fr_100px_120px_80px_60px_24px] gap-4 items-center px-4 py-3 cursor-pointer"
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

        <span
          className="text-[11px] font-mono text-dark-600/70 text-center"
          title={lastSeenTooltip}
        >
          {lastSeenLabel}
        </span>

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
      <div className="space-y-1.5">
        {visible.map((ex: any, i: number) => {
          const sessionTs = ex.session_start_time || ex.timestamp;
          const processedTs = ex.timestamp;
          return (
            <button
              key={`${ex.session_id}-${ex.event_id}-${i}`}
              onClick={() =>
                router.push(
                  `/dashboard/patterns/${reportId}/session/${ex.session_id}`,
                )
              }
              className="w-full text-left bg-white rounded-lg border border-dark-900/10 hover:bg-vanilla-100 transition-all group"
            >
              <div className="grid grid-cols-[1fr_100px_80px_80px_24px] gap-3 items-center px-3 py-2.5">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <div className="w-1.5 h-1.5 rounded-full bg-dark-600/20 shrink-0" />
                    <span className="text-sm text-dark-900 font-medium line-clamp-1">
                      {ex.description || "No description"}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 mt-0.5 ml-3.5 text-[11px] text-dark-600/40 font-mono">
                    {ex.element_tag && (
                      <span className="text-dark-600/60 truncate max-w-[160px]">{ex.element_tag}</span>
                    )}
                    {ex.element_tag && ex.current_url && (
                      <span className="text-dark-600/20">&middot;</span>
                    )}
                    {ex.current_url && (
                      <span className="truncate max-w-[200px]">{ex.current_url}</span>
                    )}
                  </div>
                </div>

                <div className="flex justify-center">
                  {ex.event_type ? (
                    <TypeBadge type={ex.event_type} />
                  ) : (
                    <span className="text-[10px] text-dark-600/30">-</span>
                  )}
                </div>

                <span
                  className="text-[11px] font-mono text-dark-600/70 text-center"
                  title={processedTs ? `Processed ${timeAgo(processedTs)}` : undefined}
                >
                  {sessionTs ? timeAgo(sessionTs) : "-"}
                </span>

                <div className="flex justify-center">
                  {ex.replay_url ? (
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
                  ) : (
                    <span className="text-[10px] text-dark-600/30">-</span>
                  )}
                </div>

                <ChevronRight className="h-4 w-4 text-dark-600/30 group-hover:text-dark-900 transition-colors" />
              </div>
            </button>
          );
        })}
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
