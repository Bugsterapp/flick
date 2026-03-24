"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis } from "@/lib/api";
import { cn, resolvePosthogOpenReplayUrl } from "@/lib/utils";
import { useState, useEffect, useRef } from "react";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clipboard,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  Globe,
  Loader2,
  Monitor,
  MousePointerClick,
  ShieldAlert,
  User,
  XCircle,
} from "lucide-react";

function severityColor(severity: string) {
  switch (severity) {
    case "critical":
      return "bg-red-50 text-red-700 border-red-200";
    case "warning":
      return "bg-amber-50 text-amber-700 border-amber-200";
    default:
      return "bg-blue-50 text-blue-700 border-blue-200";
  }
}

function severityIcon(severity: string) {
  switch (severity) {
    case "critical":
      return <ShieldAlert className="h-3.5 w-3.5" />;
    case "warning":
      return <AlertTriangle className="h-3.5 w-3.5" />;
    default:
      return <FileText className="h-3.5 w-3.5" />;
  }
}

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

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function PatternSessionDetailPage() {
  const { reportId, sessionId } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();
  const { isAuthenticated } = useDashboardAuth();
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [expandedSegment, setExpandedSegment] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const embedFixAttempted = useRef(false);

  const { data: summary, isLoading: summaryLoading } = useQuery({
    queryKey: ["session-summary", project?.id, sessionId],
    queryFn: () => eventAnalysis.getSummary(project.id, sessionId as string),
    enabled: !!project?.id && !!sessionId && isAuthenticated,
  });

  const { data: report } = useQuery({
    queryKey: ["pattern-report", project?.id, reportId],
    queryFn: () => eventAnalysis.getPattern(project.id, reportId as string),
    enabled: !!project?.id && !!reportId && isAuthenticated,
  });

  const enableEmbed = useMutation({
    mutationFn: () =>
      eventAnalysis.enableReplayEmbed(project.id, sessionId as string),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["session-summary", project?.id, sessionId],
      });
    },
  });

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

  const summaryData = summary.summary || {};
  const segments: any[] = summaryData.segments || [];
  const segmentOutcomes: any[] = summaryData.segment_outcomes || [];
  const sessionOutcome = summaryData.session_outcome || {};
  const meta = summary.session_metadata || {};
  const replayUrl = summary.replay_url;
  const replayEmbedToken = summary.replay_embed_token;
  const totalEvents = segments.reduce(
    (sum: number, seg: any) => sum + (seg.key_actions?.length || 0),
    0,
  );

  // Find the matching pattern and example for this session
  const allPatterns = report?.patterns?.patterns || [];
  const matchingPattern = allPatterns.find((p: any) =>
    (p.examples || []).some((ex: any) => ex.session_id === sessionId),
  );
  const matchingExample = matchingPattern
    ? (matchingPattern.examples || []).find(
        (ex: any) => ex.session_id === sessionId,
      )
    : undefined;

  const posthogUrl = resolvePosthogOpenReplayUrl({
    replayUrl: replayEmbedToken ? undefined : replayUrl,
    posthogHost: project?.posthog_host,
    posthogProjectId: project?.posthog_project_id,
    sessionId: sessionId as string,
  });

  // Compute technical signals across all segments
  const allActions = segments.flatMap((seg: any) => seg.key_actions || []);
  const confusionCount = allActions.filter((a: any) => a.confusion).length;
  const abandonmentCount = allActions.filter((a: any) => a.abandonment).length;
  const exceptionCount = allActions.filter((a: any) => a.exception).length;
  const hasSignals = confusionCount > 0 || abandonmentCount > 0 || exceptionCount > 0;

  // Determine if session had friction (issues but still succeeded)
  const hasFriction = hasSignals && sessionOutcome.success;

  // Sessions analyzed from report metadata
  const sessionsAnalyzed = report?.sessions_analyzed ?? report?.session_count;
  const affectedSessionCount = matchingPattern?.affected_session_count;

  // Build context for engineering block
  const signalsList: string[] = [];
  allActions.forEach((a: any) => {
    if (a.confusion) signalsList.push("confusion");
    if (a.abandonment) signalsList.push("abandonment");
    if (a.exception) signalsList.push(`exception:${a.exception}`);
  });
  const uniqueSignals = [...new Set(signalsList)];

  const engineeringContext = [
    `Pattern: ${matchingPattern?.name || "Unknown"}`,
    `URL: ${matchingExample?.current_url || meta.start_url || "-"}`,
    matchingExample
      ? `Element: ${matchingExample.element_tag || "-"} "${matchingExample.element_text || ""}" ${matchingExample.element_ids ? `#${matchingExample.element_ids}` : ""}`
      : null,
    `Signals: ${uniqueSignals.length > 0 ? uniqueSignals.join(", ") : "none"}`,
    `Session: ${sessionId}`,
    `Replay: ${posthogUrl || replayUrl || "-"}`,
  ]
    .filter(Boolean)
    .join("\n");

  function handleCopy() {
    navigator.clipboard.writeText(engineeringContext).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <div className="h-screen flex flex-col bg-vanilla-100 overflow-hidden">
      {/* Breadcrumb top bar */}
      <div className="flex items-center justify-between h-14 px-6 border-b border-dark-900/10 bg-white shrink-0 z-10">
        <div className="flex items-center gap-2 min-w-0 text-sm">
          <button
            onClick={() => router.push("/dashboard/patterns")}
            className="text-dark-600/60 hover:text-dark-900 transition-colors"
          >
            Patterns
          </button>
          <ChevronRight className="h-3.5 w-3.5 text-dark-600/30 shrink-0" />
          {matchingPattern ? (
            <span className="text-dark-600/60 truncate max-w-[200px]">
              {matchingPattern.name}
            </span>
          ) : (
            <span className="text-dark-600/40">...</span>
          )}
          <ChevronRight className="h-3.5 w-3.5 text-dark-600/30 shrink-0" />
          <span className="text-dark-900 font-medium">Session detail</span>
        </div>
        <div className="flex items-center gap-3 shrink-0 text-xs text-dark-600/60 font-mono">
          <span>{(sessionId as string)?.slice(0, 16)}</span>
          {meta.distinct_id && (
            <>
              <span>&middot;</span>
              <User className="h-3 w-3 inline" />
              <span>{meta.distinct_id}</span>
            </>
          )}
          {summary.video_validated && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-medium bg-green-50 text-green-700 border border-green-200">
              <CheckCircle2 className="h-3 w-3" />
              Video validated
            </span>
          )}
        </div>
      </div>

      {/* Outcome banner */}
      {sessionOutcome.description && (
        <div
          className={cn(
            "flex items-center gap-3 px-6 py-3 border-b text-sm",
            !sessionOutcome.success
              ? "bg-red-50 border-red-200 text-red-800"
              : hasFriction
                ? "bg-amber-50 border-amber-200 text-amber-800"
                : "bg-green-50 border-green-200 text-green-800",
          )}
        >
          {sessionOutcome.success ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          ) : (
            <XCircle className="h-4 w-4 shrink-0" />
          )}
          <span>{sessionOutcome.description}</span>
        </div>
      )}

      {/* Two-column layout */}
      <div className="flex-1 flex overflow-hidden">
        {/* Main column */}
        <div className="flex-[7] overflow-y-auto">
          <div className="p-6 lg:p-8 space-y-6">
            {/* 1. Replay section */}
            <div className="bg-white border border-dark-900/10 rounded-lg overflow-hidden">
              <div className="w-full bg-[#1A1A1A] aspect-video relative flex flex-col">
                {replayEmbedToken && replayUrl && !iframeError ? (
                  <>
                    {iframeLoading && (
                      <div className="absolute inset-0 flex items-center justify-center z-10">
                        <Loader2 className="h-8 w-8 animate-spin text-dark-600/50" />
                      </div>
                    )}
                    <iframe
                      src={replayUrl}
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
                      href={posthogUrl ?? replayUrl}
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
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 text-sm flex-1">
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-0.5">Duration</span>
                    <span className="font-medium text-dark-900 font-mono text-xs">
                      {formatDuration(meta.duration)}
                    </span>
                  </div>
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-0.5">User</span>
                    <span className="font-medium text-dark-900 text-xs truncate block">
                      {meta.distinct_id || "Anonymous"}
                    </span>
                  </div>
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-0.5">Start URL</span>
                    <span className="font-medium text-dark-900 text-xs truncate block" title={meta.start_url}>
                      {meta.start_url || "-"}
                    </span>
                  </div>
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-0.5">Analyzed</span>
                    <span className="font-medium text-dark-900 text-xs">
                      {summary.created_at ? timeAgo(summary.created_at) : "-"}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0 ml-4">
                  {posthogUrl && (
                    <a
                      href={posthogUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      PostHog
                    </a>
                  )}
                </div>
              </div>
            </div>

            {/* 2. Impact metrics */}
            <div className="grid grid-cols-3 gap-4">
              <div className="bg-white border border-dark-900/10 rounded-lg p-4">
                <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                  Pattern frequency
                </span>
                {affectedSessionCount != null ? (
                  <>
                    <span className="text-lg font-semibold text-dark-900">
                      {affectedSessionCount}
                      {sessionsAnalyzed != null && (
                        <span className="text-sm font-normal text-dark-600/60">
                          {" "}/ {sessionsAnalyzed}
                        </span>
                      )}
                    </span>
                    {sessionsAnalyzed != null && sessionsAnalyzed > 0 && (
                      <span className="block text-xs text-dark-600/50 mt-0.5">
                        {Math.round((affectedSessionCount / sessionsAnalyzed) * 100)}% of sessions
                      </span>
                    )}
                  </>
                ) : (
                  <span className="text-sm text-dark-600/40">--</span>
                )}
              </div>

              <div className="bg-white border border-dark-900/10 rounded-lg p-4">
                <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                  Session outcome
                </span>
                <span
                  className={cn(
                    "text-lg font-semibold",
                    sessionOutcome.success ? "text-green-700" : "text-red-700",
                  )}
                >
                  {sessionOutcome.success ? "Completed" : "Abandoned"}
                </span>
              </div>

              <div className="bg-white border border-dark-900/10 rounded-lg p-4">
                <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                  User
                </span>
                <span className="text-sm font-medium text-dark-900 truncate block">
                  {meta.distinct_id || "Anonymous"}
                </span>
              </div>
            </div>

            {/* 3. Session Timeline */}
            {segments.length > 0 && (
              <div className="bg-white border border-dark-900/10 rounded-lg p-6">
                <div className="flex items-center justify-between mb-5">
                  <h2 className="text-sm font-semibold text-dark-900">
                    Session Timeline
                  </h2>
                  {posthogUrl && (
                    <a
                      href={posthogUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-sky-600 hover:text-sky-700 bg-sky-50 rounded-md hover:bg-sky-100 transition-colors"
                    >
                      <ExternalLink className="h-3 w-3" />
                      Open replay
                    </a>
                  )}
                </div>

                <div className="relative pl-6">
                  {/* Vertical timeline line */}
                  <div className="absolute left-[5px] top-1 bottom-1 border-l-2 border-dark-900/10" />

                  <div className="space-y-4">
                    {segments.map((seg: any, idx: number) => {
                      const outcome = segmentOutcomes.find(
                        (o: any) => o.segment_index === seg.index,
                      );
                      const isExpanded = expandedSegment === idx;
                      const actions = seg.key_actions || [];
                      const issueCount = actions.filter(
                        (a: any) => a.exception || a.confusion || a.abandonment,
                      ).length;

                      return (
                        <div key={idx} className="relative">
                          {/* Timeline dot */}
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
                                      "text-[10px] font-medium px-1.5 py-0.5 rounded-full",
                                      outcome.success
                                        ? "bg-green-100 text-green-700"
                                        : "bg-red-100 text-red-700",
                                    )}
                                  >
                                    {outcome.success
                                      ? "Success"
                                      : "Issue detected"}
                                  </span>
                                )}
                                {isExpanded ? (
                                  <ChevronDown className="h-3.5 w-3.5 text-dark-600/40 ml-auto" />
                                ) : (
                                  <ChevronRight className="h-3.5 w-3.5 text-dark-600/40 ml-auto" />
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
                                {actions.map((action: any, ai: number) => (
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
                                              "inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-mono font-bold uppercase",
                                              action.exception === "blocking"
                                                ? "bg-red-100 text-red-700"
                                                : "bg-amber-100 text-amber-700",
                                            )}
                                          >
                                            {action.exception}
                                          </span>
                                        )}
                                        {action.confusion && (
                                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-mono font-bold uppercase bg-purple-100 text-purple-700">
                                            confusion
                                          </span>
                                        )}
                                        {action.abandonment && (
                                          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-mono font-bold uppercase bg-orange-100 text-orange-700">
                                            abandoned
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                    <span className="text-[10px] font-mono text-dark-600/40 shrink-0">
                                      {action.event_id?.slice(0, 8)}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {/* 4. Context for Engineering */}
            <div className="bg-white border border-dark-900/10 rounded-lg p-6">
              <div className="flex items-center justify-between mb-3">
                <h2 className="text-sm font-semibold text-dark-900">
                  Context for engineering
                </h2>
                <button
                  onClick={handleCopy}
                  className={cn(
                    "inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition-colors",
                    copied
                      ? "bg-green-50 text-green-700"
                      : "bg-vanilla-100 text-dark-600/60 hover:text-dark-900 hover:bg-vanilla-50",
                  )}
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      Copy
                    </>
                  )}
                </button>
              </div>
              <pre className="bg-vanilla-100 rounded-lg p-4 font-mono text-xs text-dark-900 whitespace-pre-wrap leading-relaxed">
                {engineeringContext}
              </pre>
            </div>
          </div>
        </div>

        {/* Sidebar */}
        <div className="w-[300px] shrink-0 border-l border-dark-900/10 bg-vanilla-50 overflow-y-auto">
          <div className="p-5 space-y-5">
            {/* Session Info Card */}
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 space-y-3">
              <h3 className="text-xs font-semibold text-dark-900 uppercase tracking-wider">
                Session Info
              </h3>
              <div className="space-y-3">
                <div>
                  <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                    User
                  </span>
                  <span className="text-sm text-dark-900 truncate block">
                    {meta.distinct_id || "Anonymous"}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                    Duration
                  </span>
                  <span className="text-sm text-dark-900 font-mono">
                    {formatDuration(meta.duration)}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                    Date
                  </span>
                  <span className="text-sm text-dark-900">
                    {summary.created_at ? formatDate(summary.created_at) : "-"}
                  </span>
                </div>
                <div>
                  <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                    Start URL
                  </span>
                  <span
                    className="text-sm text-dark-900 truncate block"
                    title={meta.start_url}
                  >
                    {meta.start_url || "-"}
                  </span>
                </div>
              </div>
            </div>

            {/* Technical Signals Card */}
            <div className="bg-white border border-dark-900/10 rounded-lg p-4 space-y-3">
              <h3 className="text-xs font-semibold text-dark-900 uppercase tracking-wider">
                Technical Signals
              </h3>
              {hasSignals ? (
                <div className="space-y-2">
                  {confusionCount > 0 && (
                    <div className="flex items-center gap-2 text-sm">
                      <MousePointerClick className="h-4 w-4 text-purple-500 shrink-0" />
                      <span className="text-dark-900">Confusion</span>
                      <span className="ml-auto font-mono text-xs text-dark-600/60">
                        {confusionCount}
                      </span>
                    </div>
                  )}
                  {abandonmentCount > 0 && (
                    <div className="flex items-center gap-2 text-sm">
                      <AlertTriangle className="h-4 w-4 text-orange-500 shrink-0" />
                      <span className="text-dark-900">Abandonment</span>
                      <span className="ml-auto font-mono text-xs text-dark-600/60">
                        {abandonmentCount}
                      </span>
                    </div>
                  )}
                  {exceptionCount > 0 && (
                    <div className="flex items-center gap-2 text-sm">
                      <AlertOctagon className="h-4 w-4 text-red-500 shrink-0" />
                      <span className="text-dark-900">Exceptions</span>
                      <span className="ml-auto font-mono text-xs text-dark-600/60">
                        {exceptionCount}
                      </span>
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-dark-600/50">No signals detected</p>
              )}
            </div>

            {/* Pattern Context Card */}
            {matchingPattern && (
              <div className="bg-white border border-dark-900/10 rounded-lg p-4 space-y-3">
                <h3 className="text-xs font-semibold text-dark-900 uppercase tracking-wider">
                  Pattern Context
                </h3>
                <div className="space-y-3">
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                      Pattern
                    </span>
                    <button
                      onClick={() => router.push("/dashboard/patterns")}
                      className="text-sm text-sky-600 hover:text-sky-700 transition-colors text-left"
                    >
                      {matchingPattern.name}
                    </button>
                  </div>
                  <div>
                    <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                      Severity
                    </span>
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium border mt-0.5",
                        severityColor(matchingPattern.severity),
                      )}
                    >
                      {severityIcon(matchingPattern.severity)}
                      {matchingPattern.severity}
                    </span>
                  </div>
                  {matchingPattern.affected_session_count != null && (
                    <div>
                      <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                        Sessions affected
                      </span>
                      <span className="text-sm text-dark-900">
                        {matchingPattern.affected_session_count}
                      </span>
                    </div>
                  )}
                  {matchingPattern.pattern_type && (
                    <div>
                      <span className="block text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                        Type
                      </span>
                      <span className="text-sm text-dark-900 capitalize">
                        {matchingPattern.pattern_type}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
