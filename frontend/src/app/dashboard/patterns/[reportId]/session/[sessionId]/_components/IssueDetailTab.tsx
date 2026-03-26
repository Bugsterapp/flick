"use client";

import { memo, useState } from "react";
import { cn } from "@/lib/utils";
import { UserJourney } from "@/components/UserJourney";
import { Check, ChevronDown, ChevronRight, Copy, Laptop, User } from "lucide-react";

const VISIBLE_USERS = 3;

const AffectedUsersSection = memo(function AffectedUsersSection({ users }: { users: string[] }) {
  const [expanded, setExpanded] = useState(false);
  const hasOverflow = users.length > VISIBLE_USERS;
  const visible = expanded ? users : users.slice(0, VISIBLE_USERS);
  const hiddenCount = users.length - VISIBLE_USERS;

  return (
    <section>
      <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3 flex items-center gap-2">
        <User className="h-4 w-4 text-dark-600/50" />
        User
      </h2>
      <ul className="space-y-1">
        {visible.map((user) => (
          <li
            key={user}
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-vanilla-100 border border-dark-900/5 text-xs text-dark-900"
          >
            <span className="w-5 h-5 rounded-full bg-dark-900/8 flex items-center justify-center text-[10px] font-semibold text-dark-600 uppercase shrink-0">
              {user[0]}
            </span>
            <span className="min-w-0 break-all">{user}</span>
          </li>
        ))}
      </ul>
      {hasOverflow && (
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          className="mt-2 text-xs font-medium text-dark-600/60 hover:text-dark-900 transition-colors"
        >
          {expanded ? "Show less" : `+${hiddenCount} more`}
        </button>
      )}
    </section>
  );
});

interface IssueDetailTabProps {
  matchingPattern: any;
  sessionOutcome: any;
  affectedUsersList: string[];
  selectedOcc: any;
  stepsCopied: boolean;
  onCopySteps: () => void;
  segments: any[];
  segmentOutcomes: any[];
}

export const IssueDetailTab = memo(function IssueDetailTab({
  matchingPattern,
  sessionOutcome,
  affectedUsersList,
  selectedOcc,
  stepsCopied,
  onCopySteps,
  segments,
  segmentOutcomes,
}: IssueDetailTabProps) {
  return (
    <>
      {/* Issue description */}
      <section>
        <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
          Issue Details
        </h2>
        <p className="text-sm text-dark-600 leading-relaxed">
          {matchingPattern?.description || matchingPattern?.name || "No detailed description provided."}
        </p>
      </section>

      {/* Affected users */}
      {affectedUsersList.length > 0 && (
        <AffectedUsersSection users={affectedUsersList} />
      )}

      {/* Session Timeline */}
      {segments.length > 0 && (
        <SessionTimeline segments={segments} segmentOutcomes={segmentOutcomes} />
      )}

      {/* Steps to Reproduce */}
      {selectedOcc?.user_journey?.length > 0 && (
        <section>
          <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3 flex items-center gap-2">
            <Laptop className="h-4 w-4 text-dark-600/50" />
            Steps to Reproduce
            <button
              onClick={onCopySteps}
              className="ml-auto text-xs font-medium text-dark-600/50 hover:text-dark-900 transition-colors flex items-center gap-1"
            >
              {stepsCopied ? (
                <><Check className="h-3 w-3 text-green-600" /> Copied</>
              ) : (
                <><Copy className="h-3 w-3" /> Copy</>
              )}
            </button>
          </h2>
          <div className="bg-vanilla-100 rounded-xl border border-dark-900/5 p-4">
            <UserJourney steps={selectedOcc.user_journey} />
          </div>
        </section>
      )}
    </>
  );
});

// ---------------------------------------------------------------------------
// Session Timeline (inlined, restyled per brand guidelines)
// ---------------------------------------------------------------------------

type SegmentIssue = { type: "abandonment" | "confusion" | "exception"; label: string } | null;

function resolveSegmentIssue(actions: any[]): SegmentIssue {
  for (let i = actions.length - 1; i >= 0; i--) {
    const a = actions[i];
    if (a.abandonment) return { type: "abandonment", label: "Abandoned" };
    if (a.confusion) return { type: "confusion", label: "Confusion" };
    if (a.exception) return { type: "exception", label: a.exception === "blocking" ? "Blocking" : "Exception" };
  }
  return null;
}

const ISSUE_BADGE_STYLE: Record<string, string> = {
  abandonment: "bg-red-50 text-red-600 border-red-200",
  confusion: "bg-amber-50 text-amber-600 border-amber-200",
  exception: "bg-red-50 text-red-600 border-red-200",
};

const ISSUE_DOT_STYLE: Record<string, string> = {
  abandonment: "border-red-500",
  confusion: "border-amber-500",
  exception: "border-red-500",
};

const NEUTRAL_DOT = "border-dark-900/15";

function SessionTimeline({ segments, segmentOutcomes }: { segments: any[]; segmentOutcomes: any[] }) {
  const [expandedSegment, setExpandedSegment] = useState<number | null>(null);

  return (
    <section>
      <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-4">
        Session Timeline
      </h2>

      <div className="relative pl-6">
        <div className="absolute left-[5px] top-1 bottom-1 border-l-2 border-dark-900/10" />
        <div className="space-y-5">
          {segments.map((seg: any, idx: number) => {
            const outcome = segmentOutcomes.find(
              (o: any) => o.segment_index === seg.index,
            );
            const isExpanded = expandedSegment === idx;
            const actions = seg.key_actions || [];
            const issue = resolveSegmentIssue(actions);

            return (
              <div key={idx} className="relative">
                <div
                  className={cn(
                    "absolute -left-6 top-1 w-3 h-3 rounded-full border-2 bg-white",
                    issue ? ISSUE_DOT_STYLE[issue.type] : NEUTRAL_DOT,
                  )}
                />
                <div>
                  <button
                    onClick={() =>
                      setExpandedSegment(isExpanded ? null : idx)
                    }
                    className="w-full text-left group px-2 py-1.5 -mx-2 rounded-lg hover:bg-vanilla-100 transition-colors"
                  >
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-dark-900">
                        {seg.name}
                      </span>
                      {issue && (
                        <span
                          className={cn(
                            "text-[10px] font-mono font-bold px-2 py-0.5 rounded-md border uppercase tracking-wider",
                            ISSUE_BADGE_STYLE[issue.type],
                          )}
                        >
                          {issue.label}
                        </span>
                      )}
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5 text-dark-600/40 ml-auto shrink-0" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 text-dark-600/40 ml-auto shrink-0" />
                      )}
                    </div>
                    {outcome && (
                      <p className="text-xs text-dark-600 mt-0.5 line-clamp-1">
                        {outcome.summary}
                      </p>
                    )}
                  </button>

                  {isExpanded && actions.length > 0 && (
                    <div className="mt-2 ml-2 border-l border-dark-900/5 pl-3 space-y-1.5">
                      {actions.map((action: any, ai: number) => {
                        const hasFlag = action.exception || action.confusion || action.abandonment;
                        return (
                          <div
                            key={ai}
                            className="flex items-start gap-2 text-xs"
                          >
                            <div
                              className={cn(
                                "w-1.5 h-1.5 rounded-full shrink-0 mt-1.5",
                                action.exception || action.abandonment
                                  ? "bg-red-500"
                                  : action.confusion
                                    ? "bg-amber-500"
                                    : "bg-dark-900/15",
                              )}
                            />
                            <div className="min-w-0 flex-1">
                              <span className="text-dark-900">
                                {action.description}
                              </span>
                              {hasFlag && (
                                <div className="flex items-center gap-1.5 mt-0.5">
                                  {action.exception && (
                                    <span className="inline-flex items-center px-1.5 py-0.5 rounded-md border text-[10px] font-mono font-bold uppercase tracking-wider bg-red-50 text-red-600 border-red-200">
                                      {action.exception}
                                    </span>
                                  )}
                                  {action.confusion && (
                                    <span className="inline-flex items-center px-1.5 py-0.5 rounded-md border text-[10px] font-mono font-bold uppercase tracking-wider bg-amber-50 text-amber-600 border-amber-200">
                                      confusion
                                    </span>
                                  )}
                                  {action.abandonment && (
                                    <span className="inline-flex items-center px-1.5 py-0.5 rounded-md border text-[10px] font-mono font-bold uppercase tracking-wider bg-red-50 text-red-600 border-red-200">
                                      abandoned
                                    </span>
                                  )}
                                </div>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
