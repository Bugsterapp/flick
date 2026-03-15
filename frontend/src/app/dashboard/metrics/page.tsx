"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { metrics as metricsApi } from "@/lib/api";
import {
  BarChart3,
  Clock,
  AlertTriangle,
  Zap,
  Target,
  ChevronDown,
  ChevronRight,
} from "lucide-react";

const DAYS_OPTIONS = [7, 14, 30, 90];

function StatCard({
  label,
  value,
  sub,
  icon: Icon,
}: {
  label: string;
  value: string | number;
  sub?: string;
  icon?: React.ElementType;
}) {
  return (
    <div className="bg-white border border-bugster-dark rounded-lg p-4 shadow-[2px_2px_0px_0px_#1A1A1A]">
      <div className="flex items-center gap-2 text-xs font-medium text-gray-500 mb-1">
        {Icon && <Icon className="h-3.5 w-3.5" />}
        {label}
      </div>
      <div className="text-2xl font-bold text-bugster-dark">{value}</div>
      {sub && <div className="text-xs text-gray-400 mt-0.5">{sub}</div>}
    </div>
  );
}

function SeverityBar({ dist }: { dist: { critical: number; high: number; medium: number; low: number } }) {
  const total = dist.critical + dist.high + dist.medium + dist.low;
  if (total === 0) return <span className="text-xs text-gray-400">--</span>;

  const segments = [
    { key: "critical", color: "bg-red-500", count: dist.critical },
    { key: "high", color: "bg-orange-400", count: dist.high },
    { key: "medium", color: "bg-yellow-400", count: dist.medium },
    { key: "low", color: "bg-blue-300", count: dist.low },
  ];

  return (
    <div className="flex items-center gap-1.5">
      <div className="flex h-2 w-24 rounded-full overflow-hidden bg-gray-100">
        {segments.map((s) =>
          s.count > 0 ? (
            <div
              key={s.key}
              className={`${s.color}`}
              style={{ width: `${(s.count / total) * 100}%` }}
            />
          ) : null,
        )}
      </div>
      <span className="text-xs text-gray-500 tabular-nums">
        {dist.critical > 0 && <span className="text-red-600">{dist.critical}C </span>}
        {dist.high > 0 && <span className="text-orange-500">{dist.high}H </span>}
        {dist.medium > 0 && <span className="text-yellow-600">{dist.medium}M </span>}
        {dist.low > 0 && <span className="text-blue-500">{dist.low}L</span>}
      </span>
    </div>
  );
}

function DetectionSourceBar({ distribution }: { distribution: { source: string; count: number }[] }) {
  const total = distribution.reduce((s, d) => s + d.count, 0);
  if (total === 0) return <span className="text-xs text-gray-400">No data</span>;

  const colors: Record<string, string> = {
    heuristic: "bg-bugster-blue",
    llm: "bg-purple-400",
    none: "bg-gray-300",
    skipped: "bg-gray-200",
    unknown: "bg-gray-200",
  };

  return (
    <div>
      <div className="flex h-3 w-full rounded-full overflow-hidden bg-gray-100 mb-2">
        {distribution.map((d) => (
          <div
            key={d.source}
            className={colors[d.source] || "bg-gray-300"}
            style={{ width: `${(d.count / total) * 100}%` }}
            title={`${d.source}: ${d.count}`}
          />
        ))}
      </div>
      <div className="flex flex-wrap gap-3">
        {distribution.map((d) => (
          <div key={d.source} className="flex items-center gap-1.5 text-xs">
            <div className={`w-2.5 h-2.5 rounded-full ${colors[d.source] || "bg-gray-300"}`} />
            <span className="text-gray-600">{d.source}</span>
            <span className="font-semibold text-bugster-dark">{d.count}</span>
            <span className="text-gray-400">({((d.count / total) * 100).toFixed(0)}%)</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function DetectorRow({ d, rank }: { d: any; rank: number }) {
  const [expanded, setExpanded] = useState(false);
  const displayName = d.detector_name
    .replace(/^detect_/, "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c: string) => c.toUpperCase());

  return (
    <>
      <tr
        className="border-b border-gray-100 hover:bg-bugster-yellow/10 cursor-pointer transition-colors"
        onClick={() => setExpanded(!expanded)}
      >
        <td className="py-3 px-4 text-sm">
          <div className="flex items-center gap-1.5">
            {expanded ? (
              <ChevronDown className="h-3.5 w-3.5 text-gray-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-gray-400" />
            )}
            <span className="font-medium text-bugster-dark">{displayName}</span>
          </div>
        </td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">{d.hit_rate_pct.toFixed(1)}%</td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">{d.total_findings_deduped}</td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">{d.avg_findings_per_session.toFixed(1)}</td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">
          {d.dedup_ratio > 0 ? `${d.dedup_ratio.toFixed(1)}x` : "--"}
        </td>
        <td className="py-3 px-4">
          <SeverityBar dist={d.severity_distribution} />
        </td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">{d.avg_execution_time_ms.toFixed(0)}ms</td>
        <td className="py-3 px-4 text-sm tabular-nums text-center">
          {d.error_count > 0 ? (
            <span className="text-red-600 font-medium">{d.error_count} ({d.error_rate_pct.toFixed(1)}%)</span>
          ) : (
            <span className="text-green-600">0</span>
          )}
        </td>
      </tr>
      {expanded && (
        <tr className="bg-gray-50/50">
          <td colSpan={8} className="px-8 py-4">
            <div className="grid grid-cols-2 gap-6">
              <div>
                <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">Top Signals</h4>
                {d.top_signals.length > 0 ? (
                  <div className="space-y-1.5">
                    {d.top_signals.map((s: any) => {
                      const maxCount = d.top_signals[0]?.count || 1;
                      return (
                        <div key={s.signal} className="flex items-center gap-2">
                          <code className="text-xs bg-gray-100 px-1.5 py-0.5 rounded font-mono text-gray-700 w-48 truncate">
                            {s.signal}
                          </code>
                          <div className="flex-1 h-1.5 bg-gray-100 rounded-full overflow-hidden">
                            <div
                              className="h-full bg-bugster-blue rounded-full"
                              style={{ width: `${(s.count / maxCount) * 100}%` }}
                            />
                          </div>
                          <span className="text-xs font-semibold text-gray-600 tabular-nums w-8 text-right">
                            {s.count}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <span className="text-xs text-gray-400">No signals recorded</span>
                )}
              </div>
              <div>
                <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">Stats</h4>
                <dl className="text-xs space-y-1">
                  <div className="flex justify-between">
                    <dt className="text-gray-500">Raw findings</dt>
                    <dd className="font-semibold text-bugster-dark">{d.total_findings_raw}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-500">Deduped findings</dt>
                    <dd className="font-semibold text-bugster-dark">{d.total_findings_deduped}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-500">Sessions with findings</dt>
                    <dd className="font-semibold text-bugster-dark">{d.sessions_with_findings} / {d.total_sessions}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-gray-500">Error runs</dt>
                    <dd className={`font-semibold ${d.error_count > 0 ? "text-red-600" : "text-green-600"}`}>
                      {d.error_count}
                    </dd>
                  </div>
                </dl>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export default function MetricsPage() {
  const project = useProject();
  const [days, setDays] = useState(30);

  const { data: overview, isLoading: overviewLoading } = useQuery({
    queryKey: ["metrics-overview", project?.id, days],
    queryFn: () => metricsApi.overview(project.id, { days }),
    enabled: !!project?.id,
  });

  const { data: detectors, isLoading: detectorsLoading } = useQuery({
    queryKey: ["metrics-detectors", project?.id, days],
    queryFn: () => metricsApi.detectors(project.id, { days }),
    enabled: !!project?.id,
  });

  const loading = overviewLoading || detectorsLoading;

  return (
    <div className="p-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-bugster-dark flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-bugster-blue" />
            Detector Metrics
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            Internal heuristic performance tracking
          </p>
        </div>
        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="px-3 py-1.5 text-sm border border-bugster-dark rounded bg-white font-medium"
        >
          {DAYS_OPTIONS.map((d) => (
            <option key={d} value={d}>
              Last {d} days
            </option>
          ))}
        </select>
      </div>

      {loading ? (
        <div className="flex items-center justify-center h-64 text-gray-400">
          Loading metrics...
        </div>
      ) : !overview ? (
        <div className="flex items-center justify-center h-64 text-gray-400">
          No data available. Run an analysis first.
        </div>
      ) : (
        <>
          {/* Overview Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
            <StatCard
              icon={Target}
              label="Avg Issues / Session"
              value={overview.avg_issues_per_session}
              sub={`Median: ${overview.median_issues_per_session}`}
            />
            <StatCard
              icon={BarChart3}
              label="Sessions Analyzed"
              value={overview.total_sessions_analyzed}
            />
            <StatCard
              icon={AlertTriangle}
              label="Zero-Finding Sessions"
              value={`${overview.zero_finding_pct}%`}
              sub={`${overview.zero_finding_sessions} sessions`}
            />
            <StatCard
              icon={Clock}
              label="Avg Processing Time"
              value={overview.avg_processing_time_ms ? `${Math.round(overview.avg_processing_time_ms)}ms` : "--"}
            />
          </div>

          {/* Severity Distribution */}
          <div className="bg-white border border-bugster-dark rounded-lg p-5 shadow-[2px_2px_0px_0px_#1A1A1A] mb-8">
            <h2 className="text-sm font-semibold text-bugster-dark mb-3 flex items-center gap-2">
              <Zap className="h-4 w-4 text-bugster-blue" />
              Detection Source Distribution
            </h2>
            <DetectionSourceBar distribution={overview.detection_source_distribution} />
          </div>

          {/* Severity overview */}
          <div className="bg-white border border-bugster-dark rounded-lg p-5 shadow-[2px_2px_0px_0px_#1A1A1A] mb-8">
            <h2 className="text-sm font-semibold text-bugster-dark mb-3 flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-bugster-blue" />
              Severity Distribution (All Issues)
            </h2>
            <SeverityBar dist={overview.severity_distribution} />
          </div>

          {/* Detector Table */}
          <div className="bg-white border border-bugster-dark rounded-lg shadow-[2px_2px_0px_0px_#1A1A1A] overflow-hidden">
            <div className="px-5 py-4 border-b border-bugster-dark">
              <h2 className="text-sm font-semibold text-bugster-dark">
                Per-Detector Breakdown
              </h2>
              <p className="text-xs text-gray-500 mt-0.5">
                Click a row to expand signal details
              </p>
            </div>
            {detectors?.detectors?.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead>
                    <tr className="bg-gray-50 border-b border-gray-200">
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">Detector</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Hit Rate</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Findings</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Avg/Session</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Dedup Ratio</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">Severity</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Avg Time</th>
                      <th className="py-2.5 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide text-center">Errors</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detectors.detectors.map((d: any, i: number) => (
                      <DetectorRow key={d.detector_name} d={d} rank={i + 1} />
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-8 text-center text-sm text-gray-400">
                No detector metrics recorded yet. Run an analysis to start collecting data.
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
