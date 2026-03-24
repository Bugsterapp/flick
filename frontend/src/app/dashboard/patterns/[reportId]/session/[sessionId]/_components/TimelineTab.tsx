"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";
import { Activity, ChevronDown, ChevronRight } from "lucide-react";

interface TimelineTabProps {
  segments: any[];
  segmentOutcomes: any[];
}

export default function TimelineTab({ segments, segmentOutcomes }: TimelineTabProps) {
  const [expandedSegment, setExpandedSegment] = useState<number | null>(null);

  if (segments.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-dark-600/40">
        <Activity className="h-8 w-8 mb-3" />
        <p className="text-sm font-medium">No timeline data</p>
        <p className="text-xs mt-1.5 text-dark-600/30">
          This session has no segment data available.
        </p>
      </div>
    );
  }

  return (
    <div>
      <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-5">
        Session Timeline
      </h2>

      <div className="relative pl-6">
        <div className="absolute left-[5px] top-1 bottom-1 border-l-2 border-dark-900/10" />
        <div className="space-y-6">
          {segments.map((seg: any, idx: number) => {
            const outcome = segmentOutcomes.find(
              (o: any) => o.segment_index === seg.index,
            );
            const isExpanded = expandedSegment === idx;
            const actions = seg.key_actions || [];

            return (
              <div key={idx} className="relative">
                <div
                  className={cn(
                    "absolute -left-6 top-1 w-3 h-3 rounded-full border-2 bg-white",
                    outcome?.success === false
                      ? "border-red-500"
                      : "border-green-500",
                  )}
                />
                <div>
                  <button
                    onClick={() =>
                      setExpandedSegment(isExpanded ? null : idx)
                    }
                    className="w-full text-left group"
                  >
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-dark-900">
                        {seg.name}
                      </span>
                      {outcome && (
                        <span
                          className={cn(
                            "text-[10px] font-mono font-bold px-2 py-0.5 rounded-lg border uppercase tracking-wider",
                            outcome.success
                              ? "bg-green-50 text-green-600 border-green-200"
                              : "bg-red-50 text-red-600 border-red-200",
                          )}
                        >
                          {outcome.success ? "Success" : "Issue detected"}
                        </span>
                      )}
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5 text-dark-600/40 ml-auto" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 text-dark-600/40 ml-auto" />
                      )}
                    </div>
                    {outcome && (
                      <p className="text-xs text-dark-600/60 mt-0.5 line-clamp-1">
                        {outcome.summary}
                      </p>
                    )}
                  </button>

                  {isExpanded && actions.length > 0 && (
                    <div className="mt-2 ml-2 border-l border-dark-900/5 pl-3 space-y-1.5">
                      {actions.map((action: any, ai: number) => (
                        <div
                          key={ai}
                          className="flex items-start gap-2 text-xs"
                        >
                          <div
                            className={cn(
                              "w-1.5 h-1.5 rounded-full shrink-0 mt-1.5",
                              action.exception === "blocking"
                                ? "bg-red-500"
                                : action.exception === "non-blocking"
                                  ? "bg-amber-400"
                                  : action.confusion
                                    ? "bg-purple-400"
                                    : action.abandonment
                                      ? "bg-orange-400"
                                      : "bg-dark-600/20",
                            )}
                          />
                          <div className="min-w-0 flex-1">
                            <span className="text-dark-900">
                              {action.description}
                            </span>
                            <div className="flex items-center gap-1.5 mt-0.5">
                              {action.exception && (
                                <span
                                  className={cn(
                                    "inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider",
                                    action.exception === "blocking"
                                      ? "bg-red-50 text-red-600 border-red-200"
                                      : "bg-orange-50 text-orange-500 border-orange-200",
                                  )}
                                >
                                  {action.exception}
                                </span>
                              )}
                              {action.confusion && (
                                <span className="inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider bg-orange-50 text-orange-500 border-orange-200">
                                  confusion
                                </span>
                              )}
                              {action.abandonment && (
                                <span className="inline-flex items-center px-2 py-0.5 rounded-lg border text-[10px] font-mono font-bold uppercase tracking-wider bg-red-50 text-red-500 border-red-200">
                                  abandoned
                                </span>
                              )}
                            </div>
                          </div>
                          <span className="text-[10px] font-mono text-dark-600/40 shrink-0">
                            {action.event_id?.slice(0, 8)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
