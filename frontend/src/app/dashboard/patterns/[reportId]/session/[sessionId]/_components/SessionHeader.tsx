"use client";

import { memo, useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { cn } from "@/lib/utils";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  Copy,
  ExternalLink,
  Loader2,
  Send,
  Trash2,
} from "lucide-react";

interface SessionHeaderProps {
  matchingPattern: any;
  isResolved: boolean;
  reportCopied: boolean;
  onCopyBugReport: () => void;
  onResolve: () => void;
  onDismiss: () => void;
  onDelete?: () => void;
  isDeleting?: boolean;
}

export const SessionHeader = memo(function SessionHeader({
  matchingPattern,
  isResolved,
  reportCopied,
  onCopyBugReport,
  onResolve,
  onDismiss,
  onDelete,
  isDeleting,
}: SessionHeaderProps) {
  const router = useRouter();
  const [showActionsMenu, setShowActionsMenu] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const actionsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (actionsRef.current && !actionsRef.current.contains(event.target as Node)) {
        setShowActionsMenu(false);
        setConfirmDelete(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  return (
    <div className="flex items-center justify-between h-16 px-6 border-b border-dark-900/10 bg-white shrink-0 z-10">
      <div className="flex items-center gap-4 min-w-0">
        <button
          onClick={() => router.push("/dashboard")}
          className="flex items-center gap-1.5 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
        >
          <ArrowLeft className="h-4 w-4" />
          <span className="hidden sm:inline">Back to Issues</span>
        </button>
        <div className="w-px h-4 bg-dark-900/10" />
        <div className="flex items-center gap-3 min-w-0">
          {matchingPattern ? (
            <>
              <SeverityBadge severity={matchingPattern.severity} />
              {matchingPattern.pattern_type && (
                <TypeBadge type={matchingPattern.pattern_type} />
              )}
              <h1 className="text-sm font-semibold text-dark-900 truncate max-w-lg" title={matchingPattern.name}>
                {matchingPattern.name}
              </h1>
            </>
          ) : (
            <span className="text-dark-600/40 text-sm">...</span>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <span
          className={cn(
            "inline-flex items-center px-2.5 py-1 text-[10px] font-mono font-bold uppercase tracking-wider rounded-lg border",
            isResolved
              ? "bg-green-50 text-green-600 border-green-200"
              : "bg-sky-50 text-sky-600 border-sky-200",
          )}
        >
          {isResolved ? "Resolved" : "Open"}
        </span>

        <div className="relative" ref={actionsRef}>
          <button
            onClick={() => setShowActionsMenu(!showActionsMenu)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600 hover:bg-vanilla-100 transition-colors"
          >
            Actions
            <ChevronDown className="h-3.5 w-3.5 opacity-50" />
          </button>
          {showActionsMenu && (
            <div className="absolute top-full right-0 mt-1 w-48 bg-white border border-dark-900/10 rounded-lg shadow-lg overflow-hidden py-1 z-50">
              <button
                onClick={() => {
                  onCopyBugReport();
                  setShowActionsMenu(false);
                }}
                className="w-full text-left px-3 py-2 text-sm text-dark-900 hover:bg-vanilla-100 flex items-center gap-2"
              >
                <Copy className="h-3.5 w-3.5 text-dark-600/50" />
                {reportCopied ? "Copied!" : "Copy for AI"}
              </button>
              <button
                disabled
                className="w-full text-left px-3 py-2 text-sm text-dark-600/40 flex items-center gap-2 cursor-not-allowed"
              >
                <Send className="h-3.5 w-3.5" />
                Create a ticket
                <span className="ml-auto text-[10px] font-mono text-dark-600/30">Soon</span>
              </button>
              <div className="border-t border-dark-900/5 my-1" />
              <button
                onClick={() => {
                  onResolve();
                  setShowActionsMenu(false);
                }}
                className="w-full text-left px-3 py-2 text-sm text-green-700 hover:bg-vanilla-100 flex items-center gap-2"
              >
                <Check className="h-3.5 w-3.5" />
                Resolve
              </button>
              <button
                onClick={() => {
                  onDismiss();
                  setShowActionsMenu(false);
                }}
                className="w-full text-left px-3 py-2 text-sm text-dark-600 hover:bg-vanilla-100 flex items-center gap-2"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                Dismiss
              </button>
              {onDelete && (
                <>
                  <div className="border-t border-dark-900/5 my-1" />
                  {!confirmDelete ? (
                    <button
                      onClick={() => setConfirmDelete(true)}
                      className="w-full text-left px-3 py-2 text-sm text-red-600 hover:bg-red-50 flex items-center gap-2"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete this example
                    </button>
                  ) : (
                    <div className="px-3 py-2 space-y-2">
                      <p className="text-xs text-dark-600">Remove this session from the pattern?</p>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => {
                            onDelete();
                            setShowActionsMenu(false);
                          }}
                          disabled={isDeleting}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium bg-red-500 text-white rounded-lg hover:bg-red-600 disabled:opacity-50 transition-colors"
                        >
                          {isDeleting ? <Loader2 className="h-3 w-3 animate-spin" /> : <Trash2 className="h-3 w-3" />}
                          Confirm
                        </button>
                        <button
                          onClick={() => setConfirmDelete(false)}
                          className="text-xs text-dark-600/60 hover:text-dark-900 transition-colors"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
});
