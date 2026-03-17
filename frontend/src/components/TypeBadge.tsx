import { cn } from "@/lib/utils";

export function TypeBadge({ type }: { type: string }) {
  const label = type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-[6px] border border-dark-900/10 bg-white text-dark-900 text-[10px] font-mono font-bold uppercase tracking-wider whitespace-nowrap shadow-sm"
      )}
    >
      {label}
    </span>
  );
}
