"use client";

import Link from "next/link";
import { ChevronRight } from "lucide-react";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-red-500",
  warning: "bg-amber-400",
  info: "bg-blue-400",
};

const SEVERITY_LABELS: Record<string, string> = {
  critical: "Critical",
  warning: "Warning",
  info: "Info",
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

export function IssueTableRow({
  group,
  selectable,
  isSelected,
  onToggle,
}: {
  group: any;
  selectable?: boolean;
  isSelected?: boolean;
  onToggle?: (id: string) => void;
}) {
  const userCount = group.affected_users?.length ?? 0;
  const isHighImpact = group.session_count > 1;

  const gridCols = selectable
    ? "grid-cols-[32px_auto_1fr_80px_80px_80px_80px_24px]"
    : "grid-cols-[auto_1fr_80px_80px_80px_80px_24px]";

  const content = (
    <>
      {selectable && (
        <div className="flex items-center justify-center" onClick={(e) => e.stopPropagation()}>
          <input
            type="checkbox"
            checked={isSelected}
            onChange={() => onToggle?.(group.id)}
            className="h-4 w-4 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer"
          />
        </div>
      )}
      <div title={SEVERITY_LABELS[group.severity] || group.severity} className={`w-2 h-2 rounded-full shrink-0 ${SEVERITY_COLORS[group.severity] || "bg-gray-400"}`} />
      <div className="min-w-0 flex flex-col">
        <h3 className={`text-sm text-dark-900 transition-colors truncate ${isHighImpact ? "font-semibold" : "font-medium"}`}>
          {group.title}
        </h3>
        <span className="text-[11px] text-dark-600/70 font-mono truncate mt-0.5">
          {group.affected_element || group.description || "No preview available"}
        </span>
      </div>
      <span className="text-[11px] font-mono text-dark-900 text-center">
        {group.session_count}
      </span>
      <span className="text-[11px] font-mono text-dark-900 text-center">
        {userCount}
      </span>
      <span className="text-xs font-mono text-dark-600/50 text-center">
        {timeAgo(group.first_seen)}
      </span>
      <span className="text-xs font-mono text-dark-600/50 text-right">
        {timeAgo(group.last_seen)}
      </span>
      <div className="flex justify-end opacity-0 group-hover:opacity-100 transition-opacity">
        <ChevronRight className="h-4 w-4 text-dark-400" />
      </div>
    </>
  );

  if (selectable) {
    return (
      <div
        className={`group grid ${gridCols} gap-4 items-center px-4 py-3 hover:bg-vanilla-200/50 transition-colors cursor-pointer ${
          isSelected ? "bg-sky-50/50" : ""
        }`}
        onClick={() => onToggle?.(group.id)}
      >
        {content}
      </div>
    );
  }

  return (
    <Link
      href={`/dashboard/issues/${group.id}`}
      className={`group grid ${gridCols} gap-4 items-center px-4 py-3 hover:bg-vanilla-200/50 transition-colors`}
    >
      {content}
    </Link>
  );
}
