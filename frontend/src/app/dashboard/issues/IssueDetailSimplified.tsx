"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issueGroups as groupsApi, issues as issuesApi, integrations as intApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { UserJourney } from "@/components/UserJourney";
import { formatReplayTimestamp } from "@/lib/utils";
import {
  ArrowLeft,
  ExternalLink,
  Loader2,
  Monitor,
  User,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  CheckCircle2,
  Send,
  Trash2,
  ChevronDown,
  Copy,
  Check,
  Play,
  Globe,
  Laptop,
} from "lucide-react";
import { useState, useEffect, useRef } from "react";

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
  const diffMonths = Math.floor(diffDays / 30);
  return `${diffMonths}mo ago`;
}

export function IssueDetailSimplifiedInner() {
  const { id } = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const project = useProject();
  const queryClient = useQueryClient();
  const occurrenceParam = searchParams.get("occurrence");

  const [selectedOcc, setSelectedOcc] = useState<any>(null);
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [iframeKey, setIframeKey] = useState(0);
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);
  const [showStatusMenu, setShowStatusMenu] = useState(false);
  const [stepsCopied, setStepsCopied] = useState(false);
  const statusRef = useRef<HTMLDivElement>(null);
  const embedFixAttempted = useRef<string | null>(null);

  const { data: group, isLoading } = useQuery({
    queryKey: ["issue-group", project?.id, id],
    queryFn: () => groupsApi.get(project.id, id as string),
    enabled: !!project?.id && !!id,
  });

  const { data: occurrences = [] } = useQuery({
    queryKey: ["issue-group-occurrences", project?.id, id],
    queryFn: () => groupsApi.occurrences(project.id, id as string),
    enabled: !!project?.id && !!id && !!group,
  });

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
  });

  useEffect(() => {
    if (occurrences.length === 0) return;
    if (occurrenceParam) {
      const found = occurrences.find((o: any) => o.id === occurrenceParam);
      if (found) {
        setSelectedOcc(found);
        return;
      }
    }
    if (!selectedOcc) setSelectedOcc(occurrences[0]);
  }, [occurrences, occurrenceParam, selectedOcc]);

  const enableEmbed = useMutation({
    mutationFn: (issueId: string) => issuesApi.enableReplayEmbed(project.id, issueId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-group-occurrences", project?.id, id] });
    },
  });

  useEffect(() => {
    if (
      selectedOcc &&
      selectedOcc.replay_url &&
      !selectedOcc.replay_embed_token &&
      embedFixAttempted.current !== selectedOcc.id
    ) {
      embedFixAttempted.current = selectedOcc.id;
      enableEmbed.mutate(selectedOcc.id);
    }
  }, [selectedOcc]);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
    setIframeKey((k) => k + 1);
  }, [selectedOcc?.id]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (statusRef.current && !statusRef.current.contains(e.target as Node)) {
        setShowStatusMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const updateGroup = useMutation({
    mutationFn: (data: any) => groupsApi.update(project.id, id as string, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
    },
  });

  const sendLinear = useMutation({
    mutationFn: () => intApi.sendToLinear(project.id, id as string, id as string),
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      const ref = data.linear_identifier || data.linear_issue_id;
      setToast({ message: ref ? `Created Linear issue: ${ref}` : "Created Linear issue", url: data.url });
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

  const deleteGroup = useMutation({
    mutationFn: () => groupsApi.delete(project.id, id as string),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
      router.push("/dashboard");
    },
  });

  useEffect(() => {
    function isTyping() {
      const el = document.activeElement;
      if (!el) return false;
      const tag = el.tagName.toLowerCase();
      return tag === "input" || tag === "textarea" || tag === "select" || (el as HTMLElement).isContentEditable;
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (isTyping()) return;
      if (e.key === "Escape") {
        e.preventDefault();
        router.push("/dashboard");
        return;
      }
      if (e.key === "1" && !e.metaKey && !e.ctrlKey) {
        updateGroup.mutate({ status: "open", feedback: null, feedback_note: null });
        return;
      }
      if (e.key === "2" && !e.metaKey && !e.ctrlKey) {
        updateGroup.mutate({ status: "accepted" });
        return;
      }
      if (e.key === "3" && !e.metaKey && !e.ctrlKey) {
        updateGroup.mutate({ status: "resolved" });
        return;
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [router, updateGroup]);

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

  function jumpToMoment() {
    if (replayTimestampMs != null) {
      setIframeKey((k) => k + 1);
      setIframeLoading(true);
    }
  }

  if (isLoading || !group) {
    return (
      <div className="min-h-screen flex flex-col bg-vanilla-100">
        <div className="flex items-center h-16 px-6 border-b border-dark-900/10 bg-white shrink-0">
          <div className="w-8 h-8 rounded-md bg-gray-100 animate-pulse" />
          <div className="ml-4 h-5 w-48 bg-gray-200 rounded animate-pulse" />
        </div>
      </div>
    );
  }

  const isLinearConfigured = integrations.some((i: any) => i.type === "linear");
  const isSlackConfigured = integrations.some((i: any) => i.type === "slack");
  const isSentToLinear = !!group.linear_issue_id;

  const replayUrl = selectedOcc?.replay_url || group.sample_replay_url;
  const replayEmbedToken = selectedOcc?.replay_embed_token;
  const replayTimestampMs: number | undefined = selectedOcc?.technical_details?.replay_timestamp_ms;
  const replaySeekUrl =
    replayUrl && replayTimestampMs != null
      ? `${replayUrl}?t=${Math.floor(replayTimestampMs / 1000)}`
      : replayUrl;

  const currentIdx = occurrences.findIndex((o: any) => o.id === selectedOcc?.id);
  const affectedUsersList = Array.from(
    new Set(occurrences.map((o: any) => o.session_metadata?.distinct_id || o.session_id))
  ).filter(Boolean);

  let statusLabel = "New";
  let statusColor = "bg-gray-100 text-dark-600";
  if (group.status === "resolved" || group.feedback === "false_positive" || group.feedback === "not_relevant") {
    statusLabel = "Closed";
    statusColor = "bg-green-100 text-green-700 border border-green-200";
  } else if (group.status === "accepted") {
    statusLabel = "In Progress";
    statusColor = "bg-sky-100 text-sky-700 border border-sky-200";
  }

  const occMeta = selectedOcc?.session_metadata || {};

  return (
    <div className="h-screen flex flex-col bg-vanilla-100 overflow-hidden">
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
              Open in Linear <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      )}

      <div className="flex items-center justify-between h-16 px-6 border-b border-dark-900/10 bg-white shrink-0 z-10">
        <div className="flex items-center gap-4 min-w-0">
          <button
            onClick={() => router.push("/dashboard")}
            className="flex items-center gap-1.5 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">Back to board</span>
          </button>
          <div className="w-px h-4 bg-dark-900/10" />
          <div className="flex items-center gap-3 min-w-0">
            <SeverityBadge severity={group.severity} />
            <h1 className="text-sm font-semibold text-dark-900 truncate max-w-lg" title={group.title}>
              {group.title}
            </h1>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <div className="relative" ref={statusRef}>
            <button
              onClick={() => setShowStatusMenu(!showStatusMenu)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-medium uppercase tracking-wider rounded-md transition-colors ${statusColor}`}
            >
              {statusLabel}
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {showStatusMenu && (
              <div className="absolute top-full right-0 mt-1 w-40 bg-white border border-dark-900/10 rounded-lg shadow-lg overflow-hidden py-1 z-50">
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "open", feedback: null, feedback_note: null });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-dark-900 hover:bg-vanilla-100"
                >
                  Move to New
                </button>
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "accepted" });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-sky-700 hover:bg-vanilla-100"
                >
                  Move to In Progress
                </button>
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "resolved" });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-green-700 hover:bg-vanilla-100"
                >
                  Resolve
                </button>
                <div className="border-t border-dark-900/5 my-1" />
                <button
                  onClick={() => {
                    updateGroup.mutate({ feedback: "not_relevant", status: "open" });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-dark-600 hover:bg-vanilla-100"
                >
                  Dismiss
                </button>
              </div>
            )}
          </div>
          <div className="w-px h-4 bg-dark-900/10" />
          <button
            onClick={() => {
              if (!isLinearConfigured) {
                setToast({ message: "Connect Linear in Settings to create tickets" });
                setTimeout(() => {
                  setToast(null);
                  router.push("/dashboard/settings");
                }, 2000);
                return;
              }
              if (!isSentToLinear) sendLinear.mutate();
            }}
            disabled={sendLinear.isPending || isSentToLinear}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border transition-colors disabled:opacity-50 ${
              isSentToLinear
                ? "bg-green-50 border-green-200 text-green-700"
                : "border-dark-900 bg-dark-900 text-white hover:bg-dark-900/90"
            }`}
          >
            {sendLinear.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : isSentToLinear ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            {isSentToLinear ? "Ticket Created" : "Create Ticket"}
          </button>
          {isSlackConfigured && (
            <button
              onClick={() => sendSlack.mutate()}
              disabled={sendSlack.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600 hover:bg-vanilla-100 transition-colors disabled:opacity-50"
            >
              {sendSlack.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <MessageSquare className="h-3.5 w-3.5" />
              )}
              Slack
            </button>
          )}
          <button
            onClick={() => {
              if (window.confirm("Delete this issue permanently?")) deleteGroup.mutate();
            }}
            title="Delete Issue"
            className="p-1.5 text-dark-600/30 hover:text-red-500 hover:bg-red-50 rounded-md transition-colors"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="flex-1 flex overflow-hidden">
        <div className="flex-[6] p-6 lg:p-10 flex flex-col overflow-y-auto">
          <div className="w-full bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden flex flex-col">
            <div className="flex items-center justify-between px-5 py-3 border-b border-dark-900/10 bg-[#FAFAFA]">
              <div className="flex items-center gap-3">
                <span className="text-sm font-semibold text-dark-900">
                  Session {currentIdx + 1} of {occurrences.length}
                </span>
                {selectedOcc && (
                  <span className="text-xs text-dark-600/60 font-mono flex items-center gap-2">
                    <User className="h-3 w-3" />
                    {occMeta.distinct_id || selectedOcc.session_id?.slice(0, 16) || "Anonymous"}
                    {selectedOcc.created_at && ` · ${timeAgo(selectedOcc.created_at)}`}
                  </span>
                )}
              </div>
            </div>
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
                    href={replayUrl}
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
                {replayUrl && (
                  <a
                    href={replayUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
                    title="Open PostHog Replay"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">PostHog</span>
                  </a>
                )}
                <div className="w-px h-4 bg-dark-900/10" />
                {occurrences.length > 1 && (
                  <div className="flex items-center gap-1">
                    <button
                      onClick={() => currentIdx > 0 && setSelectedOcc(occurrences[currentIdx - 1])}
                      disabled={currentIdx <= 0}
                      className="p-1.5 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-40 transition-colors text-dark-600"
                      title="Previous Session"
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() =>
                        currentIdx < occurrences.length - 1 && setSelectedOcc(occurrences[currentIdx + 1])
                      }
                      disabled={currentIdx >= occurrences.length - 1}
                      className="p-1.5 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-40 transition-colors text-dark-600"
                      title="Next Session"
                    >
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </div>
                )}
              </div>
            </div>
            {selectedOcc && (
              <div className="bg-[#FAFAFA] border-t border-dark-900/10 p-5">
                <h3 className="text-xs font-mono font-semibold uppercase text-dark-600/50 tracking-wider mb-4 flex items-center gap-2">
                  <Globe className="h-3.5 w-3.5" />
                  Current Session Context
                </h3>
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 text-sm">
                  <div>
                    <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                      Time
                    </span>
                    <span className="font-medium text-dark-900">
                      {selectedOcc.created_at
                        ? new Date(selectedOcc.created_at).toLocaleString()
                        : "-"}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                      Location
                    </span>
                    <span className="font-medium text-dark-900">{occMeta.$geoip_country_name || "-"}</span>
                  </div>
                  <div>
                    <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                      Browser
                    </span>
                    <span className="font-medium text-dark-900">{occMeta.$browser || "-"}</span>
                  </div>
                  <div>
                    <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                      OS
                    </span>
                    <span className="font-medium text-dark-900">{occMeta.$os || "-"}</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="flex-[4] border-l border-dark-900/10 bg-white flex flex-col overflow-y-auto">
          <div className="p-6 lg:p-10 space-y-10">
            <section>
              <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
                Issue Details
              </h2>
              <p className="text-base text-dark-600 leading-relaxed">
                {group.description || group.affected_element || "No detailed description provided."}
              </p>
            </section>
            {affectedUsersList.length > 0 && (
              <section>
                <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3 flex items-center gap-2">
                  <User className="h-4 w-4 text-dark-600/50" />
                  Affected Users
                </h2>
                <div className="flex flex-wrap gap-2">
                  {affectedUsersList.slice(0, 10).map((user: any) => (
                    <span
                      key={user}
                      className="inline-flex items-center px-2.5 py-1 rounded-md bg-vanilla-100 border border-dark-900/5 text-xs font-mono text-dark-900"
                    >
                      {user}
                    </span>
                  ))}
                  {affectedUsersList.length > 10 && (
                    <span className="inline-flex items-center px-2.5 py-1 text-xs font-mono text-dark-600/50">
                      +{affectedUsersList.length - 10} more
                    </span>
                  )}
                </div>
              </section>
            )}
            {selectedOcc?.user_journey && selectedOcc.user_journey.length > 0 && (
              <section>
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider flex items-center gap-2">
                    <Laptop className="h-4 w-4 text-dark-600/50" />
                    Steps to Reproduce
                  </h2>
                  <button
                    onClick={copyStepsToClipboard}
                    className="inline-flex items-center gap-1 px-2 py-1 text-xs font-medium text-dark-600/50 hover:text-dark-900 hover:bg-dark-900/5 rounded-md transition-colors"
                  >
                    {stepsCopied ? (
                      <Check className="h-3 w-3 text-green-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    {stepsCopied ? "Copied!" : "Copy"}
                  </button>
                </div>
                <div className="bg-[#FAFAFA] border border-dark-900/5 rounded-xl p-5">
                  <UserJourney steps={selectedOcc.user_journey} />
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
