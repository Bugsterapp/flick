"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis, integrations as intApi, issueGroups as groupsApi } from "@/lib/api";
import { cn, resolvePosthogOpenReplayUrl, formatReplayTimestamp } from "@/lib/utils";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { useState, useEffect, useRef, useMemo } from "react";
import {
  Activity,
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  FileText,
  Globe,
  Laptop,
  Loader2,
  Monitor,
  Play,
  Send,
  Terminal,
  User,
  Wifi,
} from "lucide-react";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "--:--:--";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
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

function formatDurationMs(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms >= 1_000) return `${(ms / 1_000).toFixed(2)}s`;
  return `${Math.round(ms)}ms`;
}

function formatSize(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes >= 1_048_576) return `${(bytes / 1_048_576).toFixed(1)} MB`;
  if (bytes >= 1_024) return `${(bytes / 1_024).toFixed(0)} KB`;
  return `${bytes} B`;
}

const LEVEL_STYLES: Record<string, { badge: string; row: string }> = {
  error: { badge: "bg-red-100 text-red-700 border-red-200", row: "bg-red-50/40" },
  warn: { badge: "bg-amber-100 text-amber-700 border-amber-200", row: "bg-amber-50/30" },
  warning: { badge: "bg-amber-100 text-amber-700 border-amber-200", row: "bg-amber-50/30" },
  info: { badge: "bg-blue-100 text-blue-700 border-blue-200", row: "" },
  log: { badge: "bg-gray-100 text-gray-600 border-gray-200", row: "" },
  debug: { badge: "bg-gray-100 text-gray-500 border-gray-200", row: "" },
};

const STATUS_STYLES: Record<string, string> = {
  "2": "text-green-700 bg-green-50 border-green-200",
  "3": "text-amber-700 bg-amber-50 border-amber-200",
  "4": "text-red-600 bg-red-50 border-red-200",
  "5": "text-red-700 bg-red-100 border-red-300",
};

function ConsoleLogsList({ entries }: { entries: { timestamp: number; level: string; message: string; trace?: string | null }[] }) {
  if (entries.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Terminal className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No console logs available</p>
      </div>
    );
  }
  return (
    <div className="space-y-1 max-h-64 overflow-y-auto">
      {entries.map((entry, i) => {
        const style = LEVEL_STYLES[entry.level] || LEVEL_STYLES.log;
        return (
          <div key={i} className={`flex items-start gap-2 px-2.5 py-1.5 rounded-lg text-xs ${style.row}`}>
            <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-medium uppercase border leading-none mt-0.5 ${style.badge}`}>
              {entry.level}
            </span>
            <span className="font-mono text-dark-900 break-all whitespace-pre-wrap leading-relaxed min-w-0">
              {entry.message}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function NetworkRequestsList({ requests }: { requests: { timestamp: number; url: string; method?: string; status?: number | null; duration_ms?: number | null; response_size?: number | null }[] }) {
  if (requests.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Wifi className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No network requests available</p>
      </div>
    );
  }
  return (
    <div className="space-y-1 max-h-64 overflow-y-auto">
      {requests.map((req, i) => {
        const statusGroup = req.status != null ? String(req.status)[0] : null;
        const statusStyle = statusGroup ? STATUS_STYLES[statusGroup] || "text-gray-600 bg-gray-50 border-gray-200" : "text-gray-400 bg-gray-50 border-gray-200";
        const isError = statusGroup === "4" || statusGroup === "5";
        return (
          <div key={i} className={`flex items-start gap-2 px-2.5 py-1.5 rounded-lg text-xs ${isError ? "bg-red-50/30" : ""}`}>
            <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold uppercase bg-gray-100 text-gray-600 border border-gray-200 leading-none mt-0.5">
              {req.method || "GET"}
            </span>
            <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-medium border leading-none mt-0.5 ${statusStyle}`}>
              {req.status ?? "—"}
            </span>
            <span className="font-mono text-dark-900 truncate min-w-0 mt-0.5" title={req.url}>
              {req.url}
            </span>
            <div className="shrink-0 flex items-center gap-2 ml-auto text-dark-600/50 font-mono mt-0.5">
              <span>{formatDurationMs(req.duration_ms)}</span>
              <span>{formatSize(req.response_size)}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const VISIBLE_USERS = 3;

function AffectedUsersSection({ users }: { users: string[] }) {
  const [expanded, setExpanded] = useState(false);
  const hasOverflow = users.length > VISIBLE_USERS;
  const visible = expanded ? users : users.slice(0, VISIBLE_USERS);
  const hiddenCount = users.length - VISIBLE_USERS;

  return (
    <section>
      <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3 flex items-center gap-2">
        <User className="h-4 w-4 text-dark-600/50" />
        Affected Users
        <span className="text-dark-600/40 font-normal text-xs ml-1">({users.length})</span>
      </h2>
      <ul className="space-y-1">
        {visible.map((user) => (
          <li
            key={user}
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-vanilla-100 border border-dark-900/5 text-xs text-dark-900"
          >
            <span className="w-5 h-5 rounded-full bg-dark-900/8 flex items-center justify-center text-[10px] font-semibold text-dark-600 uppercase shrink-0">
              {user[0]}
            </span>
            <span className="min-w-0 break-all">{user}</span>
          </li>
        ))}
      </ul>
      {hasOverflow && (
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          className="mt-2 text-xs font-medium text-dark-600/60 hover:text-dark-900 transition-colors"
        >
          {expanded ? "Show less" : `+${hiddenCount} more`}
        </button>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function PatternSessionDetailPage() {
  const { reportId, sessionId } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();
  const { isAuthenticated } = useDashboardAuth();

  // State
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [expandedSegment, setExpandedSegment] = useState<number | null>(null);
  const [reportCopied, setReportCopied] = useState(false);
  const embedFixAttempted = useRef(false);
  const [showActionsMenu, setShowActionsMenu] = useState(false);
  const actionsRef = useRef<HTMLDivElement>(null);
  const [stepsCopied, setStepsCopied] = useState(false);
  const [contextTab, setContextTab] = useState<"session" | "console" | "network">("session");
  const [rightTab, setRightTab] = useState<"detail" | "timeline" | "context">("detail");
  const [iframeKey, setIframeKey] = useState(0);
  const [timelineSeekMs, setTimelineSeekMs] = useState<number | null>(null);
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);

  // Queries
  const { data: report } = useQuery({
    queryKey: ["pattern-report", project?.id, reportId],
    queryFn: () => eventAnalysis.getPattern(project.id, reportId as string),
    enabled: !!project?.id && !!reportId && isAuthenticated,
  });

  const allPatterns = report?.patterns?.patterns || [];
  const matchingPattern = allPatterns.find((p: any) =>
    (p.examples || []).some((ex: any) => ex.session_id === sessionId),
  );
  const displayGroup = matchingPattern || null;

  const [selectedOcc, setSelectedOcc] = useState<any>(null);

  const displayOccurrences = useMemo(() => {
    return matchingPattern?.examples || [];
  }, [matchingPattern]);

  useEffect(() => {
    if (displayOccurrences.length > 0 && !selectedOcc) {
      const initial = displayOccurrences.find((ex: any) => ex.session_id === sessionId) || displayOccurrences[0];
      setSelectedOcc(initial);
    }
  }, [displayOccurrences, selectedOcc, sessionId]);

  const { data: summary, isLoading: summaryLoading } = useQuery({
    queryKey: ["session-summary", project?.id, sessionId],
    queryFn: () => eventAnalysis.getSummary(project.id, sessionId as string),
    enabled: !!project?.id && !!sessionId && isAuthenticated,
  });

  // Mutations
  const enableEmbed = useMutation({
    mutationFn: () =>
      eventAnalysis.enableReplayEmbed(project.id, sessionId as string),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["session-summary", project?.id, sessionId],
      });
    },
  });

  const updateGroup = useMutation({
    mutationFn: (data: any) => groupsApi.update(project.id, matchingPattern?.id as string, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pattern-report"] });
    },
  });

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
    staleTime: 300_000,
  });

  // Close actions menu on click outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (actionsRef.current && !actionsRef.current.contains(event.target as Node)) {
        setShowActionsMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Effects
  useEffect(() => {
    if (
      summary &&
      summary.replay_url &&
      !summary.replay_embed_token &&
      !embedFixAttempted.current
    ) {
      embedFixAttempted.current = true;
      enableEmbed.mutate();
    }
  }, [summary]);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
    embedFixAttempted.current = false;
  }, [sessionId]);

  const enrichedSelectedOcc = useMemo(() => {
    if (!selectedOcc) return null;
    return selectedOcc;
  }, [selectedOcc]);

  // Build event_id → replay_offset_ms lookup from session_metadata
  const getReplayOffsetMs = useMemo(() => {
    const meta = summary?.session_metadata || {};
    const tsMap: Record<string, number> = meta.event_id_to_timestamp_ms || {};
    const startTime = meta.start_time;
    let startMs: number | null = null;
    if (startTime) {
      try {
        const dt = new Date(typeof startTime === "string" ? startTime.replace("Z", "+00:00") : startTime);
        startMs = dt.getTime();
      } catch { /* ignore */ }
    }
    return (eventId: string | undefined | null): number | null => {
      if (!eventId || !startMs) return null;
      const tsMs = tsMap[eventId];
      if (tsMs == null) return null;
      return Math.max(0, tsMs - startMs!);
    };
  }, [summary?.session_metadata]);

  // Early returns
  if (summaryLoading) {
    return (
      <div className="h-screen flex items-center justify-center bg-vanilla-100">
        <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="h-screen flex flex-col items-center justify-center bg-vanilla-100">
        <p className="text-sm text-dark-600/60">Session summary not found</p>
        <button
          onClick={() => router.back()}
          className="mt-4 text-sm text-sky-600 hover:text-sky-700"
        >
          Go back
        </button>
      </div>
    );
  }

  // Derived data
  const summaryData = summary.summary || {};
  const segments: any[] = summaryData.segments || [];
  const segmentOutcomes: any[] = summaryData.segment_outcomes || [];
  const sessionOutcome = summaryData.session_outcome || {};
  const meta = summary.session_metadata || {};
  const consoleLogs: any[] = meta.console_logs || [];
  const networkRequests: any[] = meta.network_requests || [];
  const replayUrl = summary.replay_url;
  const replayEmbedToken = summary.replay_embed_token;

  const matchingExample = matchingPattern
    ? (matchingPattern.examples || []).find(
        (ex: any) => ex.session_id === sessionId,
      )
    : undefined;

  const replayTimestampMs = enrichedSelectedOcc?.replay_offset_ms;

  const activeSeekMs = timelineSeekMs ?? replayTimestampMs;

  const replaySeekUrl =
    replayUrl && activeSeekMs != null
      ? (() => {
          try {
            const u = new URL(replayUrl);
            u.searchParams.set("t", String(Math.floor(activeSeekMs / 1000)));
            return u.toString();
          } catch {
            return `${replayUrl}&t=${Math.floor(activeSeekMs / 1000)}`;
          }
        })()
      : replayUrl;

  const posthogExternalUrl = resolvePosthogOpenReplayUrl({
    replayUrl: replayEmbedToken ? undefined : replayUrl,
    posthogHost: project?.posthog_host,
    posthogProjectId: project?.posthog_project_id,
    sessionId: sessionId as string,
    seekToSeconds: replayTimestampMs != null ? replayTimestampMs / 1000 : undefined,
  });

  const affectedUsersList = Array.from(
    new Set(displayOccurrences.map((o: any) => o.person_display || o.distinct_id || o.session_metadata?.person || o.session_id))
  ).filter(Boolean) as string[];

  const isResolved =
    displayGroup?.status === "resolved" ||
    displayGroup?.feedback === "false_positive" ||
    displayGroup?.feedback === "not_relevant";

  // Copy for AI
  function copyBugReport() {
    const parts: string[] = [];
    parts.push("Fix the following bug:");

    const identity = [
      `**Bug:** ${matchingPattern?.name || "Unknown"}`,
      matchingPattern?.severity && `**Severity:** ${matchingPattern.severity}`,
      matchingPattern?.pattern_type && `**Type:** ${matchingPattern.pattern_type}`,
      (matchingExample?.current_url || meta.start_url) && `**Page URL:** ${matchingExample?.current_url || meta.start_url}`,
      matchingExample?.element_tag && `**Affected element:** ${matchingExample.element_tag}${matchingExample.element_text ? ` "${matchingExample.element_text}"` : ""}`,
    ].filter(Boolean);
    parts.push(identity.join("\n"));

    if (matchingPattern?.description) {
      parts.push(`## What is broken\n${matchingPattern.description}`);
    }

    // Session timeline as steps
    if (segments.length > 0) {
      const steps = segments
        .map((seg: any, i: number) => {
          const outcome = segmentOutcomes.find((o: any) => o.segment_index === seg.index);
          return `${i + 1}. ${seg.name}${outcome ? ` — ${outcome.summary}` : ""}`;
        })
        .join("\n");
      parts.push(`## Session timeline\n${steps}`);
    }

    // Environment
    const envItems = [
      meta.$browser && `- Browser: ${meta.$browser}`,
      meta.$os && `- OS: ${meta.$os}`,
      summary.created_at && `- Time: ${new Date(summary.created_at).toISOString()}`,
    ].filter(Boolean);
    if (envItems.length) {
      parts.push(`## Environment\n${envItems.join("\n")}`);
    }

    // Session replay link
    const replayLink = posthogExternalUrl || replayUrl;
    if (replayLink) {
      parts.push(`## Session replay\n${replayLink}`);
    }

    parts.push("---\nTo verify: reproduce the steps above and confirm the bug no longer occurs.");

    navigator.clipboard.writeText(parts.join("\n\n")).then(() => {
      setReportCopied(true);
      setTimeout(() => setReportCopied(false), 2000);
    }).catch(() => {});
  }

  function jumpToMoment() {
    if (replayTimestampMs != null) {
      setTimelineSeekMs(null);
      setIframeKey((k: number) => k + 1);
      setIframeLoading(true);
    }
  }

  function seekToTimestamp(offsetMs: number) {
    setTimelineSeekMs(offsetMs);
    setIframeKey((k: number) => k + 1);
    setIframeLoading(true);
  }

  function copyStepsToClipboard() {
    if (!selectedOcc?.user_journey) return;
    const text = selectedOcc.user_journey
      .map((step: any, i: number) => {
        const label = typeof step === "string" ? step : step.action || step.page || JSON.stringify(step);
        return `${i + 1}. ${label}`;
      })
      .join("\n");
    navigator.clipboard.writeText(text);
    setStepsCopied(true);
    setTimeout(() => setStepsCopied(false), 2000);
  }

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  return (
    <div className="h-screen flex flex-col bg-vanilla-100 overflow-hidden">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-dark-900 text-white px-4 py-2.5 rounded-lg shadow-lg text-sm font-medium flex items-center gap-2">
          <Check className="h-4 w-4 text-green-400" />
          {toast.message}
        </div>
      )}

      {/* ================================================================= */}
      {/* Header                                                            */}
      {/* ================================================================= */}
      <div className="flex items-center justify-between h-16 px-6 border-b border-dark-900/10 bg-white shrink-0 z-10">
        <div className="flex items-center gap-4 min-w-0">
          <button
            onClick={() => router.push("/dashboard")}
            className="flex items-center gap-1.5 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">Back to Issues</span>
          </button>
          <div className="w-px h-4 bg-dark-900/10" />
          <div className="flex items-center gap-3 min-w-0">
            {matchingPattern ? (
              <>
                <SeverityBadge severity={matchingPattern.severity} />
                {matchingPattern.pattern_type && (
                  <TypeBadge type={matchingPattern.pattern_type} />
                )}
                <h1 className="text-sm font-semibold text-dark-900 truncate max-w-lg" title={matchingPattern.name}>
                  {matchingPattern.name}
                </h1>
              </>
            ) : (
              <span className="text-dark-600/40 text-sm">...</span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {/* Status badge */}
          <span
            className={cn(
              "inline-flex items-center px-2.5 py-1 text-[10px] font-mono font-bold uppercase tracking-wider rounded-lg border",
              isResolved
                ? "bg-green-50 text-green-600 border-green-200"
                : "bg-sky-50 text-sky-600 border-sky-200",
            )}
          >
            {isResolved ? "Resolved" : "Open"}
          </span>

          {/* Actions dropdown */}
          <div className="relative" ref={actionsRef}>
            <button
              onClick={() => setShowActionsMenu(!showActionsMenu)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600 hover:bg-vanilla-100 transition-colors"
            >
              Actions
              <ChevronDown className="h-3.5 w-3.5 opacity-50" />
            </button>
            {showActionsMenu && (
              <div className="absolute top-full right-0 mt-1 w-48 bg-white border border-dark-900/10 rounded-lg shadow-lg overflow-hidden py-1 z-50">
                <button
                  onClick={() => {
                    copyBugReport();
                    setShowActionsMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-dark-900 hover:bg-vanilla-100 flex items-center gap-2"
                >
                  <Copy className="h-3.5 w-3.5 text-dark-600/50" />
                  {reportCopied ? "Copied!" : "Copy for AI"}
                </button>
                <button
                  disabled
                  className="w-full text-left px-3 py-2 text-sm text-dark-600/40 flex items-center gap-2 cursor-not-allowed"
                >
                  <Send className="h-3.5 w-3.5" />
                  Create a ticket
                  <span className="ml-auto text-[10px] font-mono text-dark-600/30">Soon</span>
                </button>
                <div className="border-t border-dark-900/5 my-1" />
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "resolved" });
                    setShowActionsMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-green-700 hover:bg-vanilla-100 flex items-center gap-2"
                >
                  <Check className="h-3.5 w-3.5" />
                  Resolve
                </button>
                <button
                  onClick={() => {
                    updateGroup.mutate({ feedback: "not_relevant", status: "open" });
                    setShowActionsMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-dark-600 hover:bg-vanilla-100 flex items-center gap-2"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  Dismiss
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ================================================================= */}
      {/* Two-column layout                                                 */}
      {/* ================================================================= */}
      <div className="flex-1 flex overflow-hidden">

        {/* =============================================================== */}
        {/* LEFT: Video + Context Tabs                                      */}
        {/* =============================================================== */}
        <div className="flex-[6] overflow-y-auto bg-vanilla-100 flex flex-col">
          <div className="p-6 lg:p-10 flex-1">
            <div className="w-full bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden flex flex-col">
              {/* Video player */}
              <div className="w-full bg-[#1A1A1A] aspect-video relative flex flex-col">
                {replayEmbedToken && replayUrl && !iframeError ? (
                  <>
                    {iframeLoading && (
                      <div className="absolute inset-0 flex items-center justify-center z-10">
                        <Loader2 className="h-8 w-8 animate-spin text-dark-600/50" />
                      </div>
                    )}
                    <iframe
                      key={iframeKey}
                      src={replaySeekUrl}
                      className="w-full h-full"
                      allow="fullscreen"
                      style={{ border: "none" }}
                      onLoad={() => setIframeLoading(false)}
                      onError={() => {
                        setIframeLoading(false);
                        setIframeError(true);
                      }}
                    />
                  </>
                ) : replayUrl && enableEmbed.isPending ? (
                  <div className="m-auto text-center flex flex-col items-center">
                    <Loader2 className="h-8 w-8 animate-spin mb-3 text-dark-600/30" />
                    <p className="text-sm text-dark-600/30">Loading replay...</p>
                  </div>
                ) : replayUrl ? (
                  <div className="m-auto text-center flex flex-col items-center">
                    <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
                    <p className="text-sm font-medium text-dark-600/30">
                      {iframeError ? "Replay failed to load" : "Replay embedding unavailable"}
                    </p>
                    <a
                      href={posthogExternalUrl ?? replayUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-4 inline-flex items-center gap-1.5 px-5 py-2.5 text-sm font-medium bg-white/10 text-white rounded-xl hover:bg-white/20 transition-colors"
                    >
                      Watch in PostHog
                      <ExternalLink className="h-4 w-4" />
                    </a>
                  </div>
                ) : (
                  <div className="m-auto text-center flex flex-col items-center">
                    <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
                    <p className="text-sm font-medium text-dark-600/30">No replay available</p>
                  </div>
                )}
              </div>

              {/* Metadata bar */}
              <div className="flex items-center justify-between px-5 py-3 border-t border-dark-900/10 bg-white">
                <div className="flex items-center gap-4">
                  {replayTimestampMs != null ? (
                    <div className="flex items-center gap-3">
                      <button
                        onClick={jumpToMoment}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 transition-colors"
                      >
                        <Play className="h-3 w-3 fill-current" />
                        Jump to bug
                      </button>
                      <div className="flex items-center gap-1.5 text-xs font-medium text-dark-600/70">
                        <div className="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse" />
                        {formatReplayTimestamp(replayTimestampMs)}
                      </div>
                    </div>
                  ) : (
                    <div />
                  )}
                </div>
                <div className="flex items-center gap-3 shrink-0 ml-auto">
                  {posthogExternalUrl && (
                    <a
                      href={posthogExternalUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
                      title="Open in PostHog (full replay)"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      <span className="hidden sm:inline">Watch in PostHog</span>
                    </a>
                  )}
                </div>
              </div>

              {/* Context tabs: Session / Console / Network */}
              <div className="border-t border-dark-900/10">
                <div className="flex items-center border-b border-dark-900/10 bg-[#FAFAFA]">
                  {([
                    { id: "session" as const, label: "Session", icon: Globe, count: 0 },
                    { id: "console" as const, label: "Console", icon: Terminal, count: consoleLogs.length },
                    { id: "network" as const, label: "Network", icon: Wifi, count: networkRequests.length },
                  ] as const).map((tab) => {
                    const active = contextTab === tab.id;
                    return (
                      <button
                        key={tab.id}
                        onClick={() => setContextTab(tab.id)}
                        className={`flex items-center justify-center gap-1.5 px-4 py-2.5 text-xs font-mono font-medium uppercase tracking-wider transition-colors border-b-2 ${
                          active
                            ? "border-dark-900 text-dark-900 bg-white"
                            : "border-transparent text-dark-600/60 hover:text-dark-900 hover:bg-white/50"
                        }`}
                      >
                        <tab.icon className="w-3.5 h-3.5" />
                        {tab.label}
                        {tab.count > 0 && (
                          <span className="text-[10px] font-mono text-dark-600/40">{tab.count}</span>
                        )}
                      </button>
                    );
                  })}
                </div>

                <div className="bg-[#FAFAFA] p-5">
                  {contextTab === "session" && (
                    <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 text-sm">
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          Time
                        </span>
                        <span className="font-medium text-dark-900">
                          {summary.created_at
                            ? new Date(summary.created_at).toLocaleString()
                            : "-"}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          Duration
                        </span>
                        <span className="font-medium text-dark-900 font-mono">
                          {formatDuration(meta.duration)}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          User
                        </span>
                        <span className="font-medium text-dark-900 truncate block" title={meta.distinct_id}>
                          {meta.person_display || meta.distinct_id || "Anonymous"}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          Start URL
                        </span>
                        <span className="font-medium text-dark-900 truncate block text-xs" title={meta.start_url}>
                          {meta.start_url || "-"}
                        </span>
                      </div>
                    </div>
                  )}

                  {contextTab === "console" && (
                    <ConsoleLogsList entries={consoleLogs} />
                  )}

                  {contextTab === "network" && (
                    <NetworkRequestsList requests={networkRequests} />
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* =============================================================== */}
        {/* RIGHT: Tabbed detail panel                                      */}
        {/* =============================================================== */}
        <div className="flex-[4] border-l border-dark-900/10 bg-white flex flex-col overflow-hidden">
          {/* Tab bar */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0">
            {([
              { id: "detail" as const, label: "Issue Detail", icon: FileText },
              { id: "timeline" as const, label: "Timeline", icon: Activity },
              { id: "context" as const, label: "Technical", icon: Terminal },
            ] as const).map((tab) => {
              const active = rightTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setRightTab(tab.id)}
                  className={`flex items-center justify-center gap-1.5 px-4 py-3 text-xs font-mono font-medium uppercase tracking-wider transition-colors border-b-2 ${
                    active
                      ? "border-dark-900 text-dark-900"
                      : "border-transparent text-dark-600/60 hover:text-dark-900"
                  }`}
                >
                  <tab.icon className="w-3.5 h-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          {/* Tab content */}
          <div className="flex-1 overflow-y-auto p-6 lg:p-10 space-y-10">
            {/* ---- Tab: Issue Detail ---- */}
            {rightTab === "detail" && (
              <>
                {/* Issue description */}
                <section>
                  <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
                    Issue Details
                  </h2>
                  <p className="text-sm text-dark-600 leading-relaxed">
                    {matchingPattern?.description || matchingPattern?.name || "No detailed description provided."}
                  </p>
                </section>

                {/* Session outcome */}
                {sessionOutcome.description && (
                  <section>
                    <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
                      Session Outcome
                    </h2>
                    <div
                      className={cn(
                        "px-4 py-3 rounded-lg text-sm",
                        sessionOutcome.success
                          ? "bg-green-50 text-green-800 border border-green-200"
                          : "bg-red-50 text-red-800 border border-red-200",
                      )}
                    >
                      {sessionOutcome.description}
                    </div>
                  </section>
                )}

                {/* Affected users */}
                {affectedUsersList.length > 0 && (
                  <AffectedUsersSection users={affectedUsersList} />
                )}

                {/* Steps to Reproduce */}
                {selectedOcc?.user_journey?.length > 0 && (
                  <section>
                    <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3 flex items-center gap-2">
                      <Laptop className="h-4 w-4 text-dark-600/50" />
                      Steps to Reproduce
                      <button
                        onClick={copyStepsToClipboard}
                        className="ml-auto text-xs font-medium text-dark-600/50 hover:text-dark-900 transition-colors flex items-center gap-1"
                      >
                        {stepsCopied ? (
                          <><Check className="h-3 w-3 text-green-600" /> Copied</>
                        ) : (
                          <><Copy className="h-3 w-3" /> Copy</>
                        )}
                      </button>
                    </h2>
                    <div className="bg-vanilla-100 rounded-xl border border-dark-900/5 p-4">
                      <UserJourney steps={selectedOcc.user_journey} />
                    </div>
                  </section>
                )}
              </>
            )}

            {/* ---- Tab: Session Timeline ---- */}
            {rightTab === "timeline" && (
              <>
                {segments.length > 0 ? (
                  <div>
                    <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-5">
                      Session Timeline
                    </h2>

                    <div className="relative pl-6">
                      <div className="absolute left-[5px] top-1 bottom-1 border-l-2 border-dark-900/10" />
                      <div className="space-y-6">
                        {segments.map((seg: any, idx: number) => {
                          const outcome = segmentOutcomes.find(
                            (o: any) => o.segment_index === seg.index,
                          );
                          const isExpanded = expandedSegment === idx;
                          const actions = seg.key_actions || [];

                          // Validate seg.start_event_id against first action to detect hash collisions
                          const rawSegOffset = getReplayOffsetMs(seg.start_event_id);
                          const firstActionOffset = actions.length > 0 ? getReplayOffsetMs(actions[0].event_id) : null;
                          const segOffsetMs = (rawSegOffset != null && firstActionOffset != null && firstActionOffset - rawSegOffset > 60_000)
                            ? firstActionOffset
                            : rawSegOffset ?? firstActionOffset;

                          return (
                            <div key={idx} className="relative">
                              <div
                                className={cn(
                                  "absolute -left-6 top-1 w-3 h-3 rounded-full border-2 bg-white",
                                  outcome?.success === false
                                    ? "border-red-500"
                                    : "border-green-500",
                                )}
                              />
                              <div>
                                <button
                                  onClick={() =>
                                    setExpandedSegment(isExpanded ? null : idx)
                                  }
                                  className="w-full text-left group"
                                >
                                  <div className="flex items-center gap-2">
                                    <span className="text-sm font-semibold text-dark-900">
                                      {seg.name}
                                    </span>
                                    {outcome && (
                                      <span
                                        className={cn(
                                          "text-[10px] font-mono font-bold px-2 py-0.5 rounded-lg border uppercase tracking-wider",
                                          outcome.success
                                            ? "bg-green-50 text-green-600 border-green-200"
                                            : "bg-red-50 text-red-600 border-red-200",
                                        )}
                                      >
                                        {outcome.success ? "Success" : "Issue detected"}
                                      </span>
                                    )}
                                    {segOffsetMs != null && (
                                      <span
                                        role="button"
                                        tabIndex={0}
                                        onClick={(e) => { e.stopPropagation(); seekToTimestamp(segOffsetMs); }}
                                        onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); seekToTimestamp(segOffsetMs); } }}
                                        className="text-[10px] font-mono text-dark-600/50 hover:text-sky-600 cursor-pointer transition-colors ml-auto shrink-0"
                                      >
                                        {formatReplayTimestamp(segOffsetMs)}
                                      </span>
                                    )}
                                    {isExpanded ? (
                                      <ChevronDown className={cn("h-3.5 w-3.5 text-dark-600/40", segOffsetMs == null && "ml-auto")} />
                                    ) : (
                                      <ChevronRight className={cn("h-3.5 w-3.5 text-dark-600/40", segOffsetMs == null && "ml-auto")} />
                                    )}
                                  </div>
                                  {outcome && (
                                    <p className="text-xs text-dark-600/60 mt-0.5 line-clamp-1">
                                      {outcome.summary}
                                    </p>
                                  )}
                                </button>

                                {isExpanded && actions.length > 0 && (
                                  <div className="mt-2 ml-2 border-l border-dark-900/5 pl-3 space-y-1.5">
                                    {actions.map((action: any, ai: number) => {
                                      // Validate action timestamp against corrected segment bounds
                                      const rawActionOffset = getReplayOffsetMs(action.event_id);
                                      const nextSeg = idx < segments.length - 1 ? segments[idx + 1] : null;
                                      const nextSegRaw = nextSeg ? getReplayOffsetMs(nextSeg.start_event_id) : null;
                                      const nextSegFirstAction = nextSeg?.key_actions?.[0] ? getReplayOffsetMs(nextSeg.key_actions[0].event_id) : null;
                                      const nextSegOffset = (nextSegRaw != null && nextSegFirstAction != null && nextSegFirstAction - nextSegRaw > 60_000)
                                        ? nextSegFirstAction
                                        : nextSegRaw ?? nextSegFirstAction;
                                      const actionInRange = rawActionOffset != null
                                        && (segOffsetMs == null || rawActionOffset >= segOffsetMs)
                                        && (nextSegOffset == null || rawActionOffset <= nextSegOffset);
                                      const actionOffsetMs = actionInRange ? rawActionOffset : segOffsetMs;
                                      return (
                                      <div
                                        key={ai}
                                        className="flex items-start gap-2 text-xs"
                                      >
                                        <div
                                          className={cn(
                                            "w-1.5 h-1.5 rounded-full shrink-0 mt-1.5",
                                            action.exception === "blocking"
                                              ? "bg-red-500"
                                              : action.exception === "non-blocking"
                                                ? "bg-amber-400"
                                                : action.confusion
                                                  ? "bg-purple-400"
                                                  : action.abandonment
                                                    ? "bg-orange-400"
                                                    : "bg-dark-600/20",
                                          )}
                                        />
                                        <div className="min-w-0 flex-1">
                                          <span className="text-dark-900">
                                            {action.description}
                                          </span>
                                          <div className="flex items-center gap-1.5 mt-0.5">
                                            {action.exception && (
                                              <span
                                                className={cn(
                                                  "inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider",
                                                  action.exception === "blocking"
                                                    ? "bg-red-50 text-red-600 border-red-200"
                                                    : "bg-orange-50 text-orange-500 border-orange-200",
                                                )}
                                              >
                                                {action.exception}
                                              </span>
                                            )}
                                            {action.confusion && (
                                              <span className="inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider bg-orange-50 text-orange-500 border-orange-200">
                                                confusion
                                              </span>
                                            )}
                                            {action.abandonment && (
                                              <span className="inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider bg-red-50 text-red-500 border-red-200">
                                                abandoned
                                              </span>
                                            )}
                                          </div>
                                        </div>
                                        {actionOffsetMs != null ? (
                                          <button
                                            type="button"
                                            onClick={() => seekToTimestamp(actionOffsetMs)}
                                            className="text-[10px] font-mono text-dark-600/40 hover:text-sky-600 cursor-pointer transition-colors shrink-0"
                                          >
                                            {formatReplayTimestamp(actionOffsetMs)}
                                          </button>
                                        ) : (
                                          <span className="text-[10px] font-mono text-dark-600/40 shrink-0">
                                            {action.event_id?.slice(0, 8)}
                                          </span>
                                        )}
                                      </div>
                                      );
                                    })}
                                  </div>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col items-center justify-center py-16 text-dark-600/40">
                    <Activity className="h-8 w-8 mb-3" />
                    <p className="text-sm font-medium">No timeline data</p>
                    <p className="text-xs mt-1.5 text-dark-600/30">
                      This session has no segment data available.
                    </p>
                  </div>
                )}
              </>
            )}

            {/* ---- Tab: Technical Context ---- */}
            {rightTab === "context" && (
              <div className="flex flex-col items-center justify-center py-16 text-dark-600/40">
                <Terminal className="h-8 w-8 mb-3" />
                <p className="text-sm font-medium">Technical Context</p>
                <p className="text-xs mt-1.5 text-dark-600/30 text-center max-w-xs">
                  Console logs and network requests for the issue moment will appear here soon.
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
