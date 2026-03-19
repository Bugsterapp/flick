"use client";

import Link from "next/link";
import { Users } from "lucide-react";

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

export function IssueTableRow({ group }: { group: any }) {
  const userCount = group.affected_users?.length ?? 0;
  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className="group grid grid-cols-[auto_1fr_80px_60px_100px] gap-4 items-center px-4 py-3 hover:bg-[#FAFAFA] transition-colors"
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
      <span className="text-xs font-mono text-dark-600/40 text-right">
        {timeAgo(group.last_seen)}
      </span>
    </Link>
  );
}
