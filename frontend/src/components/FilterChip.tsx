"use client";

import { X } from "lucide-react";

const COLOR_MAP: Record<string, string> = {
  critical: "bg-red-50 border-red-200 text-red-700",
  high: "bg-orange-50 border-orange-200 text-orange-700",
  medium: "bg-yellow-50 border-yellow-200 text-yellow-700",
  low: "bg-blue-50 border-blue-200 text-blue-700",
};

export function FilterChip({
  label,
  value,
  onRemove,
  colorKey,
}: {
  label: string;
  value: string;
  onRemove: () => void;
  colorKey?: string;
}) {
  const colorClass =
    (colorKey && COLOR_MAP[colorKey]) ||
    "bg-vanilla-100 border-dark-900/10 text-dark-900";

  return (
    <span
      className={`inline-flex items-center gap-1.5 pl-2.5 pr-1.5 py-1 rounded-lg border text-xs font-medium transition-colors ${colorClass}`}
    >
      <span className="opacity-60">{label}</span>
      <span className="font-semibold">{value}</span>
      <button
        onClick={onRemove}
        className="ml-0.5 p-0.5 rounded hover:bg-black/5 transition-colors"
      >
        <X className="h-3 w-3" />
      </button>
    </span>
  );
}
