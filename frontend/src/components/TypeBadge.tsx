import { cn } from "@/lib/utils";

const config: Record<string, { bg: string; text: string; label: string }> = {
  rage_click: { bg: "bg-bugster-red", text: "text-bugster-dark", label: "Rage Click" },
  dead_click: {
    bg: "bg-orange-300",
    text: "text-bugster-dark",
    label: "Dead Click",
  },
  error_state: {
    bg: "bg-bugster-pink",
    text: "text-bugster-dark",
    label: "Error State",
  },
  slow_page: {
    bg: "bg-bugster-yellow",
    text: "text-bugster-dark",
    label: "Slow Page",
  },
  form_abandonment: {
    bg: "bg-bugster-purple",
    text: "text-bugster-dark",
    label: "Form Abandonment",
  },
  navigation_confusion: {
    bg: "bg-bugster-blue text-white", // exception to dark text if we want, but let's stick to dark border, so maybe a lighter blue
    text: "text-bugster-dark",
    label: "Navigation Confusion",
  },
  broken_element: {
    bg: "bg-bugster-pink",
    text: "text-bugster-dark",
    label: "Broken Element",
  },
  api_failure: {
    bg: "bg-gray-200",
    text: "text-bugster-dark",
    label: "API Failure",
  },
};

export function TypeBadge({ type }: { type: string }) {
  const c = config[type] || {
    bg: "bg-gray-200",
    text: "text-bugster-dark",
    label: type.replace(/_/g, " "),
  };
  
  // Clean up bg for navigation_confusion
  const bgClass = type === 'navigation_confusion' ? 'bg-[#99C2FF]' : c.bg;

  return (
    <span
      className={cn(
        "inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider whitespace-nowrap",
        bgClass,
        c.text
      )}
    >
      {c.label}
    </span>
  );
}
