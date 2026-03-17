"use client";

import Link from "next/link";
import { SeverityBadge } from "./SeverityBadge";
import { TypeBadge } from "./TypeBadge";
import { formatDate } from "@/lib/utils";
import {
  CheckCircle2,
  MessageSquare,
  Send,
  Trash2,
  Loader2,
  MousePointerClick,
  AlertTriangle,
  MonitorX,
  Hourglass,
  NavigationOff,
  Ban,
  Frown,
  Layers,
  Users,
} from "lucide-react";

interface IssueGroup {
  id: string;
  type: string;
  severity: string;
  title: string;
  description?: string;
  status: string;
  last_seen: string;
  first_seen: string;
  occurrence_count: number;
  session_count: number;
  affected_users?: string[];
  affected_element?: string;
  linear_issue_id?: string;
  feedback?: string;
  feedback_note?: string;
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

export function IssueGroupCard({
  group,
  onSendToLinear,
  isSendingToLinear = false,
  onSendToSlack,
  isSendingToSlack = false,
  onDelete,
  isDeleting = false,
}: {
  group: IssueGroup;
  onSendToLinear?: (groupId: string) => void;
  isSendingToLinear?: boolean;
  onSendToSlack?: (groupId: string) => void;
  isSendingToSlack?: boolean;
  onDelete?: (groupId: string) => void;
  isDeleting?: boolean;
}) {
  const isSentToLinear = !!group.linear_issue_id;

  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className="group grid grid-cols-[1fr_240px_150px_auto] gap-4 p-4 items-center hover:bg-bugster-yellow/10 transition-colors"
    >
      {/* 1. Icon & Details */}
      <div className="flex items-start gap-3 min-w-0">
        <div className="mt-0.5 shrink-0 flex items-center justify-center w-8 h-8 rounded border border-bugster-dark bg-[#FFF] shadow-sm">
          {getTypeIcon(group.type)}
        </div>
        <div className="min-w-0">
          <h3 className="font-semibold text-sm text-bugster-dark truncate">
            {group.title}
          </h3>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-xs text-gray-500 font-mono truncate max-w-[300px]">
              {group.affected_element || group.description || "No description"}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Tags + Counts */}
      <div className="flex items-center gap-2 flex-wrap">
        <TypeBadge type={group.type} />
        <SeverityBadge severity={group.severity} />
        {group.session_count > 1 && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-bugster-dark bg-blue-50 text-bugster-dark text-[10px] font-mono font-medium">
            <Layers className="w-3 h-3" />
            {group.session_count}
          </span>
        )}
        {group.affected_users && group.affected_users.length > 1 && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-bugster-dark bg-purple-50 text-bugster-dark text-[10px] font-mono font-medium">
            <Users className="w-3 h-3" />
            {group.affected_users.length}
          </span>
        )}
        {group.occurrence_count > 1 && (
          <span className="inline-flex items-center px-2 py-0.5 rounded-full border border-gray-300 bg-gray-50 text-gray-600 text-[10px] font-mono font-medium">
            {group.occurrence_count}x
          </span>
        )}
        {group.status === "resolved" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark bg-green-200 text-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider">
            Resolved
          </span>
        )}
        {group.feedback === "false_positive" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-orange-300 bg-orange-100 text-orange-800 text-[10px] font-mono font-medium uppercase tracking-wider">
            False Positive
          </span>
        )}
        {group.feedback === "not_relevant" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-gray-300 bg-gray-100 text-gray-600 text-[10px] font-mono font-medium uppercase tracking-wider">
            Not Relevant
          </span>
        )}
      </div>

      {/* 3. Last Seen */}
      <div className="text-xs text-gray-500 font-mono text-right truncate">
        {formatDate(group.last_seen)}
      </div>

      {/* 4. Actions */}
      <div className="flex items-center justify-end gap-1.5 opacity-0 group-hover:opacity-100 transition-opacity w-[100px]">
        {onSendToSlack && (
          <button
            type="button"
            onClick={(e) => {
              e.preventDefault();
              e.stopPropagation();
              if (!isSendingToSlack) onSendToSlack(group.id);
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
              if (!isSendingToLinear && !isSentToLinear) onSendToLinear(group.id);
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
              if (!isDeleting) onDelete(group.id);
            }}
            disabled={isDeleting}
            title="Delete Issue Group"
            className="p-1.5 rounded hover:bg-[#FFF] border border-transparent hover:border-bugster-dark text-bugster-red transition-all disabled:opacity-50"
          >
            {isDeleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
          </button>
        )}
      </div>
    </Link>
  );
}
