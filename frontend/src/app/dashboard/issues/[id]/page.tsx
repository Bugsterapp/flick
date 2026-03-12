"use client";

import { useParams, useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issues as issuesApi, integrations as intApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { TechnicalDetails } from "@/components/TechnicalDetails";
import { formatDate, formatDuration } from "@/lib/utils";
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
} from "lucide-react";
import { useState } from "react";

export default function IssueDetailPage() {
  const { id } = useParams();
  const router = useRouter();
  const project = useProject();
  const queryClient = useQueryClient();
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);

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

      {/* Top bar */}
      <div className="flex items-center justify-between px-6 py-3 border-b bg-white shrink-0">
        <div className="flex items-center gap-3">
          <button
            onClick={() => router.push("/dashboard")}
            className="p-1 hover:bg-gray-100 rounded"
          >
            <ArrowLeft className="h-5 w-5" />
          </button>
          <div>
            <h1 className="font-semibold text-lg">{issue.title}</h1>
            <div className="flex items-center gap-2 mt-0.5">
              <TypeBadge type={issue.type} />
              <SeverityBadge severity={issue.severity} />
              <span className="text-xs text-gray-400">
                {formatDate(issue.created_at)}
              </span>
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => sendLinear.mutate()}
            disabled={sendLinear.isPending || !!issue.linear_issue_id || !isLinearConfigured}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm border rounded-lg hover:bg-gray-50 disabled:opacity-50"
          >
            {sendLinear.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            {issue.linear_issue_id
              ? "Sent to Linear"
              : isLinearConfigured
                ? "Send to Linear"
                : "Configure Linear"}
          </button>
          <button
            onClick={() => sendSlack.mutate()}
            disabled={sendSlack.isPending || !isSlackConfigured}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm border rounded-lg hover:bg-gray-50 disabled:opacity-50"
          >
            {sendSlack.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <MessageSquare className="h-3.5 w-3.5" />
            )}
            {isSlackConfigured ? "Send to Slack" : "Configure Slack"}
          </button>
          {issue.status !== "resolved" && (
            <button
              onClick={() => updateStatus.mutate("resolved")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm bg-green-50 text-green-700 border border-green-200 rounded-lg hover:bg-green-100"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Resolve
            </button>
          )}
        </div>
      </div>

      {/* Main content: replay + details */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left: Replay */}
        <div className="flex-1 bg-black flex items-center justify-center p-4">
          {issue.replay_url ? (
            <iframe
              src={issue.replay_url}
              className="w-full h-full rounded-lg"
              allow="fullscreen"
              style={{ border: "none" }}
            />
          ) : (
            <div className="text-gray-400 text-center">
              <Monitor className="h-12 w-12 mx-auto mb-3 opacity-50" />
              <p className="text-sm">Session replay not available</p>
              <p className="text-xs mt-1 opacity-60">
                Replay embedding requires PostHog sharing to be enabled
              </p>
            </div>
          )}
        </div>

        {/* Right: Issue details */}
        <div className="w-[420px] border-l bg-white overflow-y-auto">
          <div className="p-5 space-y-5">
            {/* Description */}
            <div>
              <h3 className="text-xs font-semibold uppercase text-gray-400 mb-2">
                Description
              </h3>
              <p className="text-sm text-gray-700 leading-relaxed">
                {issue.description || "No description available"}
              </p>
            </div>

            {/* Affected element */}
            {issue.affected_element && (
              <div>
                <h3 className="text-xs font-semibold uppercase text-gray-400 mb-2">
                  Affected Element
                </h3>
                <code className="text-xs bg-gray-100 px-2 py-1 rounded block overflow-x-auto">
                  {issue.affected_element}
                </code>
              </div>
            )}

            {/* Session info */}
            <div>
              <h3 className="text-xs font-semibold uppercase text-gray-400 mb-2">
                Session Info
              </h3>
              <div className="grid grid-cols-2 gap-2 text-sm">
                {meta.duration && (
                  <div className="flex items-center gap-1.5 text-gray-600">
                    <Clock className="h-3.5 w-3.5" />
                    {formatDuration(meta.duration)}
                  </div>
                )}
                {meta.person && (
                  <div className="flex items-center gap-1.5 text-gray-600">
                    <User className="h-3.5 w-3.5" />
                    <span className="truncate">{meta.person}</span>
                  </div>
                )}
                {meta.click_count != null && (
                  <div className="text-gray-600">
                    {meta.click_count} clicks
                  </div>
                )}
                {meta.keypress_count != null && (
                  <div className="text-gray-600">
                    {meta.keypress_count} keypresses
                  </div>
                )}
              </div>
            </div>

            {/* User journey */}
            {issue.user_journey && issue.user_journey.length > 0 && (
              <div>
                <h3 className="text-xs font-semibold uppercase text-gray-400 mb-2">
                  User Journey
                </h3>
                <UserJourney steps={issue.user_journey} />
              </div>
            )}

            {/* Technical details */}
            {issue.technical_details && (
              <div>
                <h3 className="text-xs font-semibold uppercase text-gray-400 mb-2">
                  Technical Details
                </h3>
                <TechnicalDetails details={issue.technical_details} />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
