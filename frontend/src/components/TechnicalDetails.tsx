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
    <div className="border rounded-lg overflow-hidden">
      <button
        onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between px-3 py-2 bg-gray-50 hover:bg-gray-100 text-sm"
      >
        <div className="flex items-center gap-2 text-gray-700">
          {icon}
          <span className="font-medium">{title}</span>
          <span className="text-xs text-gray-400">({count})</span>
        </div>
        {open ? (
          <ChevronDown className="h-4 w-4 text-gray-400" />
        ) : (
          <ChevronRight className="h-4 w-4 text-gray-400" />
        )}
      </button>
      {open && <div className="p-3 space-y-2 max-h-48 overflow-y-auto">{children}</div>}
    </div>
  );
}

export function TechnicalDetails({ details }: { details: Details }) {
  const consoleErrors = toStringArray(details.console_errors);
  const networkFailures = toStringArray(
    details.network_failures ?? details.network_errors,
  );

  return (
    <div className="space-y-2">
      <Section
        title="Console Errors"
        icon={<AlertTriangle className="h-3.5 w-3.5 text-red-500" />}
        count={consoleErrors.length}
      >
        {consoleErrors.map((err, i) => (
          <pre
            key={i}
            className="text-xs bg-red-50 text-red-800 p-2 rounded overflow-x-auto whitespace-pre-wrap break-all"
          >
            {err}
          </pre>
        ))}
      </Section>

      <Section
        title="Network Failures"
        icon={<Wifi className="h-3.5 w-3.5 text-orange-500" />}
        count={networkFailures.length}
      >
        {networkFailures.map((line, i) => (
          <pre
            key={i}
            className="text-xs bg-orange-50 text-orange-800 p-2 rounded overflow-x-auto whitespace-pre-wrap break-all"
          >
            {line}
          </pre>
        ))}
      </Section>

      {details.performance && Object.keys(details.performance).length > 0 && (
        <Section
          title="Performance"
          icon={<span className="text-xs">⚡</span>}
          count={Object.keys(details.performance).length}
        >
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(details.performance).map(([key, val]) => (
              <div key={key} className="text-xs">
                <span className="text-gray-500">{key}:</span>{" "}
                <span className="font-medium">{String(val)}</span>
              </div>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
