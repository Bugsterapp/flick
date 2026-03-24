"use client";

import { memo, useState } from "react";
import { Globe, Terminal, Wifi } from "lucide-react";

function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "--:--:--";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

interface ContextTabsProps {
  summary: any;
  meta: any;
}

export const ContextTabs = memo(function ContextTabs({ summary, meta }: ContextTabsProps) {
  const [contextTab, setContextTab] = useState<"session" | "console" | "network">("session");

  return (
    <div className="border-t border-dark-900/10">
      <div className="flex items-center border-b border-dark-900/10 bg-[#FAFAFA]">
        {([
          { id: "session" as const, label: "Session", icon: Globe },
          { id: "console" as const, label: "Console", icon: Terminal },
          { id: "network" as const, label: "Network", icon: Wifi },
        ] as const).map((tab) => {
          const active = contextTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setContextTab(tab.id)}
              className={`flex items-center justify-center gap-1.5 px-4 py-2.5 text-xs font-mono font-medium uppercase tracking-wider transition-colors border-b-2 ${
                active
                  ? "border-dark-900 text-dark-900 bg-white"
                  : "border-transparent text-dark-600/60 hover:text-dark-900 hover:bg-white/50"
              }`}
            >
              <tab.icon className="w-3.5 h-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className="bg-[#FAFAFA] p-5">
        {contextTab === "session" && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-6 text-sm">
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Time
              </span>
              <span className="font-medium text-dark-900">
                {summary.created_at
                  ? new Date(summary.created_at).toLocaleString()
                  : "-"}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Duration
              </span>
              <span className="font-medium text-dark-900 font-mono">
                {formatDuration(meta.duration)}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                User
              </span>
              <span className="font-medium text-dark-900 truncate block" title={meta.distinct_id}>
                {meta.person_display || meta.distinct_id || "Anonymous"}
              </span>
            </div>
            <div>
              <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                Start URL
              </span>
              <span className="font-medium text-dark-900 truncate block text-xs" title={meta.start_url}>
                {meta.start_url || "-"}
              </span>
            </div>
          </div>
        )}

        {contextTab === "console" && (
          <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
            <Terminal className="h-6 w-6 mb-2" />
            <p className="text-xs font-mono">Console logs coming soon</p>
          </div>
        )}

        {contextTab === "network" && (
          <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
            <Wifi className="h-6 w-6 mb-2" />
            <p className="text-xs font-mono">Network requests coming soon</p>
          </div>
        )}
      </div>
    </div>
  );
});
