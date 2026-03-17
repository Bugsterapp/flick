"use client";

const SOURCE_LABELS: Record<string, string> = {
  "heuristic:content_overflow": "Content Overflow",
  "heuristic:data_transformation": "Data Transform",
  "heuristic:scroll_position": "Scroll Position",
  "heuristic:redirect_routing": "Redirect / Routing",
  "heuristic:payload_bloat": "Payload Bloat",
  "heuristic:waterfall_delay": "Waterfall Delay",
  "heuristic:asset_loading": "Asset Loading",
  llm_analyzer: "LLM Analyzer",
};

export function formatSourceLabel(source: string | null | undefined): string {
  if (!source) return "Unknown";
  return SOURCE_LABELS[source] ?? source;
}

export function SourceBadge({ source }: { source: string | null | undefined }) {
  const isLLM = source === "llm_analyzer";

  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-lg text-[10px] font-medium tracking-wide uppercase ${
        isLLM
          ? "bg-purple-100 text-purple-700"
          : "bg-cyan-100 text-cyan-700"
      }`}
    >
      {formatSourceLabel(source)}
    </span>
  );
}
