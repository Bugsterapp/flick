"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issues as issuesApi, integrations as intApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { SourceBadge } from "@/components/SourceBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { TechnicalDetails } from "@/components/TechnicalDetails";
import { formatDate, formatDuration } from "@/lib/utils";
import Link from "next/link";
import {
  ArrowLeft,
  ExternalLink,
  Send,
  MessageSquare,
  CheckCircle2,
  Loader2,
  User,
  Clock,
  Monitor,
  Trash2,
  GitBranch,
  Layers,
  Code,
  Map,
  Info
} from "lucide-react";
import { useState } from "react";

type Tab = "overview" | "journey" | "technical" | "related";

export default function IssueDetailPage() {
  const { id } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [activeTab, setActiveTab] = useState<Tab>("overview");

  const { data: issue, isLoading } = useQuery({
    queryKey: ["issue", project?.id, id],
    queryFn: () => issuesApi.get(project.id, id as string),
    enabled: !!project?.id && !!id,
  });

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
  });

  const { data: relatedIssues = [] } = useQuery({
    queryKey: ["related-issues", project?.id, id],
    queryFn: () => issuesApi.getRelated(project.id, id as string),
    enabled: !!project?.id && !!id && !!issue,
  });

  const { data: sessionIssues = [] } = useQuery({
    queryKey: ["session-issues", project?.id, issue?.session_id],
    queryFn: () => issuesApi.listBySession(project.id, issue!.session_id),
    enabled: !!project?.id && !!issue?.session_id,
    select: (data: any[]) => data.filter((i: any) => i.id !== id),
  });

  const isLinearConfigured = integrations.some((integration: any) => integration.type === "linear");
  const isSlackConfigured = integrations.some((integration: any) => integration.type === "slack");

  const sendLinear = useMutation({
    mutationFn: () => intApi.sendToLinear(project.id, id as string),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["issue"] });
      queryClient.invalidateQueries({ queryKey: ["issues", project?.id] });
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
    mutationFn: () => intApi.sendToSlack(project.id, id as string),
    onSuccess: () => {
      setToast({ message: "Sent to Slack!" });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  const updateStatus = useMutation({
    mutationFn: (status: string) =>
      issuesApi.update(project.id, id as string, { status }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue"] });
    },
  });

  const deleteIssue = useMutation({
    mutationFn: () => issuesApi.delete(project.id, id as string),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issues"] });
      router.push("/dashboard");
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  if (isLoading || !issue) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-6 w-6 animate-spin text-gray-400" />
      </div>
    );
  }

  const meta = issue.session_metadata || {};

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
            <h3 className="font-semibold text-gray-900 mb-2">Delete issue?</h3>
            <p className="text-sm text-gray-600 mb-4">
              This action cannot be undone. The issue and all associated data will be permanently removed.
            </p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowDeleteConfirm(false)}
                className="px-3 py-1.5 text-sm border rounded-lg hover:bg-gray-50"
              >
                Cancel
              </button>
              <button
                onClick={() => {
                  setShowDeleteConfirm(false);
                  deleteIssue.mutate();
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
          <button
            onClick={() => router.push("/dashboard")}
            className="p-1.5 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 transition-colors text-dark-600 hover:text-dark-900"
          >
            <ArrowLeft className="h-5 w-5" />
          </button>
          <div>
            <h1 className="font-semibold font-mono text-xl text-dark-900 tracking-tight">{issue.title}</h1>
            <div className="flex items-center gap-2 mt-1.5 flex-wrap">
              <TypeBadge type={issue.type} />
              <SeverityBadge severity={issue.severity} />
              <SourceBadge source={issue.source} />
              <span className="text-xs font-mono text-dark-600 ml-2">
                {formatDate(issue.created_at)}
              </span>
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-3">
          {issue.status !== "resolved" && (
            <button
              onClick={() => updateStatus.mutate("resolved")}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-bold font-mono uppercase tracking-wider bg-green-50 text-green-700 border border-green-200 rounded-[10px] hover:bg-green-100 transition-colors mr-2"
            >
              <CheckCircle2 className="h-4 w-4" />
              Resolve
            </button>
          )}
          <button
            onClick={() => sendLinear.mutate()}
            disabled={sendLinear.isPending || !!issue.linear_issue_id || !isLinearConfigured}
            title={issue.linear_issue_id ? "Sent to Linear" : isLinearConfigured ? "Post this issue to Linear" : "Configure Linear"}
            className="p-2 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-50 transition-colors text-dark-600 hover:text-dark-900 group relative"
          >
            {sendLinear.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
          </button>
          <button
            onClick={() => sendSlack.mutate()}
            disabled={sendSlack.isPending || !isSlackConfigured}
            title={isSlackConfigured ? "Send the issue to Slack" : "Configure Slack"}
            className="p-2 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-50 transition-colors text-dark-600 hover:text-dark-900 group relative"
          >
            {sendSlack.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <MessageSquare className="h-4 w-4" />
            )}
          </button>
          
          <button
            onClick={() => setShowDeleteConfirm(true)}
            disabled={deleteIssue.isPending}
            title="Delete Issue"
            className="p-2 bg-white text-red-500 border border-dark-900/10 rounded-lg hover:bg-red-50 hover:border-red-200 disabled:opacity-50 transition-colors ml-2"
          >
            {deleteIssue.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Trash2 className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>

      <div className="flex-1 flex overflow-hidden bg-vanilla-200">
        {/* Left: Replay */}
        <div className="flex-1 flex flex-col p-6 items-center justify-center overflow-auto">
          <div className="w-full max-w-5xl aspect-[16/10] bg-dark-900 rounded-[16px] border-[1px] border-dark-900/10 shadow-sm overflow-hidden flex flex-col">
            {issue.replay_url ? (
              <iframe
                src={issue.replay_url}
                className="w-full h-full"
                allow="fullscreen"
                style={{ border: "none" }}
              />
            ) : (
              <div className="m-auto text-dark-600 text-center flex flex-col items-center">
                <Monitor className="h-12 w-12 mb-3 opacity-50" />
                <p className="text-sm font-medium font-sans">Session replay not available</p>
                <p className="text-xs mt-1 opacity-60 max-w-[250px] font-sans">
                  Replay embedding requires PostHog sharing to be enabled for this project.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Right: Issue details */}
        <div className="w-[450px] border-l border-dark-900/10 bg-white flex flex-col shrink-0">
          {/* Tabs */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0">
            {[
              { id: "overview", label: "Overview", icon: Info },
              { id: "journey", label: "Journey", icon: Map },
              { id: "technical", label: "Technical", icon: Code },
              { id: "related", label: "Related", icon: Layers },
            ].map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as Tab)}
                  className={`flex-1 flex items-center justify-center gap-1.5 py-3 text-xs font-mono font-bold uppercase tracking-wider transition-colors border-b-2 ${
                    active
                      ? "border-sky-500 text-sky-500 bg-vanilla-100"
                      : "border-transparent text-dark-600 hover:text-dark-900 hover:bg-vanilla-100/50"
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
                  <h3 className="text-xs font-mono font-bold uppercase text-dark-600 tracking-wider mb-2">
                    Description
                  </h3>
                  <p className="text-sm text-dark-900 leading-relaxed font-sans">
                    {issue.description || "No description available"}
                  </p>
                </div>

                {issue.affected_element && (
                  <div>
                    <h3 className="text-xs font-mono font-bold uppercase text-dark-600 tracking-wider mb-2">
                      Affected Element
                    </h3>
                    <code className="text-xs bg-vanilla-100 border border-dark-900/10 text-dark-900 px-3 py-2 rounded-lg block overflow-x-auto">
                      {issue.affected_element}
                    </code>
                  </div>
                )}

                <div>
                  <h3 className="text-xs font-mono font-bold uppercase text-dark-600 tracking-wider mb-2">
                    Session Info
                  </h3>
                  <div className="grid grid-cols-2 gap-4 text-sm bg-vanilla-100 border border-dark-900/10 rounded-[12px] p-4">
                    {meta.duration && (
                      <div className="flex items-center gap-2 text-dark-900 font-medium font-sans">
                        <Clock className="h-4 w-4 text-dark-600" />
                        {formatDuration(meta.duration)}
                      </div>
                    )}
                    {meta.person && (
                      <div className="flex items-center gap-2 text-dark-900 font-medium font-sans">
                        <User className="h-4 w-4 text-dark-600" />
                        <span className="truncate">{meta.person}</span>
                      </div>
                    )}
                    {meta.click_count != null && (
                      <div className="flex items-center gap-2 text-dark-600 font-sans">
                        <span className="font-mono bg-white border border-dark-900/10 px-1.5 rounded-[4px] text-xs">{meta.click_count}</span>
                        clicks
                      </div>
                    )}
                    {meta.keypress_count != null && (
                      <div className="flex items-center gap-2 text-dark-600 font-sans">
                        <span className="font-mono bg-white border border-dark-900/10 px-1.5 rounded-[4px] text-xs">{meta.keypress_count}</span>
                        keys
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {activeTab === "journey" && (
              <div className="space-y-4">
                {issue.user_journey && issue.user_journey.length > 0 ? (
                  <UserJourney steps={issue.user_journey} />
                ) : (
                  <p className="text-sm text-dark-600 font-sans">No user journey data available.</p>
                )}
              </div>
            )}

            {activeTab === "technical" && (
              <div className="space-y-4">
                {issue.technical_details ? (
                  <TechnicalDetails details={issue.technical_details} />
                ) : (
                  <p className="text-sm text-dark-600 font-sans">No technical details available.</p>
                )}
              </div>
            )}

            {activeTab === "related" && (
              <div className="space-y-8">
                {/* Same bug in other sessions */}
                <div>
                  <h3 className="text-xs font-mono font-bold uppercase text-dark-600 tracking-wider mb-3 flex items-center gap-1.5">
                    <GitBranch className="h-4 w-4" />
                    Same Bug in Other Sessions ({relatedIssues.length})
                  </h3>
                  {relatedIssues.length > 0 ? (
                    <div className="space-y-2">
                      {relatedIssues.map((ri: any) => (
                        <Link
                          key={ri.id}
                          href={`/dashboard/issues/${ri.id}`}
                          className="block rounded-xl border border-dark-900/10 bg-vanilla-100 p-3 hover:border-dark-900/20 transition-colors"
                        >
                          <div className="flex items-center justify-between mb-1.5">
                            <SeverityBadge severity={ri.severity} />
                            <span className="text-xs font-mono text-dark-600">
                              {formatDate(ri.created_at)}
                            </span>
                          </div>
                          <p className="text-xs text-dark-900 truncate font-mono bg-white border border-dark-900/10 px-2 py-1 rounded-md">
                            {ri.session_id}
                          </p>
                        </Link>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-dark-600 font-sans">No other occurrences found.</p>
                  )}
                </div>

                {/* Other issues in this session */}
                <div>
                  <h3 className="text-xs font-mono font-bold uppercase text-dark-600 tracking-wider mb-3 flex items-center gap-1.5">
                    <Layers className="h-4 w-4" />
                    Other Issues in Session ({sessionIssues.length})
                  </h3>
                  {sessionIssues.length > 0 ? (
                    <div className="space-y-2">
                      {sessionIssues.map((si: any) => (
                        <Link
                          key={si.id}
                          href={`/dashboard/issues/${si.id}`}
                          className="block rounded-xl border border-dark-900/10 bg-vanilla-100 p-3 hover:border-dark-900/20 transition-colors"
                        >
                          <div className="flex items-center gap-2 mb-2 flex-wrap">
                            <TypeBadge type={si.type} />
                            <SeverityBadge severity={si.severity} />
                          </div>
                          <p className="text-sm font-medium font-sans text-dark-900 line-clamp-2 leading-snug">{si.title}</p>
                        </Link>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-dark-600 font-sans">No other issues in this session.</p>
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
