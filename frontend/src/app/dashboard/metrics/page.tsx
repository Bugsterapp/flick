"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { metrics as metricsApi } from "@/lib/api";
import { BarChart3, Clock, Target } from "lucide-react";

const DAYS_OPTIONS = [7, 14, 30];

const CATEGORY_COLORS: Record<string, string> = {
  broken_flow: "bg-red-500",
  ux_confusion: "bg-amber-400",
  performance_block: "bg-orange-500",
  silent_failure: "bg-purple-400",
  abandoned_journey: "bg-blue-400",
  repeated_friction: "bg-teal-400",
};

function StatCard({
  label,
  value,
  icon: Icon,
}: {
  label: string;
  value: string | number;
  icon?: React.ElementType;
}) {
  return (
    <div className="bg-white border border-dark-900/10 rounded-lg p-4 shadow-sm">
      <div className="flex items-center gap-2 text-xs font-medium text-dark-600/70 mb-1">
        {Icon && <Icon className="h-3.5 w-3.5" />}
        {label}
      </div>
      <div className="text-2xl font-bold text-dark-900">{value}</div>
    </div>
  );
}

export default function MetricsPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();
  const [mode, setMode] = useState<"preset" | "day">("preset");
  const [days, setDays] = useState(30);
  const [selectedDate, setSelectedDate] = useState("");

  const ready = mode === "preset" || !!selectedDate;
  const queryParams =
    mode === "day" && selectedDate ? { date: selectedDate } : { days };

  const { data, isLoading } = useQuery({
    queryKey: ["metrics-dashboard", project?.id, mode, days, selectedDate],
    queryFn: () => metricsApi.dashboard(project.id, queryParams),
    enabled: !!project?.id && ready,
  });

  if (!isAdmin) return null;

  const display = ready ? data : undefined;

  const maxCount = display?.categories?.length
    ? Math.max(...display.categories.map((c: any) => c.count))
    : 0;

  return (
    <div className="p-6 md:p-10 max-w-[1400px] mx-auto w-full">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-dark-900 flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-sky-500" />
            Metrics
          </h1>
          <p className="text-sm text-dark-600/70 mt-1">
            Session analysis overview
          </p>
        </div>
        <div className="flex items-center gap-2">
          {DAYS_OPTIONS.map((d) => (
            <button
              key={d}
              onClick={() => {
                setMode("preset");
                setDays(d);
              }}
              className={`px-2.5 py-1 text-xs font-medium rounded-lg border transition-colors ${
                mode === "preset" && days === d
                  ? "bg-dark-900 text-white border-dark-900"
                  : "bg-white text-dark-600 border-dark-900/10 hover:border-dark-900/30"
              }`}
            >
              {d}d
            </button>
          ))}
          <input
            type="date"
            value={mode === "day" ? selectedDate : ""}
            onChange={(e) => {
              setSelectedDate(e.target.value);
              setMode("day");
            }}
            className={`px-2.5 py-1 text-xs font-medium rounded-lg border transition-colors ${
              mode === "day"
                ? "border-dark-900 bg-white text-dark-900"
                : "border-dark-900/10 bg-white text-dark-600"
            }`}
          />
        </div>
      </div>

      {isLoading || !ready ? (
        <div className="flex items-center justify-center h-64 text-dark-600/50">
          {!ready ? "Select a date to view metrics." : "Loading metrics..."}
        </div>
      ) : !display ? (
        <div className="flex items-center justify-center h-64 text-dark-600/50">
          No data available. Run an analysis first.
        </div>
      ) : (
        <>
          {/* Stat Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
            <StatCard
              icon={BarChart3}
              label="Sessions Processed"
              value={display.sessions_processed.toLocaleString()}
            />
            <StatCard
              icon={Target}
              label="Issues per Session"
              value={display.issues_per_session}
            />
            <StatCard
              icon={Clock}
              label="Avg Processing Time"
              value={
                display.avg_processing_time_minutes != null
                  ? `${display.avg_processing_time_minutes} min`
                  : "--"
              }
            />
          </div>

          {/* Categories */}
          <div className="bg-white border border-dark-900/10 rounded-lg shadow-sm p-5">
            <h2 className="text-sm font-semibold text-dark-900 mb-4">
              Issue Categories
            </h2>
            {display.categories.length > 0 ? (
              <div className="space-y-3">
                {display.categories.map((cat: any) => (
                  <div key={cat.category} className="flex items-center gap-3">
                    <span className="text-sm text-dark-900 w-40 shrink-0 font-medium">
                      {cat.label}
                    </span>
                    <span className="text-sm tabular-nums text-dark-600 w-12 text-right shrink-0">
                      {cat.count}
                    </span>
                    <div className="flex-1 h-2.5 bg-gray-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${CATEGORY_COLORS[cat.category] || "bg-gray-400"}`}
                        style={{
                          width: maxCount > 0 ? `${(cat.count / maxCount) * 100}%` : "0%",
                        }}
                      />
                    </div>
                    <span className="text-sm tabular-nums text-dark-600/70 w-14 text-right shrink-0">
                      {cat.percentage}%
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-dark-600/50">
                No issues recorded yet.
              </p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
