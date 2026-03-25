"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { eventAnalysis, integrations as intApi } from "@/lib/api";
import { resolvePosthogOpenReplayUrl } from "@/lib/utils";
import { useState, useEffect, useRef, useMemo, useCallback, lazy, Suspense } from "react";
import { Check, Loader2, Terminal } from "lucide-react";

import { SessionHeader } from "./_components/SessionHeader";
import { ReplayPlayer } from "./_components/ReplayPlayer";
import { ContextTabs } from "./_components/ContextTabs";
import { IssueDetailTab } from "./_components/IssueDetailTab";

const TimelineTab = lazy(() => import("./_components/TimelineTab"));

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
  const [reportCopied, setReportCopied] = useState(false);
  const embedFixAttempted = useRef(false);
  const [stepsCopied, setStepsCopied] = useState(false);
  const [rightTab, setRightTab] = useState<"detail" | "timeline" | "context">("detail");
  const [iframeKey, setIframeKey] = useState(0);
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);

  // Queries
  const { data: report, isFetched: reportFetched } = useQuery({
    queryKey: ["pattern-report", project?.id, reportId],
    queryFn: () => eventAnalysis.getPattern(project.id, reportId as string),
    enabled: !!project?.id && !!reportId && isAuthenticated,
    staleTime: 300_000,
    retry: (failureCount, error: any) => error?.status !== 404 && failureCount < 1,
  });

  const isResearchAgent = report?.execution_mode === "research_agent";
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
    retry: (failureCount, error: any) => error?.status !== 404 && failureCount < 1,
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


  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
    staleTime: 300_000,
  });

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
  }, [summary, enableEmbed]);

  useEffect(() => {
    embedFixAttempted.current = false;
  }, [sessionId]);

  useEffect(() => {
    if (isResearchAgent && rightTab === "timeline") {
      setRightTab("detail");
    }
  }, [isResearchAgent, rightTab]);

  const patternNotFound = reportFetched && report && !matchingPattern;

  // Callbacks (must be before early returns to maintain hooks order)
  const handleCopyBugReport = useCallback(() => {
    if (!summary) return;
    const summaryData = summary.summary || {};
    const segs: any[] = summaryData.segments || [];
    const segOuts: any[] = summaryData.segment_outcomes || [];
    const m = summary.session_metadata || {};
    const rUrl = summary.replay_url;
    const rEmbedToken = summary.replay_embed_token;

    const mExample = matchingPattern
      ? (matchingPattern.examples || []).find((ex: any) => ex.session_id === sessionId)
      : undefined;

    const phUrl = resolvePosthogOpenReplayUrl({
      replayUrl: rEmbedToken ? undefined : rUrl,
      posthogHost: project?.posthog_host,
      posthogProjectId: project?.posthog_project_id,
      sessionId: sessionId as string,
      seekToSeconds: selectedOcc?.replay_offset_ms != null ? selectedOcc.replay_offset_ms / 1000 : undefined,
    });

    const parts: string[] = [];
    parts.push("Fix the following bug:");

    const identity = [
      `**Bug:** ${matchingPattern?.name || "Unknown"}`,
      matchingPattern?.severity && `**Severity:** ${matchingPattern.severity}`,
      matchingPattern?.pattern_type && `**Type:** ${matchingPattern.pattern_type}`,
      (mExample?.current_url || m.start_url) && `**Page URL:** ${mExample?.current_url || m.start_url}`,
      mExample?.element_tag && `**Affected element:** ${mExample.element_tag}${mExample.element_text ? ` "${mExample.element_text}"` : ""}`,
    ].filter(Boolean);
    parts.push(identity.join("\n"));

    if (matchingPattern?.description) {
      parts.push(`## What is broken\n${matchingPattern.description}`);
    }

    if (segs.length > 0) {
      const steps = segs
        .map((seg: any, i: number) => {
          const outcome = segOuts.find((o: any) => o.segment_index === seg.index);
          return `${i + 1}. ${seg.name}${outcome ? ` — ${outcome.summary}` : ""}`;
        })
        .join("\n");
      parts.push(`## Session timeline\n${steps}`);
    }

    const envItems = [
      m.$browser && `- Browser: ${m.$browser}`,
      m.$os && `- OS: ${m.$os}`,
      summary.created_at && `- Time: ${new Date(summary.created_at).toISOString()}`,
    ].filter(Boolean);
    if (envItems.length) {
      parts.push(`## Environment\n${envItems.join("\n")}`);
    }

    const replayLink = phUrl || rUrl;
    if (replayLink) {
      parts.push(`## Session replay\n${replayLink}`);
    }

    parts.push("---\nTo verify: reproduce the steps above and confirm the bug no longer occurs.");

    navigator.clipboard.writeText(parts.join("\n\n")).then(() => {
      setReportCopied(true);
      setTimeout(() => setReportCopied(false), 2000);
    }).catch(() => {});
  }, [summary, matchingPattern, selectedOcc, sessionId, project]);

  const handleResolve = useCallback(() => {}, []);

  const handleDismiss = useCallback(() => {}, []);

  const deleteExample = useMutation({
    mutationFn: () =>
      eventAnalysis.deleteExample(
        project.id,
        reportId as string,
        matchingPattern?.pattern_id,
        sessionId as string,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pattern-report"] });
      queryClient.invalidateQueries({ queryKey: ["pattern-reports"] });
      router.push("/dashboard");
    },
  });

  const handleDelete = useCallback(() => {
    deleteExample.mutate();
  }, [deleteExample]);

  const jumpToMoment = useCallback(() => {
    if (selectedOcc?.replay_offset_ms != null) {
      setIframeKey((k: number) => k + 1);
    }
  }, [selectedOcc]);

  const copyStepsToClipboard = useCallback(() => {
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
  }, [selectedOcc]);

  // Early returns
  if (summaryLoading) {
    return (
      <div className="h-screen flex items-center justify-center bg-vanilla-100">
        <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
      </div>
    );
  }

  if (!summary || patternNotFound) {
    return (
      <div className="h-screen flex flex-col items-center justify-center bg-vanilla-100">
        <p className="text-sm text-dark-600/60">
          {patternNotFound ? "Pattern not found in this report" : "Session summary not found"}
        </p>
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
  const replayUrl = summary.replay_url;
  const replayEmbedToken = summary.replay_embed_token;

  const matchingExample = matchingPattern
    ? (matchingPattern.examples || []).find(
        (ex: any) => ex.session_id === sessionId,
      )
    : undefined;

  const replayTimestampMs = selectedOcc?.replay_offset_ms;

  const replaySeekUrl =
    replayUrl && replayTimestampMs != null
      ? (() => {
          try {
            const u = new URL(replayUrl);
            u.searchParams.set("t", String(Math.floor(replayTimestampMs / 1000)));
            return u.toString();
          } catch {
            return `${replayUrl}&t=${Math.floor(replayTimestampMs / 1000)}`;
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

      <SessionHeader
        matchingPattern={matchingPattern}
        isResolved={isResolved}
        reportCopied={reportCopied}
        onCopyBugReport={handleCopyBugReport}
        onResolve={handleResolve}
        onDismiss={handleDismiss}
        onDelete={handleDelete}
        isDeleting={deleteExample.isPending}
      />

      {/* Two-column layout */}
      <div className="flex-1 flex overflow-hidden">
        {/* LEFT: Video + Context Tabs */}
        <div className="flex-[6] overflow-y-auto bg-vanilla-100 flex flex-col">
          <div className="p-6 lg:p-10 flex-1">
            <ReplayPlayer
              replayUrl={replayUrl}
              replayEmbedToken={replayEmbedToken}
              replaySeekUrl={replaySeekUrl}
              replayTimestampMs={replayTimestampMs}
              posthogExternalUrl={posthogExternalUrl}
              embedPending={enableEmbed.isPending}
              iframeKey={iframeKey}
              onJumpToMoment={jumpToMoment}
            />
            <div className="w-full bg-white border border-dark-900/10 border-t-0 rounded-b-2xl shadow-sm overflow-hidden">
              <ContextTabs summary={summary} meta={meta} />
            </div>
          </div>
        </div>

        {/* RIGHT: Tabbed detail panel */}
        <div className="flex-[4] border-l border-dark-900/10 bg-white flex flex-col overflow-hidden">
          {/* Tab bar */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0">
            {([
              { id: "detail" as const, label: "Issue Detail" },
              ...(!isResearchAgent ? [{ id: "timeline" as const, label: "Timeline" }] : []),
              { id: "context" as const, label: "Technical" },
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
                  {tab.label}
                </button>
              );
            })}
          </div>

          {/* Tab content */}
          <div className="flex-1 overflow-y-auto p-6 lg:p-10 space-y-10">
            {rightTab === "detail" && (
              <IssueDetailTab
                matchingPattern={matchingPattern}
                sessionOutcome={sessionOutcome}
                affectedUsersList={affectedUsersList}
                selectedOcc={selectedOcc}
                stepsCopied={stepsCopied}
                onCopySteps={copyStepsToClipboard}
              />
            )}

            {rightTab === "timeline" && (
              <Suspense
                fallback={
                  <div className="flex items-center justify-center py-16">
                    <div className="animate-pulse space-y-4 w-full">
                      <div className="h-4 w-32 bg-dark-900/10 rounded" />
                      {Array.from({ length: 4 }).map((_, i) => (
                        <div key={i} className="flex items-center gap-3 pl-6">
                          <div className="w-3 h-3 bg-dark-900/10 rounded-full" />
                          <div className="h-4 bg-dark-900/5 rounded flex-1" />
                        </div>
                      ))}
                    </div>
                  </div>
                }
              >
                <TimelineTab segments={segments} segmentOutcomes={segmentOutcomes} />
              </Suspense>
            )}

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
