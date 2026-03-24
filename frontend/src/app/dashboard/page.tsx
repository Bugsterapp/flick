"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion } from "framer-motion";
import { useRouter, usePathname } from "next/navigation";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { issueGroups as groupsApi, analysis as analysisApi, eventAnalysis as eventAnalysisApi, projects as projectsApi, videoApi } from "@/lib/api";
import type { AnalysisFilters } from "@/lib/use-analysis-filters";
import { IssueTableRow } from "@/components/IssueGroupCard";
import {
  Play,
  Loader2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Search,
  X,
  Users,
  Filter,
  Microscope,
  Video,
  Download,
  CheckCircle2,
  AlertCircle,
  Merge,
  MousePointerClick,
} from "lucide-react";

function phaseLabel(phase?: string): string {
  const labels: Record<string, string> = {
    queued: "Queued",
    phase0_discovery: "Discovering sessions",
    phase1_ingestion: "Ingesting replay",
    phase2_v2_pipeline: "Analyzing video",
    phase2_custom_rule: "Custom rule analysis",
    phase3_issue_filtering: "Filtering issues",
    analysis: "Analyzing with LLM",
    persisting: "Saving results",
    notifying: "Notifying integrations",
    event_discovery: "Discovering sessions",
    event_summarisation: "Summarizing sessions",
    event_summarisation_and_validation: "Summarizing & validating sessions",
    pattern_extraction: "Extracting patterns",
    completed: "Completed",
    failed: "Failed",
  };
  return labels[phase || ""] || "Processing";
}

const PAGE_SIZE = 25;

type IssueTab = "open" | "resolved";
type SortBy = "last_seen" | "users";

function useDebounce(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

/**
 * Non-suspending alternative to Next.js useSearchParams().
 * Avoids the Suspense hang that can leave the Issues tab stuck on a loading skeleton.
 */
function useURLSearchParams(tick: number) {
  const pathname = usePathname();
  const [params, setParams] = useState<URLSearchParams>(
    () =>
      typeof window !== "undefined"
        ? new URLSearchParams(window.location.search)
        : new URLSearchParams(),
  );

  useEffect(() => {
    setParams(new URLSearchParams(window.location.search));
  }, [pathname, tick]);

  useEffect(() => {
    const onPopState = () =>
      setParams(new URLSearchParams(window.location.search));
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  return params;
}

export default function DashboardPage() {
  return <DashboardContent />;
}

function DashboardContent() {
  const project = useProject();
  const { isAuthenticated, isAdmin } = useDashboardAuth();
  const queryClient = useQueryClient();
  const router = useRouter();
  const [searchParamsTick, setSearchParamsTick] = useState(0);
  const searchParams = useURLSearchParams(searchParamsTick);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const analysisFilters: AnalysisFilters = project?.analysis_filters ?? {};
  const hasAnalysisFilters = Object.values(analysisFilters).some(
    (v) => v != null && v !== "" && v !== false && v !== 0,
  );
  const [toast, setToast] = useState("");
  const [sessionCount, setSessionCount] = useState(10);
  const [forceReprocess, setForceReprocess] = useState(false);
  const [detectionMode, setDetectionMode] = useState<"video_v2" | "event_summary">("video_v2");
  const [showSortMenu, setShowSortMenu] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [userSearch, setUserSearch] = useState("");
  const sortRef = useRef<HTMLDivElement>(null);
  const userRef = useRef<HTMLDivElement>(null);

  const [showInvestigateModal, setShowInvestigateModal] = useState(false);
  const [investigateEventName, setInvestigateEventName] = useState("");
  const [investigateContext, setInvestigateContext] = useState("");
  const [investigateSessionCount, setInvestigateSessionCount] = useState(10);
  const [showEventDropdown, setShowEventDropdown] = useState(false);
  const eventDropdownRef = useRef<HTMLDivElement>(null);

  const [showVideoModal, setShowVideoModal] = useState(false);
  const [videoSessionId, setVideoSessionId] = useState("");
  const [videoStatus, setVideoStatus] = useState<{
    status: string;
    message: string;
    video_url: string | null;
    error: string | null;
  } | null>(null);
  const videoPollingRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const mergeMut = useMutation({
    mutationFn: () => groupsApi.merge(project.id, Array.from(selected)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
      setSelected(new Set());
      setSelectMode(false);
      setToast("Groups merged successfully");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Merge failed: ${err.message || "Unknown error"}`);
      setTimeout(() => setToast(""), 6000);
    },
  });

  // URL-synced state
  const statusFilter = (searchParams.get("view") as IssueTab) || "open";
  const sortBy = (searchParams.get("sort") as SortBy) || "last_seen";
  const userFilter = searchParams.get("user") || "";
  const page = Number(searchParams.get("page") || "0");
  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const debouncedSearch = useDebounce(searchQuery, 300);

  // Clear selection when leaving select mode or changing filters
  useEffect(() => {
    if (!selectMode) setSelected(new Set());
  }, [selectMode]);
  useEffect(() => {
    setSelected(new Set());
  }, [statusFilter, sortBy, userFilter, debouncedSearch, page]);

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
      setSearchParamsTick((t) => t + 1);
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
    enabled: !!project?.id && isAuthenticated,
    refetchInterval: (query) => {
      const data = query.state.data as any[] | undefined;
      return data?.some((r: any) => r.status === "running") ? 3000 : false;
    },
  });

  const debouncedEventSearch = useDebounce(investigateEventName, 300);
  const { data: eventDefinitions, isLoading: eventsLoading } = useQuery({
    queryKey: ["posthog-event-definitions", project?.id, debouncedEventSearch],
    queryFn: () =>
      projectsApi.getPostHogEventDefinitions(
        project.id,
        debouncedEventSearch || undefined,
        50,
      ),
    enabled: !!project?.id && isAuthenticated && showInvestigateModal,
    staleTime: 60_000,
  });

  const filteredEvents = useMemo(() => {
    const events = eventDefinitions?.events ?? [];
    if (!investigateEventName.trim()) return events;
    const q = investigateEventName.toLowerCase();
    return events.filter((e) => e.name.toLowerCase().includes(q));
  }, [eventDefinitions, investigateEventName]);

  useEffect(() => {
    if (!showEventDropdown) return;
    function handleClick(e: MouseEvent) {
      if (eventDropdownRef.current && !eventDropdownRef.current.contains(e.target as Node)) {
        setShowEventDropdown(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [showEventDropdown]);

  const latestRun = runs[0];
  const isRunning = latestRun?.status === "running";

  const startAnalysis = useMutation({
    mutationFn: () => {
      if (detectionMode === "event_summary") {
        return eventAnalysisApi.start(project.id, sessionCount, forceReprocess, undefined, hasAnalysisFilters ? analysisFilters : undefined);
      }
      return analysisApi.start(project.id, sessionCount, forceReprocess, undefined, detectionMode, hasAnalysisFilters ? analysisFilters : undefined);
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

  const startInvestigation = useMutation({
    mutationFn: () =>
      analysisApi.startEventInvestigation(
        project.id,
        investigateEventName,
        investigateContext || undefined,
        investigateSessionCount,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["analysis-runs"] });
      setShowInvestigateModal(false);
      setInvestigateEventName("");
      setInvestigateContext("");
      setInvestigateSessionCount(10);
    },
    onError: (err: any) => {
      const detail = err?.detail;
      if (typeof detail === "object" && detail?.remaining_seconds != null) {
        const mins = Math.floor(detail.remaining_seconds / 60);
        const secs = detail.remaining_seconds % 60;
        setToast(`Analysis in progress. Try again in ${mins}m ${secs}s.`);
      } else {
        setToast(`Error: ${err.message || "Failed to start investigation"}`);
      }
      setTimeout(() => setToast(""), 6000);
    },
  });

  const startVideoReconstruction = useMutation({
    mutationFn: () => videoApi.start(project.id, videoSessionId.trim()),
    onSuccess: (data) => {
      setVideoStatus(data);
      if (data.status === "completed") return;
      if (videoPollingRef.current) clearInterval(videoPollingRef.current);
      videoPollingRef.current = setInterval(async () => {
        try {
          const s = await videoApi.status(project.id, videoSessionId.trim());
          setVideoStatus(s);
          if (s.status === "completed" || s.status === "failed") {
            if (videoPollingRef.current) clearInterval(videoPollingRef.current);
            videoPollingRef.current = null;
          }
        } catch {
          if (videoPollingRef.current) clearInterval(videoPollingRef.current);
          videoPollingRef.current = null;
        }
      }, 3000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message || "Failed to start video reconstruction"}`);
      setTimeout(() => setToast(""), 6000);
    },
  });

  useEffect(() => {
    return () => {
      if (videoPollingRef.current) clearInterval(videoPollingRef.current);
    };
  }, []);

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
    { key: "users", label: "Affected Users" },
  ];

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {showInvestigateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden">
            <div className="flex items-center justify-between px-6 py-4 border-b border-dark-900/10">
              <div className="flex items-center gap-2">
                <Microscope className="h-4 w-4 text-dark-600" />
                <h2 className="text-sm font-semibold text-dark-900">Investigate Event</h2>
              </div>
              <button
                onClick={() => setShowInvestigateModal(false)}
                className="p-1 rounded-lg text-dark-600/50 hover:text-dark-900 hover:bg-vanilla-100 transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="px-6 py-5 space-y-4">
              <div ref={eventDropdownRef} className="relative">
                <label className="block text-xs font-mono font-medium text-dark-600 mb-1.5">
                  PostHog Event Name *
                </label>
                <div className="relative">
                  <input
                    type="text"
                    value={investigateEventName}
                    onChange={(e) => {
                      setInvestigateEventName(e.target.value);
                      setShowEventDropdown(true);
                    }}
                    onFocus={() => setShowEventDropdown(true)}
                    placeholder="Search or type an event name..."
                    className="w-full px-3 py-2 pr-8 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                    autoFocus
                  />
                  <ChevronDown className="absolute right-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-dark-400 pointer-events-none" />
                </div>
                {showEventDropdown && (
                  <div className="absolute z-10 mt-1 w-full bg-white border border-dark-900/10 rounded-xl shadow-lg max-h-48 overflow-y-auto">
                    {eventsLoading ? (
                      <div className="flex items-center justify-center py-4">
                        <Loader2 className="h-4 w-4 animate-spin text-dark-400" />
                      </div>
                    ) : filteredEvents.length > 0 ? (
                      filteredEvents.map((ev) => (
                        <button
                          key={ev.name}
                          type="button"
                          onClick={() => {
                            setInvestigateEventName(ev.name);
                            setShowEventDropdown(false);
                          }}
                          className={`w-full text-left px-3 py-2 text-sm hover:bg-vanilla-100 transition-colors first:rounded-t-xl last:rounded-b-xl ${
                            ev.name === investigateEventName ? "bg-sky-50 text-sky-700" : "text-dark-900"
                          }`}
                        >
                          <span className="font-mono text-xs">{ev.name}</span>
                          {ev.last_seen_at && (
                            <span className="ml-2 text-[10px] text-dark-400">
                              {new Date(ev.last_seen_at).toLocaleDateString()}
                            </span>
                          )}
                        </button>
                      ))
                    ) : (
                      <div className="px-3 py-3 text-xs text-dark-400 text-center">
                        {investigateEventName.trim()
                          ? "No matching events — you can still use this name"
                          : "No custom events found"}
                      </div>
                    )}
                  </div>
                )}
              </div>
              <div>
                <label className="block text-xs font-mono font-medium text-dark-600 mb-1.5">
                  What to look for
                </label>
                <textarea
                  value={investigateContext}
                  onChange={(e) => setInvestigateContext(e.target.value)}
                  placeholder="Check if the credit balance updates correctly after the user completes a purchase"
                  rows={3}
                  className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all resize-none"
                />
                <p className="text-[10px] text-dark-400 mt-1">
                  Optional. Tells the AI what specific behavior to analyze in the before/after screenshots.
                </p>
              </div>
              <div>
                <label className="block text-xs font-mono font-medium text-dark-600 mb-1.5">
                  Sessions to analyze
                </label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={investigateSessionCount}
                  onChange={(e) => setInvestigateSessionCount(Math.max(1, Math.min(100, Number(e.target.value) || 1)))}
                  className="w-20 px-3 py-2 border border-dark-900/10 rounded-xl text-sm font-mono text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all text-center [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                />
              </div>
            </div>
            <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-dark-900/10 bg-vanilla-50">
              <button
                onClick={() => setShowInvestigateModal(false)}
                className="px-3 py-1.5 text-xs font-medium text-dark-600 rounded-lg hover:bg-vanilla-100 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => startInvestigation.mutate()}
                disabled={!investigateEventName.trim() || startInvestigation.isPending}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-sky-500 disabled:opacity-50 transition-colors"
              >
                {startInvestigation.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Microscope className="h-3.5 w-3.5" />
                )}
                Start Investigation
              </button>
            </div>
          </div>
        </div>
      )}

      {showVideoModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden">
            <div className="flex items-center justify-between px-6 py-4 border-b border-dark-900/10">
              <div className="flex items-center gap-2">
                <Video className="h-4 w-4 text-dark-600" />
                <h2 className="text-sm font-semibold text-dark-900">Record Session Video</h2>
              </div>
              <button
                onClick={() => {
                  setShowVideoModal(false);
                  setVideoStatus(null);
                  setVideoSessionId("");
                  if (videoPollingRef.current) clearInterval(videoPollingRef.current);
                }}
                className="p-1 rounded-lg text-dark-600/50 hover:text-dark-900 hover:bg-vanilla-100 transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="px-6 py-5 space-y-4">
              <div>
                <label className="block text-xs font-mono font-medium text-dark-600 mb-1.5">
                  PostHog Session ID *
                </label>
                <input
                  type="text"
                  value={videoSessionId}
                  onChange={(e) => setVideoSessionId(e.target.value)}
                  placeholder="e.g. 019cd8f8-ce6e-7e09-803a-0ed8c2a7841e"
                  className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm font-mono text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                  autoFocus
                  disabled={videoStatus?.status === "ingesting" || videoStatus?.status === "recording"}
                />
                <p className="text-[10px] text-dark-400 mt-1">
                  Reconstructs the full session replay as a downloadable WebM video.
                </p>
              </div>

              {videoStatus && (
                <div className={`rounded-xl px-4 py-3 text-sm ${
                  videoStatus.status === "completed"
                    ? "bg-emerald-50 border border-emerald-200"
                    : videoStatus.status === "failed"
                    ? "bg-red-50 border border-red-200"
                    : "bg-sky-50 border border-sky-200"
                }`}>
                  <div className="flex items-center gap-2">
                    {(videoStatus.status === "ingesting" || videoStatus.status === "recording" || videoStatus.status === "queued") && (
                      <Loader2 className="h-4 w-4 animate-spin text-sky-500 shrink-0" />
                    )}
                    {videoStatus.status === "completed" && (
                      <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                    )}
                    {videoStatus.status === "failed" && (
                      <AlertCircle className="h-4 w-4 text-red-500 shrink-0" />
                    )}
                    <span className={`text-xs font-medium ${
                      videoStatus.status === "completed"
                        ? "text-emerald-700"
                        : videoStatus.status === "failed"
                        ? "text-red-700"
                        : "text-sky-700"
                    }`}>
                      {videoStatus.message}
                    </span>
                  </div>
                  {videoStatus.status === "completed" && videoStatus.video_url && (
                    <button
                      onClick={async () => {
                        try {
                          const { getAccessToken } = await import("@/lib/auth");
                          const token = await getAccessToken();
                          const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
                          const res = await fetch(`${base}${videoStatus.video_url}`, {
                            headers: { Authorization: `Bearer ${token}` },
                          });
                          if (!res.ok) throw new Error(`Download failed: ${res.status}`);
                          const blob = await res.blob();
                          const url = URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = url;
                          a.download = `session_${videoSessionId.trim()}.webm`;
                          document.body.appendChild(a);
                          a.click();
                          a.remove();
                          URL.revokeObjectURL(url);
                        } catch (err: any) {
                          setToast(`Download failed: ${err.message}`);
                          setTimeout(() => setToast(""), 6000);
                        }
                      }}
                      className="inline-flex items-center gap-1.5 mt-2 px-3 py-1.5 text-xs font-medium bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 transition-colors"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download Video
                    </button>
                  )}
                </div>
              )}
            </div>
            <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-dark-900/10 bg-vanilla-50">
              <button
                onClick={() => {
                  setShowVideoModal(false);
                  setVideoStatus(null);
                  setVideoSessionId("");
                  if (videoPollingRef.current) clearInterval(videoPollingRef.current);
                }}
                className="px-3 py-1.5 text-xs font-medium text-dark-600 rounded-lg hover:bg-vanilla-100 transition-colors"
              >
                Close
              </button>
              <button
                onClick={() => startVideoReconstruction.mutate()}
                disabled={
                  !videoSessionId.trim() ||
                  startVideoReconstruction.isPending ||
                  videoStatus?.status === "ingesting" ||
                  videoStatus?.status === "recording"
                }
                className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-sky-500 disabled:opacity-50 transition-colors"
              >
                {startVideoReconstruction.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Video className="h-3.5 w-3.5" />
                )}
                Reconstruct Video
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Header */}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Issues</h1>
          <p className="text-sm text-dark-600 mt-0.5">
            Triage and manage UX issues detected by Bugster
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
              <div className="flex items-center gap-2">
                {hasAnalysisFilters && (
                  <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-sky-50 border border-sky-200 text-[10px] font-mono font-bold uppercase tracking-wider text-sky-700">
                    <Filter className="h-3 w-3" />
                    Filtered
                  </span>
                )}
                <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={forceReprocess}
                    onChange={(e) => setForceReprocess(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer"
                  />
                  <span className="text-xs text-dark-600">Force</span>
                </label>
                <select
                  value={detectionMode}
                  onChange={(e) => setDetectionMode(e.target.value as "video_v2" | "event_summary")}
                  className="px-2 py-1.5 text-xs font-medium text-dark-700 bg-white border border-dark-900/10 rounded-lg outline-none focus:ring-1 focus:ring-dark-900/20 cursor-pointer"
                >
                  <option value="video_v2">Video V2</option>
                  <option value="event_summary">Event Summary</option>
                </select>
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
                <button
                  onClick={() => setShowInvestigateModal(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-dark-900/10 rounded-lg text-dark-700 bg-white hover:bg-vanilla-100 transition-colors"
                >
                  <Microscope className="h-3.5 w-3.5" />
                  Investigate Event
                </button>
                <button
                  onClick={() => setShowVideoModal(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-dark-900/10 rounded-lg text-dark-700 bg-white hover:bg-vanilla-100 transition-colors"
                >
                  <Video className="h-3.5 w-3.5" />
                  Record Session
                </button>
              </div>
            )
          )}
        </div>
      </div>

      {/* Toolbar: Search + Filters + Sort */}
      {!(allGroups.length === 0 && !hasActiveFilters && !isLoading) && (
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
              {userFilter ? (
                <span
                  role="button"
                  onClick={(e) => { e.stopPropagation(); updateURL({ user: null }); }}
                  className="ml-0.5 p-0.5 rounded hover:bg-sky-200/60 transition-colors"
                >
                  <X className="h-3 w-3" />
                </span>
              ) : (
                <ChevronDown className="h-3 w-3 opacity-50" />
              )}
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

        {/* Select mode toggle */}
        <button
          onClick={() => setSelectMode(!selectMode)}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-medium rounded-lg border transition-colors ${
            selectMode
              ? "bg-dark-900 text-white border-dark-900"
              : "bg-white border-dark-900/10 text-dark-600 hover:bg-dark-900/5"
          }`}
        >
          <MousePointerClick className="h-3.5 w-3.5" />
          {selectMode ? "Cancel" : "Select"}
        </button>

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
      )}

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {isLoading ? (
            <div className="max-w-[1400px] mx-auto w-full">
              <div className="bg-white border border-dark-900/10 rounded-xl overflow-hidden">
                {[1, 2, 3, 4, 5].map((i) => (
                  <div key={i} className="grid grid-cols-[auto_1fr_80px_80px_80px_80px_24px] gap-4 items-center px-4 py-3 border-b border-dark-900/10 last:border-b-0">
                    <div className="w-2 h-2 rounded-full bg-gray-200 animate-pulse" />
                    <div className="min-w-0 flex flex-col gap-1.5">
                      <div className="w-3/4 h-4 bg-gray-200 rounded animate-pulse" />
                      <div className="w-1/2 h-3 bg-gray-100 rounded animate-pulse" />
                    </div>
                    <div className="h-4 w-8 mx-auto bg-gray-200 rounded animate-pulse" />
                    <div className="h-4 w-8 mx-auto bg-gray-200 rounded animate-pulse" />
                    <div className="h-4 w-12 mx-auto bg-gray-200 rounded animate-pulse" />
                    <div className="h-4 w-12 ml-auto bg-gray-200 rounded animate-pulse" />
                    <div className="h-4 w-4 bg-gray-200 rounded animate-pulse" />
                  </div>
                ))}
              </div>
            </div>
        ) : allGroups.length === 0 && !hasActiveFilters ? (
          <div className="h-full flex items-center justify-center min-h-[400px] pb-20">
            <div className="text-center max-w-md mx-auto space-y-5">
              <div className="relative mx-auto w-16 h-16 flex items-center justify-center -rotate-45">
                <motion.img
                  src="/chamaleon-footprint.svg"
                  className="absolute w-16 h-auto object-contain"
                  style={{
                    clipPath: "inset(0 50% 0 0)",
                    filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                    y: -2,
                    x: 2,
                  }}
                  animate={{ opacity: [0, 1, 1, 0, 0] }}
                  transition={{ duration: 2, repeat: Infinity, times: [0, 0.1, 0.4, 0.5, 1], ease: "linear" }}
                />
                <motion.img
                  src="/chamaleon-footprint.svg"
                  className="absolute w-16 h-auto object-contain"
                  style={{
                    clipPath: "inset(0 0 0 50%)",
                    filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                    y: 10,
                    x: -10,
                  }}
                  animate={{ opacity: [0, 0, 1, 1, 0] }}
                  transition={{ duration: 2, repeat: Infinity, times: [0, 0.5, 0.6, 0.9, 1], ease: "linear" }}
                />
              </div>
              <div className="space-y-2">
                <p className="text-sm font-medium text-dark-800">
                  Welcome to the beta!
                </p>
                <p className="text-sm text-dark-500 leading-relaxed">
                  The Bugster team is reviewing your setup and will begin analyzing sessions shortly.
                  Once bugs are detected and approved, they&apos;ll show up right here. We&apos;ll notify you when your first issues land.
                </p>
              </div>
            </div>
          </div>
        ) : allGroups.length === 0 && hasActiveFilters ? (
          <div className="h-full flex items-center justify-center min-h-[300px] pb-20">
            <div className="text-center max-w-sm mx-auto space-y-3">
              <p className="text-sm text-dark-600 leading-relaxed">
                No matching issues. Try adjusting your search or filters.
              </p>
              <button
                onClick={() => {
                  setSearchQuery("");
                  updateURL({ view: "open", user: null, sort: null, q: null });
                }}
                className="text-xs font-medium text-dark-600/60 hover:text-dark-900 transition-colors"
              >
                Clear filters
              </button>
            </div>
          </div>
        ) : (
          <div
            className={`max-w-[1400px] mx-auto w-full transition-opacity duration-200 ${
              isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
            }`}
          >
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className={`grid ${selectMode ? "grid-cols-[32px_auto_1fr_80px_80px_80px_80px_24px]" : "grid-cols-[auto_1fr_80px_80px_80px_80px_24px]"} gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]`}>
                {selectMode && (
                  <div className="flex items-center justify-center">
                    <input
                      type="checkbox"
                      checked={allGroups.length > 0 && selected.size === allGroups.length}
                      onChange={() => {
                        if (selected.size === allGroups.length) {
                          setSelected(new Set());
                        } else {
                          setSelected(new Set(allGroups.map((g: any) => g.id)));
                        }
                      }}
                      className="h-4 w-4 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer"
                    />
                  </div>
                )}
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
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-center">
                  First Seen
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-right">
                  Last Seen
                </span>
                <div className="w-6" />
              </div>

              <div className="divide-y divide-dark-900/5">
                {allGroups.map((group: any) => (
                  <IssueTableRow
                    key={group.id}
                    group={group}
                    selectable={selectMode}
                    isSelected={selected.has(group.id)}
                    onToggle={(id) =>
                      setSelected((prev) => {
                        const next = new Set(prev);
                        if (next.has(id)) next.delete(id);
                        else next.add(id);
                        return next;
                      })
                    }
                  />
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Floating merge bar */}
        {selectMode && selected.size >= 2 && (
          <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 flex items-center gap-3 bg-dark-900 text-white px-5 py-3 rounded-xl shadow-2xl">
            <span className="text-sm font-mono">{selected.size} selected</span>
            <button
              onClick={() => mergeMut.mutate()}
              disabled={mergeMut.isPending}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-sky-500 text-white rounded-lg hover:bg-sky-400 disabled:opacity-50 transition-colors"
            >
              {mergeMut.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Merge className="h-3.5 w-3.5" />
              )}
              Merge Groups
            </button>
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
