"use client";

import Link from "next/link";
import { SeverityBadge } from "./SeverityBadge";
import { TypeBadge } from "./TypeBadge";
import { formatDate } from "@/lib/utils";
import { CheckCircle2, ExternalLink, Loader2, MessageSquare, Send } from "lucide-react";

interface Issue {
  id: string;
  type: string;
  severity: string;
  title: string;
  description?: string;
  status: string;
  created_at: string;
  session_id: string;
  affected_element?: string;
  linear_issue_id?: string;
}

export function IssueCard({
  issue,
  onSendToLinear,
  isSendingToLinear = false,
  onSendToSlack,
  isSendingToSlack = false,
}: {
  issue: Issue;
  onSendToLinear?: (issueId: string) => void;
  isSendingToLinear?: boolean;
  onSendToSlack?: (issueId: string) => void;
  isSendingToSlack?: boolean;
}) {
  const isSentToLinear = !!issue.linear_issue_id;

  return (
    <Link
      href={`/dashboard/issues/${issue.id}`}
      className="block border rounded-lg p-4 hover:border-gray-300 hover:shadow-sm transition-all bg-white"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1.5">
            <TypeBadge type={issue.type} />
            <SeverityBadge severity={issue.severity} />
            {issue.status === "resolved" && (
              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-green-100 text-green-700">
                Resolved
              </span>
            )}
          </div>
          <h3 className="font-medium text-sm text-gray-900 truncate">
            {issue.title}
          </h3>
          {issue.description && (
            <p className="text-xs text-gray-500 mt-1 line-clamp-2">
              {issue.description}
            </p>
          )}
          <div className="flex items-center gap-3 mt-2 text-xs text-gray-400">
            <span>{formatDate(issue.created_at)}</span>
            {issue.affected_element && (
              <span className="truncate max-w-[200px] font-mono">
                {issue.affected_element}
              </span>
            )}
          </div>
        </div>
        <div className="flex flex-col items-end gap-2 shrink-0 mt-1">
          {onSendToSlack && (
            <button
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                if (!isSendingToSlack) {
                  onSendToSlack(issue.id);
                }
              }}
              disabled={isSendingToSlack}
              className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSendingToSlack ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <MessageSquare className="h-3 w-3" />
              )}
              Slack
            </button>
          )}
          {onSendToLinear && (
            <button
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                if (!isSendingToLinear && !isSentToLinear) {
                  onSendToLinear(issue.id);
                }
              }}
              disabled={isSendingToLinear || isSentToLinear}
              className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSendingToLinear ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : isSentToLinear ? (
                <CheckCircle2 className="h-3 w-3 text-green-600" />
              ) : (
                <Send className="h-3 w-3" />
              )}
              {isSentToLinear ? "Sent" : "Linear"}
            </button>
          )}
          <ExternalLink className="h-4 w-4 text-gray-300" />
        </div>
      </div>
    </Link>
  );
}
