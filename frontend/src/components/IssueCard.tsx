"use client";

import Link from "next/link";
import { SeverityBadge } from "./SeverityBadge";
import { TypeBadge } from "./TypeBadge";
import { formatDate } from "@/lib/utils";
import { CheckCircle2, MessageSquare, Send, Trash2, Loader2, MousePointerClick, AlertTriangle, MonitorX, Hourglass, NavigationOff, Ban, Frown } from "lucide-react";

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

function getTypeIcon(type: string) {
  const props = { className: "w-4 h-4 text-bugster-dark" };
  switch (type) {
    case "rage_click": return <MousePointerClick {...props} />;
    case "dead_click": return <MonitorX {...props} />;
    case "error_state": return <AlertTriangle {...props} />;
    case "slow_page": return <Hourglass {...props} />;
    case "navigation_confusion": return <NavigationOff {...props} />;
    case "broken_element": return <Ban {...props} />;
    case "api_failure": return <Frown {...props} />;
    default: return <AlertTriangle {...props} />;
  }
}

export function IssueCard({
  issue,
  onSendToLinear,
  isSendingToLinear = false,
  onSendToSlack,
  isSendingToSlack = false,
  onDelete,
  isDeleting = false,
}: {
  issue: Issue;
  onSendToLinear?: (issueId: string) => void;
  isSendingToLinear?: boolean;
  onSendToSlack?: (issueId: string) => void;
  isSendingToSlack?: boolean;
  onDelete?: (issueId: string) => void;
  isDeleting?: boolean;
}) {
  const isSentToLinear = !!issue.linear_issue_id;

  return (
    <Link
      href={`/dashboard/issues/${issue.id}`}
      className="group grid grid-cols-[1fr_200px_150px_auto] gap-4 p-4 items-center hover:bg-bugster-yellow/10 transition-colors"
    >
      {/* 1. Icon & Details */}
      <div className="flex items-start gap-3 min-w-0">
        <div className="mt-0.5 shrink-0 flex items-center justify-center w-8 h-8 rounded border border-bugster-dark bg-[#FFF] shadow-sm">
          {getTypeIcon(issue.type)}
        </div>
        <div className="min-w-0">
          <h3 className="font-semibold text-sm text-bugster-dark truncate">
            {issue.title}
          </h3>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-xs text-gray-500 font-mono truncate max-w-[300px]">
              {issue.affected_element || issue.description || "No description"}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Tags */}
      <div className="flex items-center gap-2 flex-wrap">
        <TypeBadge type={issue.type} />
        <SeverityBadge severity={issue.severity} />
        {issue.status === "resolved" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark bg-green-200 text-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider">
            Resolved
          </span>
        )}
      </div>

      {/* 3. Last Seen */}
      <div className="text-xs text-gray-500 font-mono text-right truncate">
        {formatDate(issue.created_at)}
      </div>

      {/* 4. Actions */}
      <div className="flex items-center justify-end gap-1.5 opacity-0 group-hover:opacity-100 transition-opacity w-[100px]">
        {onSendToSlack && (
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!isSendingToSlack) onSendToSlack(issue.id);
            }}
            disabled={isSendingToSlack}
            title="Send to Slack"
            className="p-1.5 rounded hover:bg-[#FFF] border border-transparent hover:border-bugster-dark text-bugster-dark transition-all disabled:opacity-50"
          >
            {isSendingToSlack ? <Loader2 className="w-4 h-4 animate-spin" /> : <MessageSquare className="w-4 h-4" />}
          </button>
        )}
        {onSendToLinear && (
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!isSendingToLinear && !isSentToLinear) onSendToLinear(issue.id);
            }}
            disabled={isSendingToLinear || isSentToLinear}
            title="Send to Linear"
            className={`p-1.5 rounded border transition-all disabled:opacity-50 ${isSentToLinear ? 'bg-green-100 border-green-300 text-green-700' : 'hover:bg-[#FFF] border-transparent hover:border-bugster-dark text-bugster-dark'}`}
          >
            {isSendingToLinear ? <Loader2 className="w-4 h-4 animate-spin" /> : isSentToLinear ? <CheckCircle2 className="w-4 h-4" /> : <Send className="w-4 h-4" />}
          </button>
        )}
        {onDelete && (
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!isDeleting) onDelete(issue.id);
            }}
            disabled={isDeleting}
            title="Delete Issue"
            className="p-1.5 rounded hover:bg-[#FFF] border border-transparent hover:border-bugster-dark text-bugster-red transition-all disabled:opacity-50"
          >
            {isDeleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
          </button>
        )}
      </div>
    </Link>
  );
}
