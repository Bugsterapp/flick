import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  critical: { bg: "bg-bugster-red", text: "text-bugster-dark", label: "Critical" },
  high: { bg: "bg-orange-300", text: "text-bugster-dark", label: "High" },
  medium: { bg: "bg-bugster-yellow", text: "text-bugster-dark", label: "Medium" },
  low: { bg: "bg-gray-200", text: "text-bugster-dark", label: "Low" },
};

export function SeverityBadge({ severity }: { severity: string }) {
  const c = config[severity] || config.medium;
  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider whitespace-nowrap",
        c.bg,
        c.text
      )}
    >
      {c.label}
    </span>
  );
}
