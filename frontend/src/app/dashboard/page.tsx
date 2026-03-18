"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { issueGroups as groupsApi, analysis as analysisApi } from "@/lib/api";
import { IssueGroupCardCompact, IssueTableRow, classifyIssue } from "@/components/IssueGroupCard";
import {
  Play,
  Loader2,
  LayoutGrid,
  List,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Search,
  X,
  Users,
} from "lucide-react";

function phaseLabel(phase?: string): string {
  const labels: Record<string, string> = {
    queued: "Queued",
    phase0_discovery: "Discovering sessions",
    phase1_ingestion: "Ingesting replay",
    phase2_extraction: "Extracting events",
    phase3_detection: "Detecting issues",
    phase4_journey: "Generating journeys",
    analysis: "Analyzing with LLM",
    persisting: "Saving results",
    notifying: "Notifying integrations",
    completed: "Completed",
    failed: "Failed",
  };
  return labels[phase || ""] || "Processing";
}

const PAGE_SIZE = 25;

type IssueTab = "open" | "resolved";
type ViewMode = "board" | "list";
type SortBy = "last_seen" | "users";

function getStatusUpdateForColumn(column: IssueTab): Record<string, unknown> {
  switch (column) {
    case "open":
      return { status: "open", feedback: null, feedback_note: null };
    case "resolved":
      return { status: "resolved" };
  }
}

const COLUMN_CONFIG: { key: IssueTab; label: string; muted?: boolean }[] = [
  { key: "open", label: "Open" },
  { key: "resolved", label: "Resolved", muted: true },
];

const VIEW_KEY = "flick-issues-view";

function useDebounce(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export default function DashboardPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-col h-full bg-vanilla-100">
          <div className="shrink-0 flex items-center px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
            <div className="h-6 w-24 bg-gray-200 rounded animate-pulse" />
          </div>
          <div className="flex-1 flex items-center justify-center">
            <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
          </div>
        </div>
      }
    >
      <DashboardContent />
    </Suspense>
  );
}

function DashboardContent() {
  const project = useProject();
  const { isAdmin } = useDashboardAuth();
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const searchInputRef = useRef<HTMLInputElement>(null);

  const [dragOverColumn, setDragOverColumn] = useState<IssueTab | null>(null);
  const [toast, setToast] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("list");
  const [collapsedSections, setCollapsedSections] = useState<Set<IssueTab>>(new Set());
  const [sessionCount, setSessionCount] = useState(10);
  const [showSortMenu, setShowSortMenu] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [userSearch, setUserSearch] = useState("");
  const sortRef = useRef<HTMLDivElement>(null);
  const userRef = useRef<HTMLDivElement>(null);

  // URL-synced state
  const statusFilter = (searchParams.get("view") as IssueTab) || "open";
  const sortBy = (searchParams.get("sort") as SortBy) || "last_seen";
  const userFilter = searchParams.get("user") || "";
  const page = Number(searchParams.get("page") || "0");
  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const debouncedSearch = useDebounce(searchQuery, 300);

  const updateURL = useCallback(
    (updates: Record<string, string | null>) => {
      const params = new URLSearchParams(window.location.search);
      for (const [key, value] of Object.entries(updates)) {
        if (value === null || value === "") {
          params.delete(key);
        } else {
          params.set(key, value);
        }
      }
      if (!("page" in updates)) {
        params.delete("page");
      }
      const qs = params.toString();
      router.replace(`/dashboard${qs ? `?${qs}` : ""}`, { scroll: false });
    },
    [router],
  );

  // Sync debounced search to URL
  useEffect(() => {
    const current = new URLSearchParams(window.location.search).get("q") || "";
    if (debouncedSearch !== current) {
      updateURL({ q: debouncedSearch || null });
    }
  }, [debouncedSearch, updateURL]);

  // Analysis runs
  const { data: runs = [] } = useQuery({
    queryKey: ["analysis-runs", project?.id],
    queryFn: () => analysisApi.runs(project.id),
    enabled: !!project?.id && isAdmin,
    refetchInterval: (query) => {
      const data = query.state.data as any[] | undefined;
      return data?.some((r: any) => r.status === "running") ? 3000 : false;
    },
  });

  const latestRun = runs[0];
  const isRunning = latestRun?.status === "running";

  const startAnalysis = useMutation({
    mutationFn: () => analysisApi.start(project.id, sessionCount),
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

  // View mode persistence
  useEffect(() => {
    const saved = localStorage.getItem(VIEW_KEY);
    if (saved === "list" || saved === "board") setViewMode(saved);
  }, []);

  function switchView(mode: ViewMode) {
    setViewMode(mode);
    localStorage.setItem(VIEW_KEY, mode);
  }

  // Build API params from URL state
  const params: Record<string, string> = useMemo(() => {
    const p: Record<string, string> = {
      limit: String(PAGE_SIZE),
      offset: String(page * PAGE_SIZE),
      view: statusFilter,
      sort_by: sortBy,
    };
    if (debouncedSearch) p.search = debouncedSearch;
    if (userFilter) p.user = userFilter;
    return p;
  }, [page, statusFilter, sortBy, debouncedSearch, userFilter]);

  const { data: groupsResult, isLoading, isFetching } = useQuery({
    queryKey: ["issue-groups", project?.id, params],
    queryFn: () => groupsApi.list(project.id, params),
    enabled: !!project?.id,
    placeholderData: keepPreviousData,
  });
  const allGroups = groupsResult?.data ?? [];
  const totalCount = groupsResult?.count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  // Prefetch the opposite view for instant tab switching
  const oppositeView = statusFilter === "open" ? "resolved" : "open";
  const prefetchParams = useMemo(
    () => ({ ...params, view: oppositeView, offset: "0" }),
    [params, oppositeView],
  );
  useEffect(() => {
    if (!project?.id) return;
    queryClient.prefetchQuery({
      queryKey: ["issue-groups", project.id, prefetchParams],
      queryFn: () => groupsApi.list(project.id, prefetchParams),
      staleTime: 30_000,
    });
  }, [project?.id, prefetchParams, queryClient]);

  // Affected users for filter dropdown
  const { data: affectedUsers = [] } = useQuery({
    queryKey: ["affected-users", project?.id],
    queryFn: () => groupsApi.affectedUsers(project.id),
    enabled: !!project?.id,
    staleTime: 120_000,
  });

  // Board columns (client-side grouping for board view)
  const board = useMemo(() => {
    const columns: Record<IssueTab, any[]> = { open: [], resolved: [] };
    allGroups.forEach((g: any) => {
      columns[classifyIssue(g)].push(g);
    });
    return columns;
  }, [allGroups]);

  // Optimistic status mutation
  const moveIssue = useMutation({
    mutationFn: ({ groupId, data }: { groupId: string; data: any }) =>
      groupsApi.update(project.id, groupId, data),
    onMutate: async ({ groupId, data }) => {
      await queryClient.cancelQueries({ queryKey: ["issue-groups"] });
      const qk = ["issue-groups", project?.id, params];
      const prev = queryClient.getQueryData<{ data: any[]; count: number }>(qk);
      if (prev) {
        queryClient.setQueryData(qk, {
          ...prev,
          data: prev.data.map((g: any) =>
            g.id === groupId ? { ...g, ...data } : g,
          ),
        });
      }
      return { prev, qk };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(ctx.qk, ctx.prev);
      setToast("Error moving issue");
      setTimeout(() => setToast(""), 4000);
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
    },
  });

  function handleDragStart(e: React.DragEvent, groupId: string) {
    e.dataTransfer.setData("text/plain", groupId);
    e.dataTransfer.effectAllowed = "move";
  }

  function handleDragOver(e: React.DragEvent, column: IssueTab) {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    setDragOverColumn(column);
  }

  function handleDragLeave() {
    setDragOverColumn(null);
  }

  function handleDrop(e: React.DragEvent, column: IssueTab) {
    e.preventDefault();
    setDragOverColumn(null);
    const groupId = e.dataTransfer.getData("text/plain");
    if (!groupId) return;
    const group = allGroups.find((g: any) => g.id === groupId);
    if (!group) return;
    if (classifyIssue(group) === column) return;
    moveIssue.mutate({ groupId, data: getStatusUpdateForColumn(column) });
  }

  function toggleSection(key: IssueTab) {
    const next = new Set(collapsedSections);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setCollapsedSections(next);
  }

  // Keyboard shortcut: / to focus search
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      const el = document.activeElement;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || (el as HTMLElement).isContentEditable)) return;
      if (e.key === "/" && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  // Close menus on outside click
  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (sortRef.current && !sortRef.current.contains(e.target as Node)) setShowSortMenu(false);
      if (userRef.current && !userRef.current.contains(e.target as Node)) {
        setShowUserMenu(false);
        setUserSearch("");
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const hasActiveFilters = debouncedSearch || userFilter || statusFilter !== "open";

  const SORT_OPTIONS: { key: SortBy; label: string }[] = [
    { key: "last_seen", label: "Last Seen" },
    { key: "users", label: "Users" },
  ];

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Header */}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Issues</h1>
          <p className="text-sm text-dark-600 mt-0.5">
            Triage and manage UX issues detected by Flick
          </p>
        </div>

        <div className="flex items-center gap-3">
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
                      style={{ width: `${Math.max(3, (latestRun?.sessions_processed / Math.max(1, latestRun?.sessions_total)) * 100)}%` }}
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

          {/* View Toggle */}
          <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
            <button
              onClick={() => switchView("board")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors ${
                viewMode === "board"
                  ? "bg-dark-900 text-white"
                  : "bg-white text-dark-600 hover:bg-dark-900/5"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              Board
            </button>
            <button
              onClick={() => switchView("list")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors border-l border-dark-900/10 ${
                viewMode === "list"
                  ? "bg-dark-900 text-white"
                  : "bg-white text-dark-600 hover:bg-dark-900/5"
              }`}
            >
              <List className="h-3.5 w-3.5" />
              List
            </button>
          </div>
        </div>
      </div>

      {/* Toolbar: Search + Filters + Sort */}
      <div className="shrink-0 flex items-center gap-3 px-6 md:px-10 py-3 bg-white border-b border-dark-900/10">
        {/* Search */}
        <div className="relative flex-1 max-w-sm">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-dark-600/40 pointer-events-none" />
          <input
            ref={searchInputRef}
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search issues…"
            className="w-full pl-8 pr-8 py-1.5 text-sm bg-vanilla-100 border border-dark-900/10 rounded-lg outline-none placeholder:text-dark-600/40 focus:ring-2 focus:ring-sky-500/30 focus:border-sky-500/50 transition-all"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 rounded text-dark-600/40 hover:text-dark-900 transition-colors"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <div className="w-px h-5 bg-dark-900/10" />

        {/* Status Filter */}
        <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
          <button
            onClick={() => updateURL({ view: "open" })}
            className={`px-3 py-1.5 text-xs font-mono font-medium transition-colors ${
              statusFilter === "open"
                ? "bg-dark-900 text-white"
                : "bg-white text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            Open
          </button>
          <button
            onClick={() => updateURL({ view: "resolved" })}
            className={`px-3 py-1.5 text-xs font-mono font-medium transition-colors border-l border-dark-900/10 ${
              statusFilter === "resolved"
                ? "bg-dark-900 text-white"
                : "bg-white text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            Resolved
          </button>
        </div>

        {/* User Filter */}
        {affectedUsers.length > 0 && (
          <div className="relative" ref={userRef}>
            <button
              onClick={() => setShowUserMenu(!showUserMenu)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-medium rounded-lg border transition-colors ${
                userFilter
                  ? "bg-sky-50 border-sky-200 text-sky-700"
                  : "bg-white border-dark-900/10 text-dark-600 hover:bg-dark-900/5"
              }`}
            >
              <Users className="h-3.5 w-3.5" />
              {userFilter || "All users"}
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {showUserMenu && (
              <div className="absolute top-full left-0 mt-1 w-56 max-h-64 overflow-y-auto bg-white border border-dark-900/10 rounded-lg shadow-lg py-1 z-50">
                <div className="sticky top-0 bg-white px-2 py-1.5 border-b border-dark-900/10">
                  <div className="relative">
                    <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3 w-3 text-dark-600/40 pointer-events-none" />
                    <input
                      autoFocus
                      type="text"
                      value={userSearch}
                      onChange={(e) => setUserSearch(e.target.value)}
                      placeholder="Search users…"
                      className="w-full pl-7 pr-2 py-1 text-xs bg-vanilla-100 border border-dark-900/10 rounded outline-none placeholder:text-dark-600/40 focus:ring-1 focus:ring-sky-500/30 focus:border-sky-500/50 transition-all"
                    />
                  </div>
                </div>
                <button
                  onClick={() => { updateURL({ user: null }); setShowUserMenu(false); setUserSearch(""); }}
                  className={`w-full text-left px-3 py-2 text-xs font-mono hover:bg-vanilla-100 transition-colors ${
                    !userFilter ? "text-sky-600 font-semibold" : "text-dark-900"
                  }`}
                >
                  All users
                </button>
                {affectedUsers
                  .filter((u: string) => u.toLowerCase().includes(userSearch.toLowerCase()))
                  .map((u: string) => (
                    <button
                      key={u}
                      onClick={() => { updateURL({ user: u }); setShowUserMenu(false); setUserSearch(""); }}
                      className={`w-full text-left px-3 py-2 text-xs font-mono truncate hover:bg-vanilla-100 transition-colors ${
                        userFilter === u ? "text-sky-600 font-semibold" : "text-dark-900"
                      }`}
                    >
                      {u}
                    </button>
                  ))}
                {affectedUsers.filter((u: string) => u.toLowerCase().includes(userSearch.toLowerCase())).length === 0 && userSearch && (
                  <p className="px-3 py-2 text-xs text-dark-600/50 font-mono">No users found</p>
                )}
              </div>
            )}
          </div>
        )}

        <div className="ml-auto" />

        {/* Sort */}
        <div className="relative" ref={sortRef}>
          <button
            onClick={() => setShowSortMenu(!showSortMenu)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-medium rounded-lg border border-dark-900/10 bg-white text-dark-600 hover:bg-dark-900/5 transition-colors"
          >
            Sort: {SORT_OPTIONS.find((o) => o.key === sortBy)?.label}
            <ChevronDown className="h-3 w-3 opacity-50" />
          </button>
          {showSortMenu && (
            <div className="absolute top-full right-0 mt-1 w-40 bg-white border border-dark-900/10 rounded-lg shadow-lg py-1 z-50">
              {SORT_OPTIONS.map((opt) => (
                <button
                  key={opt.key}
                  onClick={() => { updateURL({ sort: opt.key === "last_seen" ? null : opt.key }); setShowSortMenu(false); }}
                  className={`w-full text-left px-3 py-2 text-xs font-mono hover:bg-vanilla-100 transition-colors ${
                    sortBy === opt.key ? "text-sky-600 font-semibold" : "text-dark-900"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {isLoading ? (
          viewMode === "board" ? (
            <div className="flex gap-6 h-full min-w-[900px]">
              {[1, 2].map((i) => (
                <div key={i} className="flex-1 flex flex-col min-w-[300px]">
                  <div className="h-4 w-24 bg-dark-900/10 rounded mb-4 animate-pulse" />
                  <div className="space-y-3">
                    {[1, 2, 3].map((j) => (
                      <div key={j} className="h-32 bg-white rounded-xl border border-dark-900/10 animate-pulse" />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="max-w-[1400px] mx-auto w-full">
              <div className="bg-white border border-dark-900/10 rounded-xl overflow-hidden">
                {[1, 2, 3, 4, 5].map((i) => (
                  <div key={i} className="flex items-center gap-4 px-4 py-3 border-b border-dark-900/10 last:border-b-0">
                    <div className="w-2 h-2 rounded-full bg-gray-200 animate-pulse" />
                    <div className="flex-1 h-4 bg-gray-100 rounded animate-pulse" />
                    <div className="h-4 w-16 bg-gray-100 rounded animate-pulse" />
                  </div>
                ))}
              </div>
            </div>
          )
        ) : allGroups.length === 0 && !hasActiveFilters ? (
          <div className="h-full flex items-center justify-center min-h-[300px]">
            <div className="text-center max-w-md mx-auto bg-white p-10 rounded-2xl border border-dark-900/10 shadow-sm">
              <div className="w-16 h-16 bg-sky-50 rounded-2xl flex items-center justify-center mx-auto mb-6">
                <Play className="h-8 w-8 text-sky-500 fill-current translate-x-0.5" />
              </div>
              <h3 className="text-xl font-semibold font-sans text-dark-900 mb-2 tracking-tight">Welcome to Flick!</h3>
              <p className="text-sm text-dark-600 leading-relaxed">
                Connect your PostHog account in Settings to start analyzing sessions. Your detected bugs will appear here.
              </p>
            </div>
          </div>
        ) : allGroups.length === 0 && hasActiveFilters ? (
          <div className="h-full flex items-center justify-center min-h-[300px]">
            <div className="text-center max-w-sm mx-auto bg-white p-8 rounded-2xl border border-dark-900/10 shadow-sm">
              <Search className="h-10 w-10 text-dark-600/20 mx-auto mb-4" />
              <h3 className="text-base font-semibold font-sans text-dark-900 mb-1">No matching issues</h3>
              <p className="text-sm text-dark-600 mb-4">
                Try adjusting your search or filters.
              </p>
              <button
                onClick={() => {
                  setSearchQuery("");
                  updateURL({ view: "open", user: null, sort: null, q: null });
                }}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 transition-colors"
              >
                Clear filters
              </button>
            </div>
          </div>
        ) : viewMode === "board" ? (
          <div
            className={`flex gap-6 min-w-[900px] transition-opacity duration-200 ${
              isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
            }`}
          >
            {COLUMN_CONFIG.map((col) => (
              <div
                key={col.key}
                className="flex-1 flex flex-col min-w-[300px] max-w-[550px]"
                onDragOver={(e) => handleDragOver(e, col.key)}
                onDragLeave={handleDragLeave}
                onDrop={(e) => handleDrop(e, col.key)}
              >
                <div className="flex items-center justify-between mb-4 px-1 shrink-0">
                  <h2
                    className={`text-xs font-mono font-bold uppercase tracking-wider ${
                      col.muted ? "text-dark-600/50" : "text-dark-900"
                    }`}
                  >
                    {col.label}
                  </h2>
                  <span
                    className={`text-xs font-mono font-medium px-2 py-0.5 rounded-full ${
                      col.muted ? "text-dark-600/50 bg-dark-900/5" : "text-dark-600 bg-dark-900/5"
                    }`}
                  >
                    {board[col.key].length}
                  </span>
                </div>
                <div
                  className={`flex-1 overflow-y-auto pb-8 space-y-3 pr-2 rounded-xl transition-all duration-150 min-h-[200px] ${
                    dragOverColumn === col.key
                      ? "bg-sky-50/50 ring-2 ring-sky-500/30 ring-inset"
                      : ""
                  } ${col.muted ? "opacity-70 hover:opacity-100 transition-opacity" : ""}`}
                >
                  {board[col.key].map((group: any) => (
                    <div
                      key={group.id}
                      draggable
                      onDragStart={(e) => handleDragStart(e, group.id)}
                      className="cursor-grab active:cursor-grabbing"
                    >
                      <IssueGroupCardCompact group={group} />
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div
            className={`max-w-[1400px] mx-auto w-full transition-opacity duration-200 ${
              isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
            }`}
          >
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className="grid grid-cols-[auto_1fr_80px_60px_auto_100px] gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
                <div className="w-2" />
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">
                  Issue
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-center">
                  Sessions
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-center">
                  Users
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">
                  Status
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-right">
                  Last Seen
                </span>
              </div>

              {COLUMN_CONFIG.map((col) => {
                const items = board[col.key];
                if (items.length === 0) return null;
                const isCollapsed = collapsedSections.has(col.key);

                return (
                  <div
                    key={col.key}
                    onDragOver={(e) => handleDragOver(e, col.key)}
                    onDragLeave={handleDragLeave}
                    onDrop={(e) => handleDrop(e, col.key)}
                  >
                    <button
                      onClick={() => toggleSection(col.key)}
                      className={`w-full flex items-center gap-2 px-4 py-2 text-left border-b border-dark-900/10 transition-colors ${
                        dragOverColumn === col.key ? "bg-sky-50" : "bg-vanilla-100/50 hover:bg-vanilla-100"
                      }`}
                    >
                      {isCollapsed ? (
                        <ChevronRight className="h-3.5 w-3.5 text-dark-600/50" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5 text-dark-600/50" />
                      )}
                      <span
                        className={`text-xs font-mono font-bold uppercase tracking-wider ${
                          col.muted ? "text-dark-600/50" : "text-dark-900"
                        }`}
                      >
                        {col.label}
                      </span>
                      <span className="text-xs font-mono text-dark-600/50 ml-1">{items.length}</span>
                    </button>

                    {!isCollapsed && (
                      <div className="divide-y divide-dark-900/5">
                        {items.map((group: any) => (
                          <div
                            key={group.id}
                            draggable
                            onDragStart={(e) => handleDragStart(e, group.id)}
                            className="cursor-grab active:cursor-grabbing"
                          >
                            <IssueTableRow group={group} />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Pagination */}
        {!isLoading && totalCount > 0 && (
          <div className="flex items-center justify-between mt-4 px-1">
            <p className="text-sm text-dark-600/70 font-mono">
              Showing {page * PAGE_SIZE + 1}&ndash;{Math.min((page + 1) * PAGE_SIZE, totalCount)} of {totalCount} issues
            </p>
            <div className="flex items-center gap-2">
              <button
                onClick={() => updateURL({ page: page > 1 ? String(page - 1) : null })}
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
                onClick={() => updateURL({ page: String(page + 1) })}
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
    </div>
  );
}
