import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  critical: { bg: "bg-red-50 border-red-200", text: "text-red-700", label: "Critical" },
  high: { bg: "bg-orange-50 border-orange-200", text: "text-orange-700", label: "High" },
  medium: { bg: "bg-vanilla-200 border-dark-900/10", text: "text-dark-600", label: "Medium" },
  low: { bg: "bg-vanilla-100 border-dark-900/10", text: "text-dark-600", label: "Low" },
  improvement: { bg: "bg-slate-100 border-slate-300", text: "text-slate-700", label: "Improvement" },
};

export function SeverityBadge({ severity }: { severity: string }) {
  const c = config[severity] || config.medium;
  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-[6px] border text-[10px] font-mono font-bold uppercase tracking-wider whitespace-nowrap",
        c.bg,
        c.text
      )}
    >
      {c.label}
    </span>
  );
}
