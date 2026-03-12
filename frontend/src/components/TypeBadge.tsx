import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  rage_click: { bg: "bg-red-50", text: "text-red-600", label: "Rage Click" },
  dead_click: {
    bg: "bg-orange-50",
    text: "text-orange-600",
    label: "Dead Click",
  },
  error_state: {
    bg: "bg-rose-50",
    text: "text-rose-600",
    label: "Error State",
  },
  slow_page: {
    bg: "bg-amber-50",
    text: "text-amber-600",
    label: "Slow Page",
  },
  form_abandonment: {
    bg: "bg-purple-50",
    text: "text-purple-600",
    label: "Form Abandonment",
  },
  navigation_confusion: {
    bg: "bg-indigo-50",
    text: "text-indigo-600",
    label: "Navigation Confusion",
  },
  broken_element: {
    bg: "bg-pink-50",
    text: "text-pink-600",
    label: "Broken Element",
  },
  api_failure: {
    bg: "bg-slate-100",
    text: "text-slate-600",
    label: "API Failure",
  },
};

export function TypeBadge({ type }: { type: string }) {
  const c = config[type] || {
    bg: "bg-gray-50",
    text: "text-gray-600",
    label: type.replace(/_/g, " "),
  };
  return (
    <span
      className={cn(
        "inline-flex items-center px-2 py-0.5 rounded text-xs font-medium capitalize",
        c.bg,
        c.text
      )}
    >
      {c.label}
    </span>
  );
}
