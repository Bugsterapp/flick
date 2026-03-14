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
  const props = { className: "w-4 h-4 text-dark-600" };
  switch (type) {
    case "rage_click": return <MousePointerClick {...props} />;
    case "dead_click": return <MonitorX {...props} />;
    case "error_state": return <AlertTriangle {...props} className="w-4 h-4 text-red-500" />;
    case "slow_page": return <Hourglass {...props} />;
    case "navigation_confusion": return <NavigationOff {...props} />;
    case "broken_element": return <Ban {...props} />;
    case "api_failure": return <Frown {...props} className="w-4 h-4 text-red-500" />;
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
      className="group grid grid-cols-[1fr_200px_150px_auto] gap-4 p-4 items-center hover:bg-vanilla-200/50 transition-colors"
    >
      {/* 1. Icon & Details */}
      <div className="flex items-start gap-4 min-w-0">
        <div className="mt-0.5 shrink-0 flex items-center justify-center w-8 h-8 rounded-[8px] bg-vanilla-100 border border-dark-900/10">
          {getTypeIcon(issue.type)}
        </div>
        <div className="min-w-0">
          <h3 className="font-semibold text-sm text-dark-900 font-sans truncate">
            {issue.title}
          </h3>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-xs text-dark-600 font-mono truncate max-w-[300px]">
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
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-[6px] border border-green-200 bg-green-50 text-green-700 text-[10px] font-mono font-bold uppercase tracking-wider">
            Resolved
          </span>
        )}
      </div>

      {/* 3. Last Seen */}
      <div className="text-xs text-dark-600 font-mono text-right truncate">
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
            className="p-1.5 rounded-lg hover:bg-white border border-transparent hover:border-dark-900/20 text-dark-600 hover:text-dark-900 transition-all disabled:opacity-50"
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
            className={`p-1.5 rounded-lg border transition-all disabled:opacity-50 ${isSentToLinear ? 'bg-green-50 border-green-200 text-green-600' : 'hover:bg-white border-transparent hover:border-dark-900/20 text-dark-600 hover:text-dark-900'}`}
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
            className="p-1.5 rounded-lg hover:bg-red-50 border border-transparent hover:border-red-200 text-dark-400 hover:text-red-500 transition-all disabled:opacity-50"
          >
            {isDeleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
          </button>
        )}
      </div>
    </Link>
  );
}
