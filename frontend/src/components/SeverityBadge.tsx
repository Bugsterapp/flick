import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  critical: { bg: "bg-red-100", text: "text-red-700", label: "Critical" },
  high: { bg: "bg-orange-100", text: "text-orange-700", label: "High" },
  medium: { bg: "bg-yellow-100", text: "text-yellow-700", label: "Medium" },
  low: { bg: "bg-blue-100", text: "text-blue-700", label: "Low" },
};

export function SeverityBadge({ severity }: { severity: string }) {
  const c = config[severity] || config.medium;
  return (
    <span
      className={cn(
        "inline-flex items-center px-2 py-0.5 rounded text-xs font-medium",
        c.bg,
        c.text
      )}
    >
      {c.label}
    </span>
  );
}
