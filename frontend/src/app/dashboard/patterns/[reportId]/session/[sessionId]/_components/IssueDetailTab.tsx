"use client";

import { memo, useState } from "react";
import { cn } from "@/lib/utils";
import { UserJourney } from "@/components/UserJourney";
import { Check, Copy, Laptop, User } from "lucide-react";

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
        Affected Users
        <span className="text-dark-600/40 font-normal text-xs ml-1">({users.length})</span>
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
}

export const IssueDetailTab = memo(function IssueDetailTab({
  matchingPattern,
  sessionOutcome,
  affectedUsersList,
  selectedOcc,
  stepsCopied,
  onCopySteps,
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

      {/* Session outcome */}
      {sessionOutcome.description && (
        <section>
          <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
            Session Outcome
          </h2>
          <div
            className={cn(
              "px-4 py-3 rounded-lg text-sm",
              sessionOutcome.success
                ? "bg-green-50 text-green-800 border border-green-200"
                : "bg-red-50 text-red-800 border border-red-200",
            )}
          >
            {sessionOutcome.description}
          </div>
        </section>
      )}

      {/* Affected users */}
      {affectedUsersList.length > 0 && (
        <AffectedUsersSection users={affectedUsersList} />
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
