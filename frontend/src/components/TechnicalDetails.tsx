"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, AlertTriangle, Wifi } from "lucide-react";

interface Details {
  console_errors?: string | string[];
  network_errors?: string | { url?: string; status?: number; method?: string }[];
  network_failures?: string | string[];
  performance?: Record<string, any>;
  [key: string]: any;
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

function Section({
  title,
  icon,
  count,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  count: number;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  if (count === 0) return null;
  return (
    <div className="border border-dark-900/10 rounded-[12px] overflow-hidden">
      <button
        onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between px-3 py-2.5 bg-vanilla-100 hover:bg-vanilla-200 text-sm transition-colors"
      >
        <div className="flex items-center gap-2 text-dark-900">
          {icon}
          <span className="font-bold font-sans">{title}</span>
          <span className="text-xs text-dark-600 font-mono">({count})</span>
        </div>
        {open ? (
          <ChevronDown className="h-4 w-4 text-dark-600" />
        ) : (
          <ChevronRight className="h-4 w-4 text-dark-600" />
        )}
      </button>
      {open && <div className="p-3 space-y-2 max-h-48 overflow-y-auto bg-white border-t border-dark-900/10">{children}</div>}
    </div>
  );
}

export function TechnicalDetails({ details }: { details: Details }) {
  const consoleErrors = toStringArray(details.console_errors);
  const networkFailures = toStringArray(
    details.network_failures ?? details.network_errors,
  );

  return (
    <div className="space-y-3">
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

      {details.performance && Object.keys(details.performance).length > 0 && (
        <Section
          title="Performance Metrics"
          icon={<span className="text-xs">⚡</span>}
          count={Object.keys(details.performance).length}
        >
          <div className="grid grid-cols-2 gap-3">
            {Object.entries(details.performance).map(([key, val]) => (
              <div key={key} className="text-sm font-sans flex flex-col gap-0.5 p-2 bg-vanilla-100 rounded-[8px]">
                <span className="text-dark-600 text-xs">{key}</span>{" "}
                <span className="font-bold text-dark-900">{String(val)}</span>
              </div>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
