"use client";

import Link from "next/link";
import { Layers, Users } from "lucide-react";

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
  open: { label: "Open", color: "text-sky-700 bg-sky-100" },
  resolved: { label: "Resolved", color: "text-green-700 bg-green-100" },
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

export function classifyIssue(group: { status?: string; feedback?: string }): "open" | "resolved" {
  if (group.status === "resolved" || group.feedback === "false_positive" || group.feedback === "not_relevant") return "resolved";
  return "open";
}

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

export function IssueTableRow({ group }: { group: any }) {
  const status = classifyIssue(group);
  const cfg = STATUS_CONFIG[status];
  const userCount = group.affected_users?.length ?? 0;
  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className="group grid grid-cols-[auto_1fr_80px_60px_auto_100px] gap-4 items-center px-4 py-3 hover:bg-[#FAFAFA] transition-colors"
    >
      <div title={SEVERITY_LABELS[group.severity] || group.severity} className={`w-2 h-2 rounded-full shrink-0 ${SEVERITY_COLORS[group.severity] || "bg-gray-400"}`} />
      <h3 className="text-sm font-medium text-dark-900 truncate">{group.title}</h3>
      <span className="text-[11px] font-mono text-dark-600/50 text-center">
        {group.session_count} sess.
      </span>
      <span className="text-[11px] font-mono text-dark-600/50 text-center inline-flex items-center justify-center gap-1">
        <Users className="h-3 w-3" />
        {userCount}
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
