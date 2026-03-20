"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { pendingIssues as pendingApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { TechnicalDetails } from "@/components/TechnicalDetails";
import { formatDate, formatReplayTimestamp } from "@/lib/utils";
import {
  ArrowLeft,
  ExternalLink,
  CheckCircle2,
  XCircle,
  Loader2,
  Monitor,
  Info,
  Map,
  Code,
  X,
  Play,
} from "lucide-react";
import { useState, useEffect, useRef } from "react";

type Tab = "overview" | "journey" | "technical";

export default function PendingIssueDetailPage() {
  const { isAdmin } = useDashboardAuth();
  const { id } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();

  if (!isAdmin) return null;
  const [toast, setToast] = useState("");
  const [activeTab, setActiveTab] = useState<Tab>("overview");
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [iframeKey, setIframeKey] = useState(0);
  const embedFixAttempted = useRef<string | null>(null);

  const { data: issue, isLoading } = useQuery({
    queryKey: ["pending-issue", project?.id, id],
    queryFn: () => pendingApi.get(project.id, id as string),
    enabled: !!project?.id && !!id,
  });

  const enableEmbed = useMutation({
    mutationFn: (issueId: string) => pendingApi.enableReplayEmbed(project.id, issueId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pending-issue", project?.id, id] });
    },
  });

  useEffect(() => {
    if (
      issue &&
      issue.replay_url &&
      !issue.replay_embed_token &&
      embedFixAttempted.current !== issue.id
    ) {
      embedFixAttempted.current = issue.id;
      enableEmbed.mutate(issue.id);
    }
  }, [issue]);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
    setIframeKey((k) => k + 1);
  }, [issue?.id]);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 4000);
  };

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["pending-issue", project?.id, id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues", project?.id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues-stats", project?.id] });
  };

  const approveMut = useMutation({
    mutationFn: () => pendingApi.approve(project.id, id as string),
    onSuccess: () => {
      invalidate();
      showToast("Issue approved and published");
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  const rejectMut = useMutation({
    mutationFn: (reason?: string) => pendingApi.reject(project.id, id as string, reason),
    onSuccess: () => {
      invalidate();
      showToast("Issue rejected");
      setShowRejectModal(false);
      setRejectReason("");
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  if (isLoading || !issue) {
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
        </div>
        <div className="flex-1 flex items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-dark-600/30" />
        </div>
      </div>
    );
  }

  const isPending = issue.review_status === "pending";
  const replayTimestampMs: number | undefined = issue.technical_details?.replay_timestamp_ms;

  return (
    <div className="h-screen flex flex-col">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Reject modal */}
      {showRejectModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
          <div className="bg-white rounded-xl border border-dark-900/10 shadow-2xl p-6 w-full max-w-md mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold text-dark-900">Reject Issue</h3>
              <button
                onClick={() => { setShowRejectModal(false); setRejectReason(""); }}
                className="text-dark-600/40 hover:text-dark-900 transition-colors"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <textarea
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Reason for rejection (optional)..."
              rows={3}
              className="w-full px-3 py-2 border border-dark-900/10 rounded-lg text-sm text-dark-900 outline-none focus:ring-2 focus:ring-red-400 placeholder:text-dark-600/40 resize-none"
            />
            <div className="flex justify-end gap-2 mt-4">
              <button
                onClick={() => { setShowRejectModal(false); setRejectReason(""); }}
                className="px-4 py-2 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => rejectMut.mutate(rejectReason || undefined)}
                disabled={rejectMut.isPending}
                className="inline-flex items-center gap-2 px-4 py-2 bg-red-500 text-white text-sm font-semibold rounded-lg hover:bg-red-600 disabled:opacity-50 transition-colors"
              >
                {rejectMut.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Reject
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Top bar */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-dark-900/10 bg-white shrink-0">
        <div className="flex items-center gap-4">
          <button
            onClick={() => router.push("/dashboard/review")}
            className="p-1.5 border border-dark-900/10 rounded-md hover:bg-vanilla-100 transition-colors text-dark-600 hover:text-dark-900 shadow-sm bg-white"
            title="Back to Review"
          >
            <ArrowLeft className="h-5 w-5" />
          </button>
          <div>
            <h1 className="font-semibold font-mono text-xl text-dark-900 tracking-tight">{issue.title}</h1>
            <div className="flex items-center gap-2 mt-1.5 flex-wrap">
              <TypeBadge type={issue.type} />
              <SeverityBadge severity={issue.severity} />
              {issue.review_status !== "pending" && (
                <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-[6px] border text-[10px] font-mono font-bold uppercase tracking-wider ${
                  issue.review_status === "approved"
                    ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                    : "bg-red-50 border-red-200 text-red-700"
                }`}>
                  {issue.review_status === "approved" ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : (
                    <XCircle className="h-3 w-3" />
                  )}
                  {issue.review_status}
                </span>
              )}
            </div>
          </div>
        </div>

        {isPending && (
          <div className="flex items-center gap-2">
            <button
              onClick={() => approveMut.mutate()}
              disabled={approveMut.isPending}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-emerald-500 text-white text-sm font-semibold rounded-lg hover:bg-emerald-600 disabled:opacity-50 transition-colors"
            >
              {approveMut.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <CheckCircle2 className="h-4 w-4" />
              )}
              Approve
            </button>
            <button
              onClick={() => setShowRejectModal(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-white text-red-500 border border-red-200 text-sm font-semibold rounded-lg hover:bg-red-50 transition-colors"
            >
              <XCircle className="h-4 w-4" />
              Reject
            </button>
          </div>
        )}
      </div>

      {/* Main content */}
      <div className="flex-1 flex overflow-hidden bg-[#FAFAFA]">
        {/* Left: Replay */}
        <div className="flex-1 flex flex-col p-6 overflow-auto">
          <div className="w-full max-w-5xl mx-auto bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden flex flex-col">
            <div className="w-full bg-[#1A1A1A] aspect-video relative flex flex-col">
              {issue.replay_embed_token && issue.replay_url && !iframeError ? (
                <>
                  {iframeLoading && (
                    <div className="absolute inset-0 flex items-center justify-center z-10">
                      <Loader2 className="h-8 w-8 animate-spin text-dark-600/50" />
                    </div>
                  )}
                  <iframe
                    key={iframeKey}
                    src={
                      issue.replay_url && replayTimestampMs != null
                        ? `${issue.replay_url}?t=${Math.floor(replayTimestampMs / 1000)}`
                        : issue.replay_url
                    }
                    className="w-full h-full"
                    allow="fullscreen"
                    style={{ border: "none" }}
                    onLoad={() => setIframeLoading(false)}
                    onError={() => { setIframeLoading(false); setIframeError(true); }}
                  />
                </>
              ) : issue.replay_url && enableEmbed.isPending ? (
                <div className="m-auto text-center flex flex-col items-center">
                  <Loader2 className="h-8 w-8 animate-spin mb-3 text-dark-600/30" />
                  <p className="text-sm text-dark-600/30">Loading replay...</p>
                </div>
              ) : issue.replay_url ? (
                <div className="m-auto text-center flex flex-col items-center">
                  <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
                  <p className="text-sm font-medium text-dark-600/30">
                    {iframeError ? "Replay failed to load" : "Replay embedding unavailable"}
                  </p>
                  <a
                    href={issue.replay_url}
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
                      onClick={() => { setIframeKey((k) => k + 1); setIframeLoading(true); }}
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
                {issue.technical_details?.braintrust_trace_url && (
                  <a
                    href={issue.technical_details.braintrust_trace_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-amber-600 hover:text-amber-700 transition-colors"
                    title="Open Braintrust Trace"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Braintrust</span>
                  </a>
                )}
                {issue.replay_url && (
                  <a
                    href={issue.replay_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
                    title="Open PostHog Replay"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">PostHog</span>
                  </a>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Right: Details */}
        <div className="w-[450px] border-l border-dark-900/10 bg-white flex flex-col shrink-0">
          {/* Tabs */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0">
            {[
              { id: "overview" as const, label: "Overview", icon: Info },
              { id: "journey" as const, label: "Journey", icon: Map },
              { id: "technical" as const, label: "Technical", icon: Code },
            ].map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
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

          {/* Tab content */}
          <div className="flex-1 overflow-y-auto p-6">
            {activeTab === "overview" && (
              <div className="space-y-6">
                <div>
                  <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                    Description
                  </h3>
                  <p className="text-sm text-gray-700 leading-relaxed font-sans">
                    {issue.description || "No description available"}
                  </p>
                </div>

                {issue.affected_element && (
                  <div>
                    <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                      Affected Element
                    </h3>
                    <code className="text-xs bg-[#FAFAFA] border border-dark-900/10 text-dark-900 px-3 py-2 rounded-lg block overflow-x-auto">
                      {issue.affected_element}
                    </code>
                  </div>
                )}

                <div>
                  <h3 className="text-xs font-mono font-semibold uppercase text-dark-900 tracking-wider mb-2">
                    Details
                  </h3>
                  <div className="grid grid-cols-2 gap-3 text-sm">
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3">
                      <p className="text-xs text-dark-600/70">Session ID</p>
                      <p className="font-mono text-xs text-dark-900 truncate mt-0.5">{issue.session_id}</p>
                    </div>
                    <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3">
                      <p className="text-xs text-dark-600/70">Detected</p>
                      <p className="font-mono text-xs text-dark-900 mt-0.5">{formatDate(issue.created_at)}</p>
                    </div>
                    {issue.fingerprint && (
                      <div className="bg-[#FAFAFA] border border-dark-900/10 rounded-lg p-3 col-span-2">
                        <p className="text-xs text-dark-600/70">Fingerprint</p>
                        <p className="font-mono text-xs text-dark-900 truncate mt-0.5">{issue.fingerprint}</p>
                      </div>
                    )}
                  </div>
                </div>

                {issue.review_status === "rejected" && issue.rejection_reason && (
                  <div>
                    <h3 className="text-xs font-mono font-semibold uppercase text-red-600 tracking-wider mb-2">
                      Rejection Reason
                    </h3>
                    <div className="bg-red-50 border border-red-200 rounded-lg p-3">
                      <p className="text-sm text-red-700">{issue.rejection_reason}</p>
                    </div>
                  </div>
                )}
              </div>
            )}

            {activeTab === "journey" && (
              <div className="space-y-4">
                {issue.user_journey && issue.user_journey.length > 0 ? (
                  <UserJourney steps={issue.user_journey} />
                ) : (
                  <p className="text-sm text-dark-600/70">No user journey data available.</p>
                )}
              </div>
            )}

            {activeTab === "technical" && (
              <div className="space-y-4">
                {issue.technical_details ? (
                  <TechnicalDetails
                    details={issue.technical_details}
                    replayUrl={issue.replay_url}
                  />
                ) : (
                  <p className="text-sm text-dark-600/70">No technical details available.</p>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
