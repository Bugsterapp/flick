"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { issueGroups as groupsApi, issues as issuesApi, integrations as intApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { TechnicalDetails } from "@/components/TechnicalDetails";
import { formatDate, formatDuration, formatReplayTimestamp } from "@/lib/utils";
import { IssueDetailSimplifiedInner } from "../IssueDetailSimplified";
import {
  ArrowLeft,
  ExternalLink,
  CheckCircle2,
  Loader2,
  User,
  Users,
  Clock,
  Monitor,
  Trash2,
  Layers,
  Info,
  Calendar,
  Hash,
  Map,
  Code,
  ChevronLeft,
  ChevronRight,
  Timer,
  MessageSquareWarning,
  MoreHorizontal,
  Send,
  MessageSquare,
  X,
} from "lucide-react";
import { useState, useEffect, useRef, Suspense } from "react";

type Tab = "overview" | "journey" | "technical" | "occurrences";

export default function IssueGroupDetailPage() {
  const { isAdmin } = useDashboardAuth();
  if (!isAdmin) {
    return (
      <Suspense
        fallback={
          <div className="h-screen flex items-center justify-center bg-vanilla-100">
            <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
          </div>
        }
      >
        <IssueDetailSimplifiedInner />
      </Suspense>
    );
  }
  return <IssueDetailAdmin />;
}

function IssueDetailAdmin() {
  const { id } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [activeTab, setActiveTab] = useState<Tab>("overview");
  const [selectedOccurrence, setSelectedOccurrence] = useState<any>(null);
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [iframeKey, setIframeKey] = useState(0);
  const embedFixAttempted = useRef<string | null>(null);
  const [showFeedbackMenu, setShowFeedbackMenu] = useState(false);
  const [feedbackNoteInput, setFeedbackNoteInput] = useState("");
  const [pendingFeedback, setPendingFeedback] = useState<string | null>(null);
  const [showActionsMenu, setShowActionsMenu] = useState(false);
  const [feedbackSubOpen, setFeedbackSubOpen] = useState(false);
  const actionsRef = useRef<HTMLDivElement>(null);

  const { data: group, isLoading } = useQuery({
    queryKey: ["issue-group", project?.id, id],
    queryFn: () => groupsApi.get(project.id, id as string),
    enabled: !!project?.id && !!id,
  });

  // Fetch issue groups for navigation
  const { data: groupsResult } = useQuery({
    queryKey: ["issue-groups", project?.id],
    queryFn: () => groupsApi.list(project.id),
    enabled: !!project?.id,
  });

  const groupsList = groupsResult?.data ?? [];
  const currentGroupIndex = groupsList.findIndex((g: any) => g.id === id);
  const prevGroupId = currentGroupIndex > 0 ? groupsList[currentGroupIndex - 1].id : null;
  const nextGroupId = currentGroupIndex !== -1 && currentGroupIndex < groupsList.length - 1 ? groupsList[currentGroupIndex + 1].id : null;

  // Reset state on navigation
  useEffect(() => {
    setActiveTab("overview");
    setSelectedOccurrence(null);
    setIframeLoading(true);
    setIframeError(false);
    setIframeKey((k) => k + 1);
  }, [id]);

  const { data: occurrences = [] } = useQuery({
    queryKey: ["issue-group-occurrences", project?.id, id],
    queryFn: () => groupsApi.occurrences(project.id, id as string),
    enabled: !!project?.id && !!id,
  });

  // Auto-select the first occurrence when data loads
  useEffect(() => {
    if (occurrences.length > 0 && !selectedOccurrence) {
      setSelectedOccurrence(occurrences[0]);
    }
  }, [occurrences, selectedOccurrence]);

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
    staleTime: 5 * 60_000,
  });

  const enableEmbed = useMutation({
    mutationFn: (issueId: string) => issuesApi.enableReplayEmbed(project.id, issueId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-group-occurrences", project?.id, id] });
    },
  });

  useEffect(() => {
    if (
      selectedOccurrence &&
      selectedOccurrence.replay_url &&
      !selectedOccurrence.replay_embed_token &&
      embedFixAttempted.current !== selectedOccurrence.id
    ) {
      embedFixAttempted.current = selectedOccurrence.id;
      enableEmbed.mutate(selectedOccurrence.id);
    }
  }, [selectedOccurrence]);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
  }, [selectedOccurrence?.id]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (actionsRef.current && !actionsRef.current.contains(e.target as Node)) {
        setShowActionsMenu(false);
        setFeedbackSubOpen(false);
        setPendingFeedback(null);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const submitFeedback = (feedback: string, note: string) => {
    updateGroup.mutate(
      { feedback, feedback_note: note || "" },
      {
        onSuccess: () => {
          setShowFeedbackMenu(false);
          setPendingFeedback(null);
          setFeedbackNoteInput("");
          setToast({ message: feedback ? `Marked as ${feedback.replace("_", " ")}` : "Feedback cleared" });
          setTimeout(() => setToast(null), 3000);
        },
      },
    );
  };

  const isLinearConfigured = integrations.some((integration: any) => integration.type === "linear");
  const isSlackConfigured = integrations.some((integration: any) => integration.type === "slack");

  const sendLinear = useMutation({
    mutationFn: () => intApi.sendToLinear(project.id, id as string, id as string),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups", project?.id] });
      const ref = data.linear_identifier || data.linear_issue_id;
      setToast({
        message: ref ? `Created Linear issue: ${ref}` : "Created Linear issue",
        url: data.url,
      });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  const sendSlack = useMutation({
    mutationFn: () => intApi.sendToSlack(project.id, id as string, id as string),
    onSuccess: () => {
      setToast({ message: "Sent to Slack!" });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  const updateGroup = useMutation({
    mutationFn: (data: any) => groupsApi.update(project.id, id as string, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups", project?.id] });
    },
  });

  const deleteGroup = useMutation({
    mutationFn: () => groupsApi.delete(project.id, id as string),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
      router.push("/dashboard");
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  if (isLoading || !group) {
    return (
      <div className="h-screen flex flex-col bg-[#FAFAFA]">
        <div className="flex items-center justify-between px-6 py-4 border-b border-dark-900/10 bg-white shrink-0">
          <div className="flex items-center gap-4">
            <div className="w-8 h-8 rounded-md bg-gray-100 animate-pulse" />
            <div className="space-y-2">
              <div className="h-6 w-64 bg-gray-200 rounded-lg animate-pulse" />
              <div className="flex gap-2">
                <div className="h-5 w-20 rounded-[6px] bg-gray-100 animate-pulse" />
                <div className="h-5 w-24 rounded-[6px] bg-gray-100 animate-pulse" />
              </div>
            </div>
          </div>
          <div className="flex gap-3">
            <div className="w-24 h-9 rounded-lg bg-gray-100 animate-pulse" />
            <div className="w-9 h-9 rounded-md bg-gray-100 animate-pulse" />
            <div className="w-9 h-9 rounded-md bg-gray-100 animate-pulse" />
          </div>
        </div>
        <div className="flex-1 flex overflow-hidden">
          <div className="flex-1 p-6 flex items-center justify-center">
            <div className="w-full max-w-5xl aspect-[16/10] bg-gray-200 animate-pulse rounded-[16px]" />
          </div>
          <div className="w-[450px] border-l border-dark-900/10 bg-white p-6">
            <div className="space-y-8">
              <div className="space-y-2">
                <div className="h-3 w-20 bg-gray-200 rounded-lg animate-pulse" />
                <div className="h-4 w-full bg-gray-100 rounded-lg animate-pulse" />
                <div className="h-4 w-5/6 bg-gray-100 rounded-lg animate-pulse" />
              </div>
              <div className="space-y-2">
                <div className="h-3 w-24 bg-gray-200 rounded-lg animate-pulse" />
                <div className="h-20 w-full bg-gray-100 rounded-[12px] animate-pulse" />
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const replayUrl = selectedOccurrence?.replay_url || group.sample_replay_url;
  const replayEmbedToken = selectedOccurrence?.replay_embed_token;
  const occMeta = selectedOccurrence?.session_metadata || {};
  const replayTimestampMs: number | undefined = selectedOccurrence?.technical_details?.replay_timestamp_ms;
  const replaySeekUrl = replayUrl && replayTimestampMs != null
    ? `${replayUrl}?t=${Math.floor(replayTimestampMs / 1000)}`
    : replayUrl;

  return (
    <div className="h-screen flex flex-col">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          <p>{toast.message}</p>
          {toast.url && (
            <a
              href={toast.url}
              target="_blank"
              rel="noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-xs text-blue-200 hover:text-blue-100 underline"
            >
              Open in Linear
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      )}

      {/* Delete confirmation */}
      {showDeleteConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div className="bg-white rounded-lg shadow-xl p-6 max-w-sm w-full mx-4">
            <h3 className="font-semibold text-gray-900 mb-2">Delete issue group?</h3>
            <p className="text-sm text-dark-600 mb-4">
              This will remove the issue group. Individual occurrences will be unlinked but not deleted.
            </p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowDeleteConfirm(false)}
                className="px-3 py-1.5 text-sm border rounded-lg hover:bg-gray-100"
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  setShowDeleteConfirm(false);
                  deleteGroup.mutate();
                }}
                className="px-3 py-1.5 text-sm bg-red-600 text-white rounded-lg hover:bg-red-700"
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Top bar */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-dark-900/10 bg-white shrink-0">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <button
              onClick={() => router.push("/dashboard")}
              className="p-1.5 border border-dark-900/10 rounded-md hover:bg-vanilla-100 transition-colors text-dark-600 hover:text-dark-900 shadow-sm bg-white"
              title="Back to Dashboard"
            >
              <ArrowLeft className="h-5 w-5" />
            </button>
            <div className="flex items-center h-[34px] border border-dark-900/10 rounded-md bg-white shadow-sm overflow-hidden">
              <button
                onClick={() => prevGroupId && router.push(`/dashboard/issues/${prevGroupId}`)}
                disabled={!prevGroupId}
                className="px-2 h-full hover:bg-vanilla-100 disabled:opacity-30 transition-colors text-dark-600 hover:text-dark-900 flex items-center border-r border-dark-900/10"
                title="Previous Issue"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                onClick={() => nextGroupId && router.push(`/dashboard/issues/${nextGroupId}`)}
                disabled={!nextGroupId}
                className="px-2 h-full hover:bg-vanilla-100 disabled:opacity-30 transition-colors text-dark-600 hover:text-dark-900 flex items-center"
                title="Next Issue"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
          <div>
            <h1 className="font-semibold font-mono text-xl text-dark-900 tracking-tight">{group.title}</h1>
            <div className="flex items-center gap-2 mt-1.5 flex-wrap">
              <TypeBadge type={group.type} />
              <SeverityBadge severity={group.severity} />
              {group.session_count > 1 && (
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] border border-sky-200 bg-sky-50 text-sky-700 text-[10px] font-mono font-bold">
                  <Layers className="w-3 h-3" />
                  {group.session_count} sessions
                </span>
              )}
              {group.occurrence_count > 1 && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] border border-dark-900/10 bg-[#FAFAFA] text-dark-600 text-[10px] font-mono font-bold">
                  {group.occurrence_count}x
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2">
          {/* Kebab menu */}
          <div className="relative" ref={actionsRef}>
            <button
              onClick={() => { setShowActionsMenu(!showActionsMenu); setFeedbackSubOpen(false); setPendingFeedback(null); setFeedbackNoteInput(""); }}
              className="p-2 border border-dark-900/10 rounded-md hover:bg-gray-100 transition-colors text-dark-600 hover:text-dark-900 shadow-sm"
            >
              <MoreHorizontal className="h-5 w-5" />
            </button>

            {showActionsMenu && (
              <div className="absolute right-0 top-full mt-1 w-64 bg-white border border-dark-900/10 rounded-xl shadow-lg z-50">
                {!feedbackSubOpen ? (
                  <div className="py-1">
                    {/* Send to Linear */}
                    <button
                      onClick={() => { sendLinear.mutate(); setShowActionsMenu(false); }}
                      disabled={sendLinear.isPending || !!group.linear_issue_id || !isLinearConfigured}
                      className="w-full text-left px-4 py-2.5 text-sm hover:bg-gray-50 transition-colors flex items-center gap-3 disabled:opacity-40"
                    >
                      {sendLinear.isPending ? (
                        <Loader2 className="h-4 w-4 animate-spin text-dark-600" />
                      ) : (
                        <img src="/linear-icon.png" alt="Linear" className="h-4 w-4" />
                      )}
                      {group.linear_issue_id ? "Sent to Linear" : "Send to Linear"}
                      {group.linear_issue_id && <CheckCircle2 className="h-3.5 w-3.5 text-green-500 ml-auto" />}
                    </button>

                    {/* Send to Slack */}
                    <button
                      onClick={() => { sendSlack.mutate(); setShowActionsMenu(false); }}
                      disabled={sendSlack.isPending || !isSlackConfigured}
                      className="w-full text-left px-4 py-2.5 text-sm hover:bg-gray-50 transition-colors flex items-center gap-3 disabled:opacity-40"
                    >
                      {sendSlack.isPending ? (
                        <Loader2 className="h-4 w-4 animate-spin text-dark-600" />
                      ) : (
                        <MessageSquare className="h-4 w-4 text-dark-600" />
                      )}
                      Send to Slack
                    </button>

                    <div className="border-t border-dark-900/5 my-1" />

                    {/* Feedback */}
                    <button
                      onClick={() => setFeedbackSubOpen(true)}
                      className={`w-full text-left px-4 py-2.5 text-sm hover:bg-gray-50 transition-colors flex items-center gap-3 ${group.feedback ? "font-medium" : ""}`}
                    >
                      <MessageSquareWarning className="h-4 w-4 text-dark-600" />
                      {group.feedback === "false_positive"
                        ? "False Positive"
                        : group.feedback === "not_relevant"
                        ? "Not Relevant"
                        : "Feedback"}
                      {group.feedback && (
                        <span className={`ml-auto w-2 h-2 rounded-full ${group.feedback === "false_positive" ? "bg-orange-400" : "bg-gray-400"}`} />
                      )}
                    </button>

                    <div className="border-t border-dark-900/5 my-1" />

                    {/* Delete */}
                    <button
                      onClick={() => { setShowActionsMenu(false); setShowDeleteConfirm(true); }}
                      className="w-full text-left px-4 py-2.5 text-sm text-red-600 hover:bg-red-50 transition-colors flex items-center gap-3"
                    >
                      <Trash2 className="h-4 w-4" />
                      Delete Issue
                    </button>
                  </div>
                ) : !pendingFeedback ? (
                  <div className="py-1">
                    <button
                      onClick={() => { setFeedbackSubOpen(false); }}
                      className="w-full text-left px-4 py-2 text-xs text-dark-600/60 hover:text-dark-900 transition-colors flex items-center gap-1"
                    >
                      <ChevronLeft className="h-3 w-3" />
                      Back
                    </button>
                    <button
                      onClick={() => { setPendingFeedback("false_positive"); setFeedbackNoteInput(group.feedback === "false_positive" ? (group.feedback_note || "") : ""); }}
                      className={`w-full text-left px-4 py-2.5 text-sm hover:bg-orange-50 transition-colors flex items-center gap-2 ${group.feedback === "false_positive" ? "bg-orange-50 font-medium" : ""}`}
                    >
                      <span className="w-2 h-2 rounded-full bg-orange-400" />
                      False Positive
                      <span className="text-xs text-dark-600/50 ml-auto">Not a real bug</span>
                    </button>
                    <button
                      onClick={() => { setPendingFeedback("not_relevant"); setFeedbackNoteInput(group.feedback === "not_relevant" ? (group.feedback_note || "") : ""); }}
                      className={`w-full text-left px-4 py-2.5 text-sm hover:bg-gray-100 transition-colors flex items-center gap-2 ${group.feedback === "not_relevant" ? "bg-gray-100 font-medium" : ""}`}
                    >
                      <span className="w-2 h-2 rounded-full bg-gray-400" />
                      Not Relevant
                      <span className="text-xs text-dark-600/50 ml-auto">Minor / not important</span>
                    </button>
                    {group.feedback && (
                      <>
                        <div className="border-t border-dark-900/5 my-1" />
                        <button
                          onClick={() => { submitFeedback("", ""); setShowActionsMenu(false); setFeedbackSubOpen(false); }}
                          className="w-full text-left px-4 py-2.5 text-sm text-red-600 hover:bg-red-50 transition-colors flex items-center gap-2"
                        >
                          <X className="h-3.5 w-3.5" />
                          Clear Feedback
                        </button>
                      </>
                    )}
                  </div>
                ) : (
                  <div className="p-3">
                    <button
                      onClick={() => setPendingFeedback(null)}
                      className="text-xs text-dark-600/60 hover:text-dark-900 transition-colors flex items-center gap-1 mb-2"
                    >
                      <ChevronLeft className="h-3 w-3" />
                      Back
                    </button>
                    <p className="text-xs font-medium text-dark-600/70 uppercase tracking-wider mb-2">
                      {pendingFeedback === "false_positive" ? "False Positive" : "Not Relevant"} — Add a note (optional)
                    </p>
                    <textarea
                      value={feedbackNoteInput}
                      onChange={(e) => setFeedbackNoteInput(e.target.value)}
                      placeholder="Why is this not a real issue? This helps improve detection..."
                      className="w-full text-sm border border-dark-900/10 rounded-lg px-3 py-2 resize-none focus:outline-none focus:ring-1 focus:ring-dark-900 focus:border-dark-900"
                      rows={3}
                      autoFocus
                    />
                    <div className="flex justify-end gap-2 mt-2">
                      <button
                        onClick={() => setPendingFeedback(null)}
                        className="px-3 py-1.5 text-xs border rounded-lg hover:bg-gray-100 transition-colors"
                      >
                        Cancel
                      </button>
                      <button
                        onClick={() => { submitFeedback(pendingFeedback, feedbackNoteInput); setShowActionsMenu(false); setFeedbackSubOpen(false); }}
                        disabled={updateGroup.isPending}
                        className="px-3 py-1.5 text-xs bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 transition-colors disabled:opacity-50"
                      >
                        {updateGroup.isPending ? "Saving..." : "Save"}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {group.status !== "resolved" && (
            <button
              onClick={() => updateGroup.mutate({ status: "resolved" })}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-bold font-mono uppercase tracking-wider bg-green-50 text-green-700 border border-green-200 rounded-[10px] hover:bg-green-100 transition-colors"
            >
              <CheckCircle2 className="h-4 w-4" />
              Resolve
            </button>
          )}
        </div>
      </div>

      {/* Main content: replay + details */}
      <div className="flex-1 flex overflow-hidden bg-[#FAFAFA]">
        {/* Left: Replay */}
        <div className="flex-1 flex flex-col p-6 items-center justify-center overflow-auto">
          <div className="w-full max-w-5xl aspect-[16/10] bg-[#1A1A1A] rounded-lg border border-dark-900/10 shadow-sm overflow-hidden flex flex-col relative">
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
                  onError={() => { setIframeLoading(false); setIframeError(true); }}
                />
              </>
            ) : replayUrl && enableEmbed.isPending ? (
              <div className="m-auto text-dark-600/50 text-center flex flex-col items-center">
                <Loader2 className="h-8 w-8 animate-spin mb-3 opacity-50" />
                <p className="text-sm font-medium text-dark-600/30">Enabling replay embed...</p>
              </div>
            ) : replayUrl ? (
              <div className="m-auto text-dark-600/50 text-center flex flex-col items-center">
                <Monitor className="h-12 w-12 mb-3 opacity-50" />
                <p className="text-sm font-medium text-dark-600/30">
                  {iframeError ? "Replay failed to load" : "Replay embedding unavailable"}
                </p>
                {enableEmbed.error && (enableEmbed.error as any)?.status === 403 && (
                  <p className="text-xs mt-2 text-amber-400 max-w-[320px]">
                    Your PostHog API key is missing the &quot;sharing_configuration:write&quot; scope.
                    Update it in PostHog &gt; Settings &gt; Personal API Keys, then reload.
                  </p>
                )}
                <a
                  href={replayUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium bg-gray-700 text-white rounded-lg hover:bg-gray-600 transition-colors"
                >
                  View in PostHog
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </div>
            ) : (
              <div className="m-auto text-dark-600/50 text-center flex flex-col items-center">
                <Monitor className="h-12 w-12 mb-3 opacity-50" />
                <p className="text-sm font-medium text-dark-600/30">Session replay not available</p>
                <p className="text-xs mt-1 opacity-60 max-w-[250px]">
                  Select an occurrence to view its replay.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Right: Details */}
        <div className="w-[450px] border-l border-dark-900/10 bg-white flex flex-col shrink-0">
          {/* Quick Switcher (only show if > 1 occurrence) */}
          {occurrences.length > 1 && (
            <div className="flex items-center justify-end px-4 py-2 border-b border-dark-900/10 bg-[#FAFAFA]">
              <div className="flex items-center gap-1">
                <button
                  onClick={() => {
                    const idx = occurrences.findIndex((o: any) => o.id === selectedOccurrence?.id);
                    if (idx > 0) setSelectedOccurrence(occurrences[idx - 1]);
                  }}
                  disabled={!selectedOccurrence || occurrences.findIndex((o: any) => o.id === selectedOccurrence.id) === 0}
                  className="p-1 rounded-lg hover:bg-dark-900/10 disabled:opacity-30 transition-colors"
                  title="Previous Occurrence"
                >
                  <ChevronLeft className="w-4 h-4 text-dark-900" />
                </button>
                <button
                  onClick={() => {
                    const idx = occurrences.findIndex((o: any) => o.id === selectedOccurrence?.id);
                    if (idx < occurrences.length - 1) setSelectedOccurrence(occurrences[idx + 1]);
                  }}
                  disabled={!selectedOccurrence || occurrences.findIndex((o: any) => o.id === selectedOccurrence.id) === occurrences.length - 1}
                  className="p-1 rounded-lg hover:bg-dark-900/10 disabled:opacity-30 transition-colors"
                  title="Next Occurrence"
                >
                  <ChevronRight className="w-4 h-4 text-dark-900" />
                </button>
              </div>
            </div>
          )}

          {/* Tabs */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0">
            {[
              { id: "overview", label: "Overview", icon: Info },
              { id: "journey", label: "Journey", icon: Map },
              { id: "technical", label: "Technical", icon: Code },
              ...(occurrences.length > 1 ? [{ id: "occurrences", label: `Occurrences (${occurrences.length})`, icon: Layers }] : []),
            ].map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as Tab)}
                  className={`flex-1 flex items-center justify-center gap-1.5 py-3 text-xs font-mono font-medium uppercase tracking-wider transition-colors border-b-2 ${
                    active
                      ? "border-dark-900/10 text-dark-900 bg-[#FAFAFA]"
                      : "border-transparent text-dark-600/70 hover:text-dark-900 hover:bg-[#FAFAFA]"
                  }`}
                >
                  <tab.icon className="w-3.5 h-3.5" />
                  {tab.label}
                </button>
              );
            })}
          </div>

          {/* Tab Content */}
          <div className="flex-1 overflow-y-auto p-6">
            {activeTab === "overview" && (
              <div className="space-y-6">
                <div>
                  <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                    Description
                  </h3>
                  <p className="text-sm text-gray-700 leading-relaxed font-sans mb-4">
                    {group.description || "No description available"}
                  </p>
                  
                  {/* Bug found at... */}
                  {selectedOccurrence && replayTimestampMs != null && (
                    <div className="flex items-center justify-between bg-amber-50 border border-amber-200 rounded-lg p-3">
                      <div className="flex items-center gap-2 text-sm text-amber-800 font-medium">
                        <Timer className="h-4 w-4 text-amber-500" />
                        Bug found at {selectedOccurrence?.technical_details?.replay_timestamp || formatReplayTimestamp(replayTimestampMs)}
                      </div>
                      {replayUrl && replayEmbedToken && (
                        <button
                          onClick={() => {
                            setIframeLoading(true);
                            setIframeError(false);
                            setIframeKey((k) => k + 1);
                          }}
                          className="text-xs font-medium text-amber-700 hover:text-amber-900 underline underline-offset-2"
                        >
                          Jump to moment
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {group.affected_element && (
                  <div>
                    <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                      Affected Element
                    </h3>
                    <code className="text-xs bg-[#FAFAFA] border border-dark-900/10 text-dark-900 px-3 py-2 rounded-lg block overflow-x-auto">
                      {group.affected_element}
                    </code>
                  </div>
                )}

                {group.affected_users && group.affected_users.length > 0 && (
                  <div>
                    <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2 flex items-center gap-1.5">
                      <Users className="h-4 w-4" />
                      Affected Users ({group.affected_users.length})
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {group.affected_users.map((user: string, idx: number) => (
                        <span
                          key={idx}
                          className="inline-flex items-center px-2 py-1 rounded-lg border border-dark-900/10 bg-[#FAFAFA] text-xs font-mono text-dark-900 truncate max-w-[180px]"
                        >
                          {user}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                
                <div>
                  <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                    Aggregate Stats
                  </h3>
                  <div className="grid grid-cols-2 gap-3 text-sm">
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3 flex items-center gap-2">
                      <Hash className="h-4 w-4 text-dark-600/50" />
                      <div>
                        <p className="text-xs text-dark-600/70">Occurrences</p>
                        <p className="font-mono font-semibold text-dark-900">{group.occurrence_count}</p>
                      </div>
                    </div>
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3 flex items-center gap-2">
                      <Layers className="h-4 w-4 text-dark-600/50" />
                      <div>
                        <p className="text-xs text-dark-600/70">Sessions</p>
                        <p className="font-mono font-semibold text-dark-900">{group.session_count}</p>
                      </div>
                    </div>
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3 flex items-center gap-2">
                      <Calendar className="h-4 w-4 text-dark-600/50" />
                      <div>
                        <p className="text-xs text-dark-600/70">First Seen</p>
                        <p className="font-mono text-xs text-dark-900">{formatDate(group.first_seen)}</p>
                      </div>
                    </div>
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3 flex items-center gap-2">
                      <Clock className="h-4 w-4 text-dark-600/50" />
                      <div>
                        <p className="text-xs text-dark-600/70">Last Seen</p>
                        <p className="font-mono text-xs text-dark-900">{formatDate(group.last_seen)}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {activeTab === "journey" && (
              <div className="space-y-4">
                {selectedOccurrence ? (
                  selectedOccurrence.user_journey && selectedOccurrence.user_journey.length > 0 ? (
                    <UserJourney steps={selectedOccurrence.user_journey} />
                  ) : (
                    <p className="text-sm text-dark-600/70">No user journey data for this occurrence.</p>
                  )
                ) : (
                  <p className="text-sm text-dark-600/70">Select an occurrence to view its user journey.</p>
                )}
              </div>
            )}

            {activeTab === "technical" && (
              <div className="space-y-4">
                {selectedOccurrence ? (
                  selectedOccurrence.technical_details ? (
                    <TechnicalDetails
                      details={selectedOccurrence.technical_details}
                      replayUrl={selectedOccurrence.replay_url}
                    />
                  ) : (
                    <p className="text-sm text-dark-600/70">No technical details for this occurrence.</p>
                  )
                ) : (
                  <p className="text-sm text-dark-600/70">Select an occurrence to view technical details.</p>
                )}
              </div>
            )}

            {activeTab === "occurrences" && (
              <div className="space-y-2">
                {occurrences.length > 0 ? (
                  occurrences.map((occ: any) => {
                    const isSelected = selectedOccurrence?.id === occ.id;
                    return (
                      <button
                        key={occ.id}
                        onClick={() => setSelectedOccurrence(isSelected ? null : occ)}
                        className={`w-full text-left rounded-lg border p-3 transition-colors ${
                          isSelected
                            ? "border-dark-900/10 bg-[#FAFAFA]"
                            : "border-dark-900/10 bg-white hover:border-dark-900/10 hover:bg-[#FAFAFA]"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <div className="flex items-center gap-2">
                            <SeverityBadge severity={occ.severity} />
                            {occ.technical_details?.replay_timestamp && (
                              <span className="inline-flex items-center gap-1 text-[10px] font-mono font-medium text-amber-700 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded-full">
                                <Timer className="h-3 w-3" />
                                {occ.technical_details.replay_timestamp}
                              </span>
                            )}
                          </div>
                          <span className="text-xs font-mono text-dark-600/70">
                            {formatDate(occ.created_at)}
                          </span>
                        </div>
                        <p className="text-xs text-dark-900 truncate font-mono bg-white border px-2 py-1 rounded">
                          {occ.session_id}
                        </p>
                        {occ.replay_url && (
                          <div className="mt-2 flex items-center gap-2">
                            <a
                              href={occ.replay_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="text-xs text-blue-600 hover:text-blue-800 inline-flex items-center gap-1"
                            >
                              View replay
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          </div>
                        )}
                      </button>
                    );
                  })
                ) : (
                  <p className="text-sm text-dark-600/70">No occurrences found.</p>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
