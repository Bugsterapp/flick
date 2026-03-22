import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  critical: { bg: "bg-red-50 border-red-200", text: "text-red-700", label: "Critical" },
  warning: { bg: "bg-amber-50 border-amber-200", text: "text-amber-700", label: "Warning" },
  info: { bg: "bg-blue-50 border-blue-200", text: "text-blue-700", label: "Info" },
};

export function SeverityBadge({ severity }: { severity: string }) {
  const c = config[severity] || config.warning;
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
