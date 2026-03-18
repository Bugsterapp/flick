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

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-red-500",
  high: "bg-orange-500",
  medium: "bg-yellow-400",
  low: "bg-gray-400",
  improvement: "bg-sky-400",
};

const SEVERITY_LABELS: Record<string, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  improvement: "Improvement",
};

const STATUS_CONFIG: Record<string, { label: string; color: string }> = {
  new: { label: "New", color: "text-dark-600 bg-gray-100" },
  open: { label: "In Progress", color: "text-sky-700 bg-sky-100" },
  closed: { label: "Closed", color: "text-green-700 bg-green-100" },
};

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

export function classifyIssue(group: { status?: string; feedback?: string }): "new" | "open" | "closed" {
  if (group.status === "resolved" || group.feedback === "false_positive" || group.feedback === "not_relevant") return "closed";
  if (group.status === "accepted") return "open";
  return "new";
}

/** Compact card for simplified (non-admin) board view */
export function IssueGroupCardCompact({ group }: { group: any }) {
  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className="block group/card bg-white border border-dark-900/10 rounded-xl p-4 hover:border-dark-900/20 hover:shadow-sm transition-all duration-200"
    >
      <div className="flex items-start gap-3 mb-3">
        <div title={SEVERITY_LABELS[group.severity] || group.severity} className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${SEVERITY_COLORS[group.severity] || "bg-gray-400"}`} />
        <h3 className="font-semibold text-sm text-dark-900 leading-snug line-clamp-2">
          {group.title}
        </h3>
      </div>
      {group.description && (
        <p className="text-xs text-dark-600/70 line-clamp-2 mb-4 leading-relaxed">
          {group.description}
        </p>
      )}
      <div className="flex items-center justify-between text-[11px] font-mono font-medium">
        <div className="flex items-center gap-2 text-dark-600/50">
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-vanilla-100 border border-dark-900/5">
            <Layers className="h-3 w-3" />
            {group.session_count} session{group.session_count !== 1 ? "s" : ""}
          </span>
        </div>
        <span className="text-dark-600/40">
          {timeAgo(group.last_seen)}
        </span>
      </div>
    </Link>
  );
}

/** Table row for simplified (non-admin) list view */
export function IssueTableRow({ group }: { group: any }) {
  const status = classifyIssue(group);
  const cfg = STATUS_CONFIG[status];
  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className="group grid grid-cols-[auto_1fr_80px_auto_100px] gap-4 items-center px-4 py-3 hover:bg-[#FAFAFA] transition-colors"
    >
      <div title={SEVERITY_LABELS[group.severity] || group.severity} className={`w-2 h-2 rounded-full shrink-0 ${SEVERITY_COLORS[group.severity] || "bg-gray-400"}`} />
      <h3 className="text-sm font-medium text-dark-900 truncate">{group.title}</h3>
      <span className="text-[11px] font-mono text-dark-600/50 text-center">
        {group.session_count} sess.
      </span>
      <span className={`text-[10px] font-mono font-medium px-2 py-0.5 rounded-md uppercase tracking-wider whitespace-nowrap ${cfg.color}`}>
        {cfg.label}
      </span>
      <span className="text-xs font-mono text-dark-600/40 text-right">
        {timeAgo(group.last_seen)}
      </span>
    </Link>
  );
}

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
  const props = { className: "w-4 h-4 text-dark-900" };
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
      className="group grid grid-cols-[1fr_240px_150px_auto] gap-4 p-4 items-center hover:bg-[#FAFAFA] transition-colors"
    >
      {/* 1. Icon & Details */}
      <div className="flex items-start gap-3 min-w-0">
        <div className="mt-0.5 shrink-0 flex items-center justify-center w-8 h-8 rounded-[8px] border border-dark-900/10 bg-white shadow-sm">
          {getTypeIcon(group.type)}
        </div>
        <div className="min-w-0">
          <h3 className="font-semibold text-sm text-dark-900 truncate">
            {group.title}
          </h3>
          <div className="flex items-center gap-2 mt-1">
            <span className="text-xs text-dark-600/70 font-sans truncate max-w-[300px]">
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
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] border border-sky-200 bg-sky-50 text-sky-700 text-[10px] font-mono font-bold">
            <Layers className="w-3 h-3" />
            {group.session_count}
          </span>
        )}
        {group.affected_users && group.affected_users.length > 1 && (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] border border-purple-200 bg-purple-50 text-purple-700 text-[10px] font-mono font-bold">
            <Users className="w-3 h-3" />
            {group.affected_users.length}
          </span>
        )}
        {group.occurrence_count > 1 && (
          <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] border border-dark-900/10 bg-[#FAFAFA] text-dark-600 text-[10px] font-mono font-bold">
            {group.occurrence_count}x
          </span>
        )}
        {group.status === "resolved" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-[6px] border border-green-200 bg-green-50 text-green-700 text-[10px] font-mono font-bold uppercase tracking-wider">
            Resolved
          </span>
        )}
        {group.feedback === "false_positive" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-orange-300 bg-orange-100 text-orange-800 text-[10px] font-mono font-medium uppercase tracking-wider">
            False Positive
          </span>
        )}
        {group.feedback === "not_relevant" && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-dark-900/10 bg-gray-100 text-dark-600 text-[10px] font-mono font-medium uppercase tracking-wider">
            Not Relevant
          </span>
        )}
      </div>

      {/* 3. Last Seen */}
      <div className="text-xs text-dark-600/70 font-mono text-right truncate">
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
            className="p-1.5 rounded-lg hover:bg-white border border-transparent hover:border-dark-900/10 text-dark-900 transition-all disabled:opacity-50"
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
            className={`p-1.5 rounded-lg border transition-all disabled:opacity-50 ${isSentToLinear ? 'bg-green-100 border-green-300 text-green-700' : 'hover:bg-white border-transparent hover:border-dark-900/10 text-dark-900'}`}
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
            className="p-1.5 rounded-lg hover:bg-white border border-transparent hover:border-dark-900/10 text-red-500 transition-all disabled:opacity-50"
          >
            {isDeleting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Trash2 className="w-4 h-4" />}
          </button>
        )}
      </div>
    </Link>
  );
}
