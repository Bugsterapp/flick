"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { issueGroups as groupsApi, analysis as analysisApi, integrations as intApi } from "@/lib/api";
import { IssueGroupCard } from "@/components/IssueGroupCard";
import { FilterChip } from "@/components/FilterChip";
import { DashboardPageSimplified } from "./DashboardPageSimplified";
import {
  AlertTriangle,
  Play,
  Loader2,
  Filter,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Search,
  User,
  X,
  Settings2,
} from "lucide-react";

const PAGE_SIZE = 25;
const SEVERITY_ORDER = ["critical", "high", "medium", "low", "improvement"];
const ISSUE_TYPES = [
  "rage_click",
  "dead_click",
  "error_state",
  "performance",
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
    phase2_extraction: "Fase 2: Extrayendo eventos",
    phase3_detection: "Fase 3: Detectando issues",
    phase4_journey: "Fase 4: Generando user journeys",
    analysis: "Analizando sesión con LLM",
    persisting: "Guardando resultados",
    notifying: "Notificando integraciones",
    completed: "Completado",
    failed: "Fallido",
  };
  return labels[phase || ""] || "Procesando";
}

export default function DashboardPage() {
  const { isAdmin } = useDashboardAuth();
  if (!isAdmin) {
    return <DashboardPageSimplified />;
  }
  return <DashboardPageAdmin />;
}

function DashboardPageAdmin() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [severityFilter, setSeverityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [feedbackFilter, setFeedbackFilter] = useState("");
  const [sessionCount, setSessionCount] = useState(10);
  const [forceReprocess, setForceReprocess] = useState(false);
  const [analysisMode, setAnalysisMode] = useState<"latest" | "session_id">("latest");
  const detectionMode = "unified";
  const [sessionIdInput, setSessionIdInput] = useState("");
  const [toast, setToast] = useState("");
  const [userFilter, setUserFilter] = useState("");
  const [userSearch, setUserSearch] = useState("");
  const [userDropdownOpen, setUserDropdownOpen] = useState(false);
  const userInputRef = useRef<HTMLInputElement>(null);
  const userDropdownRef = useRef<HTMLDivElement>(null);
  const [groupBy, setGroupBy] = useState<"none" | "type" | "user">("none");
  const [collapsedSections, setCollapsedSections] = useState<Set<string>>(new Set());
  const [page, setPage] = useState(0);
  const [filterPanelOpen, setFilterPanelOpen] = useState(false);
  const [analysisOpen, setAnalysisOpen] = useState(false);
  const filterPanelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!filterPanelOpen) return;
    function handleClick(e: MouseEvent) {
      if (filterPanelRef.current && !filterPanelRef.current.contains(e.target as Node)) {
        setFilterPanelOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [filterPanelOpen]);

  const params: Record<string, string> = {
    limit: String(PAGE_SIZE),
    offset: String(page * PAGE_SIZE),
  };
  if (severityFilter) params.severity = severityFilter;
  if (typeFilter) params.type = typeFilter;
  if (statusFilter) params.status = statusFilter;
  if (sourceFilter) params.source = sourceFilter;
  if (feedbackFilter) params.feedback = feedbackFilter;
  if (userFilter) params.user = userFilter;

  const { data: groupsResult, isLoading, isFetching } = useQuery({
    queryKey: ["issue-groups", project?.id, params],
    queryFn: () => groupsApi.list(project.id, params),
    enabled: !!project?.id,
    placeholderData: keepPreviousData,
  });
  const groupsList = groupsResult?.data ?? [];
  const totalCount = groupsResult?.count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  const { data: stats } = useQuery({
    queryKey: ["issue-groups-stats", project?.id],
    queryFn: () => groupsApi.stats(project.id),
    enabled: !!project?.id,
  });

  const { data: affectedUsers = [] } = useQuery({
    queryKey: ["affected-users", project?.id],
    queryFn: () => groupsApi.affectedUsers(project.id),
    enabled: !!project?.id,
    staleTime: 5 * 60_000,
  });

  const filteredUsers = useMemo(() => {
    if (!userSearch) return affectedUsers;
    const q = userSearch.toLowerCase();
    return affectedUsers.filter((u: string) => u.toLowerCase().includes(q));
  }, [affectedUsers, userSearch]);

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
    staleTime: 5 * 60_000,
  });
  const { data: analysisConfig } = useQuery({
    queryKey: ["analysis-config", project?.id],
    queryFn: () => analysisApi.config(project.id),
    enabled: !!project?.id,
    staleTime: 5 * 60 * 1000,
  });

  const SESSION_COUNT_PRESETS = [5, 10, 25, 50];
  const maxSessionCount = analysisConfig?.max_session_count ?? 50;
  const sessionCountOptions = useMemo(
    () => SESSION_COUNT_PRESETS.filter((n) => n <= maxSessionCount),
    [maxSessionCount],
  );

  const isLinearConfigured = integrations.some((integration: any) => integration.type === "linear");
  const isSlackConfigured = integrations.some((integration: any) => integration.type === "slack");

  const startAnalysis = useMutation({
    mutationFn: (overrideCount?: number | React.MouseEvent) => {
      if (analysisMode === "session_id") {
        const trimmed = sessionIdInput.trim();
        return analysisApi.start(project.id, undefined, forceReprocess, [trimmed], detectionMode);
      }
      const count = typeof overrideCount === "number" ? overrideCount : sessionCount;
      return analysisApi.start(project.id, count, forceReprocess, undefined, detectionMode);
    },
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

  const canStart = analysisMode === "latest" || sessionIdInput.trim().length > 0;

  const sendLinear = useMutation({
    mutationFn: (groupId: string) => intApi.sendToLinear(project.id, groupId, groupId),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups", project?.id] });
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
    mutationFn: (groupId: string) => intApi.sendToSlack(project.id, groupId, groupId),
    onSuccess: () => {
      setToast("Sent to Slack!");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const deleteGroupMut = useMutation({
    mutationFn: (groupId: string) => groupsApi.delete(project.id, groupId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups", project?.id] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups-stats", project?.id] });
      setToast("Issue group deleted");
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

  const groupedList = useMemo(() => {
    if (groupBy === "none") return null;

    const map = new Map<string, any[]>();

    groupsList.forEach((group: any) => {
      if (groupBy === "type") {
        const typeStr = group.type
          ? group.type.replace(/_/g, " ").replace(/\b\w/g, (c: string) => c.toUpperCase())
          : "Unknown Type";
        if (!map.has(typeStr)) map.set(typeStr, []);
        map.get(typeStr)!.push(group);
      } else if (groupBy === "user") {
        const users = group.affected_users && group.affected_users.length > 0
          ? group.affected_users
          : ["Unknown User"];
        
        users.forEach((user: string) => {
          if (!map.has(user)) map.set(user, []);
          map.get(user)!.push(group);
        });
      }
    });

    // Sort the keys alphabetically
    return new Map(Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0])));
  }, [groupsList, groupBy]);

  const toggleSection = (section: string) => {
    const newCollapsed = new Set(collapsedSections);
    if (newCollapsed.has(section)) {
      newCollapsed.delete(section);
    } else {
      newCollapsed.add(section);
    }
    setCollapsedSections(newCollapsed);
  };

  const activeFilterCount = [severityFilter, typeFilter, statusFilter, sourceFilter, feedbackFilter, userFilter].filter(Boolean).length;

  const clearAllFilters = () => {
    setSeverityFilter("");
    setTypeFilter("");
    setStatusFilter("");
    setSourceFilter("");
    setFeedbackFilter("");
    setUserFilter("");
    setUserSearch("");
    setGroupBy("none");
    setPage(0);
  };

  const formatTypeLabel = (t: string) => t.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  return (
    <div className="p-6 md:p-10 max-w-[1400px] mx-auto w-full">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Issues</h1>
          <p className="text-sm text-dark-600 mt-1">
            UX issues detected from session replay analysis
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setAnalysisOpen(!analysisOpen)}
            className={`inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg border transition-colors ${
              analysisOpen
                ? "bg-dark-900 text-white border-dark-900"
                : "bg-white text-dark-900 border-dark-900/10 hover:bg-vanilla-100"
            }`}
          >
            <Settings2 className="h-4 w-4" />
            Analysis
          </button>
          <button
            onClick={() => startAnalysis.mutate(undefined)}
            disabled={isRunning || startAnalysis.isPending || !canStart}
            className="inline-flex items-center gap-2 px-5 py-2 bg-sky-500 text-white text-sm font-semibold rounded-lg hover:bg-sky-600 disabled:opacity-50 transition-colors"
          >
            {isRunning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Analyzing ({latestRun.sessions_processed}/{latestRun.sessions_total})
              </>
            ) : (
              <>
                <Play className="h-4 w-4 fill-current" />
                {analysisMode === "session_id" ? "Analyze Session" : "Analyze Sessions"}
              </>
            )}
          </button>
        </div>
      </div>

      {/* Analysis controls panel */}
      {analysisOpen && (
        <div className="mb-6 bg-white border border-dark-900/10 rounded-xl p-4 shadow-sm">
          <div className="flex items-center flex-wrap gap-3">
            <span className="px-3 py-1.5 text-xs font-semibold text-dark-600/70 bg-vanilla-100 rounded-lg border border-dark-900/10" title="Unified pipeline: heuristic signals + LLM verification with screenshots">
              Unified Pipeline
            </span>
            <div className="inline-flex rounded-lg border border-dark-900/10 overflow-hidden">
              <button
                onClick={() => setAnalysisMode("latest")}
                className={`px-3 py-1.5 text-xs font-semibold transition-colors ${
                  analysisMode === "latest"
                    ? "bg-dark-900 text-white"
                    : "bg-white text-dark-900 hover:bg-vanilla-100"
                }`}
              >
                Latest
              </button>
              <button
                onClick={() => setAnalysisMode("session_id")}
                className={`px-3 py-1.5 text-xs font-semibold transition-colors border-l border-dark-900/10 ${
                  analysisMode === "session_id"
                    ? "bg-dark-900 text-white"
                    : "bg-white text-dark-900 hover:bg-vanilla-100"
                }`}
              >
                <Search className="h-3 w-3 inline-block mr-1 -mt-0.5" />
                Session ID
              </button>
            </div>
            {analysisMode === "latest" ? (
              <div className="relative">
                <select
                  value={sessionCount}
                  onChange={(e) => setSessionCount(Number(e.target.value))}
                  className="appearance-none px-3 pr-7 py-1.5 border border-dark-900/10 rounded-lg bg-white text-dark-900 font-medium text-sm outline-none focus:ring-2 focus:ring-sky-500"
                >
                  {sessionCountOptions.map((n) => (
                    <option key={n} value={n}>
                      Latest {n}
                    </option>
                  ))}
                </select>
                <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              </div>
            ) : (
              <input
                type="text"
                value={sessionIdInput}
                onChange={(e) => setSessionIdInput(e.target.value)}
                placeholder="Paste session ID..."
                className="px-3 py-1.5 border border-dark-900/10 rounded-lg bg-white text-dark-900 font-mono text-sm outline-none focus:ring-2 focus:ring-sky-500 w-64 placeholder:text-dark-600/50"
              />
            )}
            <label className="flex items-center gap-1.5 cursor-pointer select-none ml-auto">
              <input
                type="checkbox"
                checked={forceReprocess}
                onChange={(e) => setForceReprocess(e.target.checked)}
                className="accent-sky-500 h-3.5 w-3.5"
              />
              <span className="text-xs font-medium text-dark-600/70">Force re-analysis</span>
            </label>
          </div>
        </div>
      )}

      {/* Stats */}
      {latestRun?.status === "failed" && (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4">
          <p className="text-sm font-medium text-red-700">Analysis failed.</p>
          {latestRun?.phase_message && (
            <p className="mt-1 text-sm text-red-700">{latestRun.phase_message}</p>
          )}
        </div>
      )}
      {latestRun?.status === "running" && (
        <div className="mb-8 bg-white border border-dark-900/10 rounded-xl p-6 shadow-sm">
          <div className="flex items-center gap-4 mb-4">
            <Loader2 className="h-8 w-8 animate-spin text-sky-500" />
            <div>
              <h2 className="text-lg font-semibold font-sans text-dark-900 tracking-tight">Analyzing Sessions...</h2>
              <p className="text-sm text-dark-600 mt-1">
                This process uses AI to deeply analyze DOM replays. It typically takes 4-7 minutes.
              </p>
            </div>
          </div>
          
          <div className="bg-vanilla-100 border border-dark-900/10 rounded-lg p-4">
            <div className="flex justify-between items-center mb-3">
              <span className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider">
                Phase: {phaseText}
              </span>
              <span className="text-xs font-mono font-semibold text-dark-900 tracking-wider bg-white px-2 py-1 rounded-md border border-dark-900/10">
                Processed: {latestRun.sessions_processed} / {latestRun.sessions_total}
              </span>
            </div>
            <div className="w-full h-4 border border-dark-900/10 rounded-full bg-vanilla-200 overflow-hidden shadow-inner">
              <div 
                className="h-full bg-sky-500 transition-all duration-500 ease-in-out border-r border-dark-900/10" 
                style={{ width: `${Math.max(2, (latestRun.sessions_processed / Math.max(1, latestRun.sessions_total)) * 100)}%` }} 
              />
            </div>
            {latestRun?.phase_message && (
              <p className="text-xs text-dark-600 mt-3 font-mono">
                &gt; {latestRun.phase_message}
              </p>
            )}
            {latestRun?.current_session_id && (
              <p className="text-xs text-dark-600/50 mt-1 font-mono truncate">
                Current session: {latestRun.current_session_id}
              </p>
            )}
          </div>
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
              color: "text-dark-900",
            },
            {
              label: "CRITICAL",
              value: stats.by_severity?.critical || 0,
              color: "text-red-500",
            },
            {
              label: "HIGH",
              value: stats.by_severity?.high || 0,
              color: "text-orange-500",
            },
            {
              label: "OPEN",
              value: stats.by_status?.open || 0,
              color: "text-sky-500",
            },
          ].map((s) => (
            <div key={s.label} className="bg-white border border-dark-900/10 rounded-lg p-5 flex flex-col justify-between shadow-sm">
              <p className="text-xs font-mono text-dark-600/70 uppercase tracking-wider">
                {s.label}
              </p>
              <p className={`text-4xl font-semibold font-mono mt-2 ${s.color}`}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      {/* Filter toolbar */}
      <div className="relative mb-6" ref={filterPanelRef}>
        <div className="flex items-center gap-2 flex-wrap">
          {/* Filter trigger button */}
          <button
            onClick={() => setFilterPanelOpen(!filterPanelOpen)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border transition-colors ${
              filterPanelOpen
                ? "bg-dark-900 text-white border-dark-900"
                : "bg-white text-dark-900 border-dark-900/10 hover:bg-vanilla-100"
            }`}
          >
            <Filter className="h-3.5 w-3.5" />
            Filters
            {activeFilterCount > 0 && (
              <span className={`ml-0.5 inline-flex items-center justify-center h-4 min-w-[16px] px-1 rounded-full text-[10px] font-bold ${
                filterPanelOpen ? "bg-white text-dark-900" : "bg-sky-500 text-white"
              }`}>
                {activeFilterCount}
              </span>
            )}
          </button>

          {/* Active filter chips */}
          {severityFilter && (
            <FilterChip
              label="Severity"
              value={severityFilter.charAt(0).toUpperCase() + severityFilter.slice(1)}
              colorKey={severityFilter}
              onRemove={() => { setSeverityFilter(""); setPage(0); }}
            />
          )}
          {typeFilter && (
            <FilterChip
              label="Type"
              value={formatTypeLabel(typeFilter)}
              onRemove={() => { setTypeFilter(""); setPage(0); }}
            />
          )}
          {statusFilter && (
            <FilterChip
              label="Status"
              value={statusFilter.charAt(0).toUpperCase() + statusFilter.slice(1)}
              onRemove={() => { setStatusFilter(""); setPage(0); }}
            />
          )}
          {sourceFilter && (
            <FilterChip
              label="Source"
              value={sourceFilter === "llm_analyzer" ? "LLM Analyzer" : sourceFilter === "heuristic:content_overflow" ? "Content Overflow" : sourceFilter === "heuristic:data_transformation" ? "Data Transform" : sourceFilter === "heuristic:redirect_routing" ? "Redirect / Routing" : sourceFilter === "heuristic:payload_bloat" ? "Payload Bloat" : sourceFilter === "heuristic:waterfall_delay" ? "Waterfall Delay" : sourceFilter === "heuristic:asset_loading" ? "Asset Loading" : sourceFilter}
              onRemove={() => { setSourceFilter(""); setPage(0); }}
            />
          )}
          {feedbackFilter && (
            <FilterChip
              label="Feedback"
              value={feedbackFilter === "false_positive" ? "False Positive" : feedbackFilter === "not_relevant" ? "Not Relevant" : "No Feedback"}
              onRemove={() => { setFeedbackFilter(""); setPage(0); }}
            />
          )}
          {userFilter && (
            <FilterChip
              label="User"
              value={userFilter}
              onRemove={() => { setUserFilter(""); setUserSearch(""); setPage(0); }}
            />
          )}

          {activeFilterCount > 1 && (
            <button
              onClick={clearAllFilters}
              className="text-xs font-medium text-dark-600/60 hover:text-dark-900 transition-colors ml-1"
            >
              Clear all
            </button>
          )}

          {/* Spacer pushes group-by to the right */}
          <div className="flex-1" />

          {/* Group by */}
          <div className="flex items-center gap-2">
            <span className="text-xs font-medium text-dark-600/50 uppercase tracking-wider">Group</span>
            <div className="relative">
              <select
                value={groupBy}
                onChange={(e) => setGroupBy(e.target.value as any)}
                className="appearance-none px-3 pr-7 py-1.5 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
              >
                <option value="none">None</option>
                <option value="type">Issue Type</option>
                <option value="user">User / Persona</option>
              </select>
              <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
            </div>
          </div>
        </div>

        {/* Filter dropdown panel */}
        {filterPanelOpen && (
          <div className="absolute left-0 right-0 top-full mt-2 z-40 bg-white border border-dark-900/10 rounded-xl shadow-lg p-5">
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-x-6 gap-y-4">
              {/* Severity */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">Severity</label>
                <div className="relative">
                  <select
                    value={severityFilter}
                    onChange={(e) => { setSeverityFilter(e.target.value); setPage(0); }}
                    className="w-full appearance-none px-3 pr-8 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                  >
                    <option value="">All severities</option>
                    {SEVERITY_ORDER.map((s) => (
                      <option key={s} value={s}>
                        {s.charAt(0).toUpperCase() + s.slice(1)}
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>

              {/* Type */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">Type</label>
                <div className="relative">
                  <select
                    value={typeFilter}
                    onChange={(e) => { setTypeFilter(e.target.value); setPage(0); }}
                    className="w-full appearance-none px-3 pr-8 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                  >
                    <option value="">All types</option>
                    {ISSUE_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {formatTypeLabel(t)}
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>

              {/* Status */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">Status</label>
                <div className="relative">
                  <select
                    value={statusFilter}
                    onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
                    className="w-full appearance-none px-3 pr-8 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                  >
                    <option value="">All statuses</option>
                    <option value="open">Open</option>
                    <option value="sent">Sent</option>
                    <option value="resolved">Resolved</option>
                  </select>
                  <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>

              {/* Source */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">Source</label>
                <div className="relative">
                  <select
                    value={sourceFilter}
                    onChange={(e) => { setSourceFilter(e.target.value); setPage(0); }}
                    className="w-full appearance-none px-3 pr-8 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                  >
                    <option value="">All sources</option>
                    {stats?.by_source &&
                      Object.keys(stats.by_source)
                        .sort()
                        .map((s) => (
                          <option key={s} value={s}>
                            {s === "llm_analyzer" ? "LLM Analyzer" : s === "heuristic:content_overflow" ? "Content Overflow" : s === "heuristic:data_transformation" ? "Data Transform" : s === "heuristic:redirect_routing" ? "Redirect / Routing" : s === "heuristic:payload_bloat" ? "Payload Bloat" : s === "heuristic:waterfall_delay" ? "Waterfall Delay" : s === "heuristic:asset_loading" ? "Asset Loading" : s} ({stats.by_source[s]})
                          </option>
                        ))}
                  </select>
                  <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>

              {/* Feedback */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">Feedback</label>
                <div className="relative">
                  <select
                    value={feedbackFilter}
                    onChange={(e) => { setFeedbackFilter(e.target.value); setPage(0); }}
                    className="w-full appearance-none px-3 pr-8 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium"
                  >
                    <option value="">All feedback</option>
                    <option value="false_positive">False Positive</option>
                    <option value="not_relevant">Not Relevant</option>
                    <option value="none">No Feedback</option>
                  </select>
                  <ChevronDown className="h-3.5 w-3.5 text-dark-600 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                </div>
              </div>

              {/* User */}
              <div className="space-y-1.5">
                <label className="block text-xs font-mono font-semibold text-dark-600/70 uppercase tracking-wider">User</label>
                <div className="relative" ref={userDropdownRef}>
                  {userFilter ? (
                    <div className="flex items-center gap-1.5 px-3 py-2 border border-sky-500 bg-sky-50 rounded-lg text-sm text-dark-900 font-medium">
                      <User className="h-3.5 w-3.5 text-sky-500 shrink-0" />
                      <span className="truncate">{userFilter}</span>
                      <button
                        onClick={() => { setUserFilter(""); setUserSearch(""); setPage(0); }}
                        className="ml-auto text-dark-600/50 hover:text-dark-900 transition-colors shrink-0"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <div className="relative">
                      <User className="h-3.5 w-3.5 text-dark-600/40 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                      <input
                        ref={userInputRef}
                        type="text"
                        value={userSearch}
                        onChange={(e) => { setUserSearch(e.target.value); setUserDropdownOpen(true); }}
                        onFocus={() => setUserDropdownOpen(true)}
                        onBlur={() => setTimeout(() => setUserDropdownOpen(false), 150)}
                        placeholder="Search users..."
                        className="w-full pl-8 pr-3 py-2 border border-dark-900/10 rounded-lg bg-white text-sm text-dark-900 outline-none focus:ring-2 focus:ring-sky-500 font-medium placeholder:text-dark-600/40"
                      />
                    </div>
                  )}
                  {userDropdownOpen && !userFilter && filteredUsers.length > 0 && (
                    <div className="absolute top-full left-0 right-0 mt-1 max-h-48 overflow-y-auto bg-white border border-dark-900/10 rounded-xl shadow-lg z-50">
                      {filteredUsers.map((u: string) => (
                        <button
                          key={u}
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => {
                            setUserFilter(u);
                            setUserSearch("");
                            setUserDropdownOpen(false);
                            setPage(0);
                          }}
                          className="w-full text-left px-3 py-2 text-sm text-dark-900 hover:bg-vanilla-100 transition-colors truncate"
                        >
                          {u}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Issue groups list */}
      {isLoading ? (
        <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden overflow-x-auto">
          <div className="grid grid-cols-[1fr_240px_150px_auto] gap-4 p-4 border-b border-dark-900/10 bg-vanilla-100/50 min-w-[800px]">
            <div className="h-4 w-24 bg-gray-200 rounded-lg animate-pulse" />
            <div className="h-4 w-16 bg-gray-200 rounded-lg animate-pulse" />
            <div className="h-4 w-20 bg-gray-200 rounded-lg animate-pulse justify-self-end" />
            <div className="h-4 w-16 bg-gray-200 rounded-lg animate-pulse justify-self-end" />
          </div>
          <div className="divide-y divide-dark-900/10 min-w-[800px]">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="grid grid-cols-[1fr_240px_150px_auto] gap-4 p-4 items-center">
                <div className="flex items-start gap-3">
                  <div className="w-8 h-8 rounded-[8px] bg-gray-100 animate-pulse shrink-0" />
                  <div className="space-y-2 w-full">
                    <div className="h-4 w-3/4 bg-gray-200 rounded-lg animate-pulse" />
                    <div className="h-3 w-1/2 bg-gray-100 rounded-lg animate-pulse" />
                  </div>
                </div>
                <div className="flex gap-2">
                  <div className="h-5 w-16 rounded-[6px] bg-gray-100 animate-pulse" />
                  <div className="h-5 w-20 rounded-[6px] bg-gray-100 animate-pulse" />
                </div>
                <div className="h-3 w-16 bg-gray-200 rounded-lg animate-pulse justify-self-end" />
                <div className="flex gap-1.5 justify-end w-[100px]">
                  <div className="w-7 h-7 rounded-md bg-gray-100 animate-pulse" />
                  <div className="w-7 h-7 rounded-md bg-gray-100 animate-pulse" />
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : groupsList.length === 0 ? (
        <div className="text-center py-16 px-4 bg-white border border-dark-900/10 rounded-xl shadow-sm">
          {severityFilter || typeFilter || statusFilter || sourceFilter || feedbackFilter || userFilter ? (
            <>
              <AlertTriangle className="h-8 w-8 text-dark-600/30 mx-auto mb-3" />
              <h3 className="font-medium text-dark-900">No issues found</h3>
              <p className="text-sm text-dark-600/70 mt-1">Try adjusting your filters</p>
            </>
          ) : (
            <div className="max-w-md mx-auto">
              <div className="w-16 h-16 bg-sky-50 rounded-2xl flex items-center justify-center mx-auto mb-6">
                <Play className="h-8 w-8 text-sky-500 fill-current translate-x-0.5" />
              </div>
              <h3 className="text-2xl font-semibold font-sans text-dark-900 mb-2 tracking-tight">Welcome to Flick! Let's find your first bugs.</h3>
              <p className="text-sm text-dark-600 mb-8 leading-relaxed">
                Flick acts as an automated QA engineer. Click the button below to pull your recent PostHog session replays and analyze them for silent issues.
              </p>
              <button
                onClick={() => startAnalysis.mutate(500)}
                disabled={isRunning || startAnalysis.isPending}
                className="inline-flex items-center justify-center gap-2 w-full sm:w-auto px-8 py-3.5 bg-sky-500 text-white text-sm font-semibold rounded-xl hover:bg-sky-600 disabled:opacity-50 transition-all duration-200 shadow-sm active:scale-[0.98]"
              >
                {isRunning || startAnalysis.isPending ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Starting Analysis...
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4 fill-current" />
                    Analyze First 500 Sessions
                  </>
                )}
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className={`bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden overflow-x-auto transition-opacity duration-200 ${isFetching ? 'opacity-50 pointer-events-none' : 'opacity-100'}`}>
          {/* Table Header */}
          <div className="grid grid-cols-[1fr_240px_150px_auto] gap-4 p-4 border-b border-dark-900/10 bg-[#FAFAFA] min-w-[800px]">
            <div className="text-xs font-medium text-dark-600">Issue</div>
            <div className="text-xs font-medium text-dark-600">Tags</div>
            <div className="text-xs font-medium text-dark-600 text-right">Last Seen</div>
            <div className="text-xs font-medium text-dark-600 text-right w-[100px]">Actions</div>
          </div>
          <div className="divide-y divide-dark-900/20 min-w-[800px]">
            {groupBy === "none" || !groupedList ? (
              groupsList.map((group: any) => (
                <IssueGroupCard
                  key={group.id}
                  group={group}
                  onSendToLinear={
                    isLinearConfigured ? (groupId) => sendLinear.mutate(groupId) : undefined
                  }
                  isSendingToLinear={sendLinear.isPending && sendLinear.variables === group.id}
                  onSendToSlack={
                    isSlackConfigured ? (groupId) => sendSlack.mutate(groupId) : undefined
                  }
                  isSendingToSlack={sendSlack.isPending && sendSlack.variables === group.id}
                  onDelete={(groupId) => deleteGroupMut.mutate(groupId)}
                  isDeleting={deleteGroupMut.isPending && deleteGroupMut.variables === group.id}
                />
              ))
            ) : (
              Array.from(groupedList.entries()).map(([sectionName, items]) => {
                const isCollapsed = collapsedSections.has(sectionName);
                return (
                  <div key={sectionName} className="flex flex-col border-b border-dark-900/10 last:border-b-0">
                    <button
                      onClick={() => toggleSection(sectionName)}
                      className="flex items-center gap-2 px-4 py-2.5 bg-[#FAFAFA] hover:bg-gray-100 transition-colors text-left border-l-4 border-l-sky-500"
                    >
                      {isCollapsed ? (
                        <ChevronRight className="h-4 w-4 text-dark-900" />
                      ) : (
                        <ChevronDown className="h-4 w-4 text-dark-900" />
                      )}
                      <span className="text-xs font-medium text-dark-900">
                        {sectionName}
                      </span>
                      <span className="ml-auto inline-flex items-center px-2 py-0.5 rounded-full border border-gray-300 bg-white text-dark-600 text-[10px] font-medium">
                        {items.length} {items.length === 1 ? 'issue' : 'issues'}
                      </span>
                    </button>
                    {!isCollapsed && (
                      <div className="divide-y divide-dark-900/20 border-t border-dark-900/10">
                        {items.map((group: any) => (
                          <IssueGroupCard
                            key={`${sectionName}-${group.id}`}
                            group={group}
                            onSendToLinear={
                              isLinearConfigured ? (groupId) => sendLinear.mutate(groupId) : undefined
                            }
                            isSendingToLinear={sendLinear.isPending && sendLinear.variables === group.id}
                            onSendToSlack={
                              isSlackConfigured ? (groupId) => sendSlack.mutate(groupId) : undefined
                            }
                            isSendingToSlack={sendSlack.isPending && sendSlack.variables === group.id}
                            onDelete={(groupId) => deleteGroupMut.mutate(groupId)}
                            isDeleting={deleteGroupMut.isPending && deleteGroupMut.variables === group.id}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Pagination */}
      {!isLoading && totalCount > 0 && (
        <div className="flex items-center justify-between mt-4 px-1">
          <p className="text-sm text-dark-600/70 font-mono">
            Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, totalCount)} of {totalCount} issues
          </p>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
            >
              <ChevronLeft className="h-4 w-4" />
              Previous
            </button>
            <span className="text-sm font-mono text-dark-600">
              Page {page + 1} of {totalPages}
            </span>
            <button
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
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
