"use client";

import { useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  AlertTriangle,
  Wifi,
  ExternalLink,
  Search,
  Globe,
  Code,
  Timer,
} from "lucide-react";

interface Evidence {
  dom_node_id?: number;
  url?: string;
  text_content?: string;
  network_request?: Record<string, unknown>;
  screenshot_hint?: { from_ts: number; to_ts: number };
}

interface Details {
  source?: string;
  signal?: string;
  evidence?: Evidence;
  console_errors?: string | string[];
  network_errors?: string | { url?: string; status?: number; method?: string }[];
  network_failures?: string | string[];
  [key: string]: unknown;
}

function toStringArray(value: unknown): string[] {
  if (Array.isArray(value)) return value.map(String);
  if (typeof value === "string") {
    return value
      .split("\n")
      .map((l) => l.replace(/^- /, "").trim())
      .filter((l) => l && l !== "None");
  }
  return [];
}

const NETWORK_FIELD_LABELS: Record<string, string> = {
  url: "URL",
  method: "Method",
  status: "Status",
  response_size: "Response Size",
  request_size: "Request Size",
  duration_ms: "Duration",
  chain_length: "Chain Length",
  total_ms: "Total Time",
  domain: "Domain",
};

function formatFieldValue(key: string, value: unknown): string {
  if (value == null) return "—";
  if (key === "response_size" || key === "request_size") {
    const bytes = Number(value);
    if (bytes >= 1_048_576) return `${(bytes / 1_048_576).toFixed(1)} MB`;
    if (bytes >= 1_024) return `${(bytes / 1_024).toFixed(0)} KB`;
    return `${bytes} B`;
  }
  if (key === "duration_ms" || key === "total_ms") {
    const ms = Number(value);
    if (ms >= 1_000) return `${(ms / 1_000).toFixed(2)}s`;
    return `${Math.round(ms)}ms`;
  }
  return String(value);
}

function Section({
  title,
  icon,
  count,
  showCount = true,
  defaultOpen = false,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  count: number;
  showCount?: boolean;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  if (count === 0) return null;
  return (
    <div className="border border-dark-900/10 rounded-[12px] overflow-hidden">
      <button
        onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between px-3 py-2.5 bg-[#FAFAFA] hover:bg-gray-100 text-sm transition-colors"
      >
        <div className="flex items-center gap-2 text-dark-900">
          {icon}
          <span className="font-bold font-sans">{title}</span>
          {showCount && <span className="text-xs text-dark-600 font-mono">({count})</span>}
        </div>
        {open ? (
          <ChevronDown className="h-4 w-4 text-dark-600" />
        ) : (
          <ChevronRight className="h-4 w-4 text-dark-600" />
        )}
      </button>
      {open && <div className="p-3 space-y-2 max-h-64 overflow-y-auto bg-white border-t border-dark-900/10">{children}</div>}
    </div>
  );
}

function SourceBadge({ source }: { source: string }) {
  const isHeuristic = source === "heuristic";
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full ${
        isHeuristic
          ? "bg-blue-50 text-blue-700 border border-blue-200"
          : "bg-purple-50 text-purple-700 border border-purple-200"
      }`}
    >
      {isHeuristic ? (
        <Search className="h-3 w-3" />
      ) : (
        <span className="text-[10px]">AI</span>
      )}
      {isHeuristic ? "Heuristic" : "AI Analysis"}
    </span>
  );
}

interface ChainItem {
  url: string;
  duration_ms: number;
}

function EvidenceSection({
  evidence,
  replayUrl,
}: {
  evidence: Evidence;
  replayUrl?: string;
}) {
  const networkReq = evidence.network_request;
  const chain = (networkReq?.chain ?? []) as ChainItem[];
  const scalarFields = networkReq
    ? Object.entries(networkReq).filter(
        ([key, v]) => v != null && key !== "chain" && !Array.isArray(v),
      )
    : [];

  const hasUrl = !!evidence.url;
  const hasNetwork = scalarFields.length > 0 || chain.length > 0;
  const hasText = !!evidence.text_content;
  const hasScreenshot = !!evidence.screenshot_hint;
  const hasAnything = hasUrl || hasNetwork || hasText || hasScreenshot;

  return (
    <Section
      title="Evidence"
      icon={<Search className="h-3.5 w-3.5 text-blue-500" />}
      count={hasAnything ? 1 : 0}
      showCount={false}
      defaultOpen
    >
      {hasUrl && !chain.length && (
        <div className="text-xs">
          <div className="flex items-center gap-1.5 text-dark-600/70 mb-1">
            <Globe className="h-3 w-3" />
            <span className="font-medium">URL</span>
          </div>
          <p className="bg-[#FAFAFA] text-gray-800 p-2 rounded-lg break-all font-mono border border-dark-900/5">
            {evidence.url}
          </p>
        </div>
      )}

      {hasNetwork && (
        <div className="text-xs">
          <div className="flex items-center gap-1.5 text-dark-600/70 mb-2">
            <Wifi className="h-3 w-3" />
            <span className="font-medium">Network Request</span>
          </div>
          
          {chain.length > 0 && (
            <div className="mb-3 space-y-1">
              {chain.map((item, idx) => (
                <div
                  key={idx}
                  className="bg-[#FAFAFA] border border-dark-900/5 rounded-lg p-2 flex items-start justify-between gap-3"
                >
                  <div className="flex items-start gap-2 min-w-0">
                    <span className="text-dark-600/50 font-mono shrink-0 mt-0.5">
                      {idx + 1}.
                    </span>
                    <span className="font-mono text-gray-800 break-all text-[11px] leading-relaxed">
                      {item.url}
                    </span>
                  </div>
                  <span className="font-mono font-medium text-dark-600 shrink-0 mt-0.5">
                    {formatFieldValue("duration_ms", item.duration_ms)}
                  </span>
                </div>
              ))}
            </div>
          )}

          {scalarFields.length > 0 && (
            <div className="bg-[#FAFAFA] border border-dark-900/5 rounded-lg p-2 grid grid-cols-2 gap-x-4 gap-y-1.5">
              {scalarFields.map(([key, val]) => (
                <div key={key} className="flex justify-between items-center py-0.5">
                  <span className="text-dark-600/70">
                    {NETWORK_FIELD_LABELS[key] || key}
                  </span>
                  <span className="font-medium text-gray-800 font-mono text-right">
                    {formatFieldValue(key, val)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {hasText && (
        <div className="text-xs">
          <div className="flex items-center gap-1.5 text-dark-600/70 mb-1">
            <Code className="h-3 w-3" />
            <span className="font-medium">DOM Content</span>
          </div>
          <pre className="bg-amber-50 text-amber-900 p-2 rounded-lg overflow-x-auto whitespace-pre-wrap break-all font-mono">
            {evidence.text_content}
          </pre>
        </div>
      )}

      {hasScreenshot && replayUrl && (
        <a
          href={replayUrl}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 text-xs text-blue-600 hover:text-blue-800 hover:underline mt-1"
        >
          <ExternalLink className="h-3 w-3" />
          Jump to this moment in replay
        </a>
      )}
    </Section>
  );
}

export function TechnicalDetails({
  details,
  replayUrl,
}: {
  details: Details;
  replayUrl?: string;
}) {
  const source = typeof details.source === "string" ? details.source : undefined;
  const evidence = details.evidence as Evidence | undefined;

  const consoleErrors = toStringArray(details.console_errors);
  const networkFailures = toStringArray(
    details.network_failures ?? details.network_errors,
  );

  return (
    <div className="space-y-3">
      {source && (
        <div className="flex items-center gap-2 flex-wrap">
          <SourceBadge source={source} />
          {details.signal ? (
            <span className="text-xs text-dark-600/50 font-mono">
              {String(details.signal)}
            </span>
          ) : null}
          {details.replay_timestamp ? (
            <span className="inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full bg-amber-50 text-amber-700 border border-amber-200">
              <Timer className="h-3 w-3" />
              {String(details.replay_timestamp)}
            </span>
          ) : null}
        </div>
      )}

      {evidence && (
        <EvidenceSection evidence={evidence} replayUrl={replayUrl} />
      )}

      <Section
        title="Console Errors"
        icon={<AlertTriangle className="h-4 w-4 text-red-500" />}
        count={consoleErrors.length}
      >
        {consoleErrors.map((err, i) => (
          <pre
            key={i}
            className="text-[11px] font-mono bg-red-50 text-red-700 p-3 rounded-[8px] border border-red-100 overflow-x-auto whitespace-pre-wrap break-all leading-relaxed"
          >
            {err}
          </pre>
        ))}
      </Section>

      <Section
        title="Network Failures"
        icon={<Wifi className="h-4 w-4 text-orange-500" />}
        count={networkFailures.length}
      >
        {networkFailures.map((line, i) => (
          <pre
            key={i}
            className="text-[11px] font-mono bg-orange-50 text-orange-700 p-3 rounded-[8px] border border-orange-100 overflow-x-auto whitespace-pre-wrap break-all leading-relaxed"
          >
            {line}
          </pre>
        ))}
      </Section>

      {details.performance && Object.keys(details.performance as Record<string, unknown>).length > 0 ? (
        <Section
          title="Performance Metrics"
          icon={<span className="text-xs">⚡</span>}
          count={Object.keys(details.performance as Record<string, unknown>).length}
        >
          <div className="grid grid-cols-2 gap-3">
            {Object.entries(details.performance as Record<string, unknown>).map(([key, val]) => (
              <div key={key} className="text-sm font-sans flex flex-col gap-0.5 p-2 bg-[#FAFAFA] border border-dark-900/5 rounded-[8px]">
                <span className="text-dark-600 text-xs">{key}</span>{" "}
                <span className="font-bold text-dark-900">{String(val)}</span>
              </div>
            ))}
          </div>
        </Section>
      ) : null}
    </div>
  );
}
