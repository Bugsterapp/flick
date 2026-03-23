"use client";

import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import {
  issueGroups as groupsApi,
  issues as issuesApi,
  integrations as intApi,
  pendingIssues as pendingApi,
  videoApi,
} from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import { UserJourney } from "@/components/UserJourney";
import { formatReplayTimestamp, resolvePosthogOpenReplayUrl } from "@/lib/utils";
import {
  ArrowLeft,
  ExternalLink,
  Loader2,
  Monitor,
  User,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  CheckCircle2,
  XCircle,
  X,
  Send,
  Trash2,
  ChevronDown,
  Copy,
  Check,
  Play,
  Globe,
  Laptop,
  Terminal,
  Wifi,
  Video,
  Scissors,
} from "lucide-react";
import { useState, useEffect, useRef, useCallback, useMemo } from "react";

function timeAgo(dateStr: string): string {
  const d = new Date(dateStr);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return "just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 30) return `${diffDays}d ago`;
  const diffMonths = Math.floor(diffDays / 30);
  return `${diffMonths}mo ago`;
}

/** Map pending review API row → issue-group shape for shared detail UI */
function pendingIssueAsGroup(p: Record<string, any>) {
  return {
    id: p.id,
    title: p.title,
    type: p.type,
    description: p.description,
    severity: p.severity,
    affected_element: p.affected_element,
    status: "open",
    feedback: null,
    linear_issue_id: null,
    review_status: p.review_status,
    rejection_reason: p.rejection_reason,
  };
}

function pendingIssueAsOccurrence(p: Record<string, any>) {
  return {
    id: p.id,
    session_id: p.session_id,
    created_at: p.created_at,
    replay_url: p.replay_url,
    replay_embed_token: p.replay_embed_token,
    technical_details: p.technical_details,
    user_journey: p.user_journey,
    session_metadata: (p.session_metadata ?? {}) as Record<string, unknown>,
  };
}

const LEVEL_STYLES: Record<string, { badge: string; row: string }> = {
  error: { badge: "bg-red-100 text-red-700 border-red-200", row: "bg-red-50/40" },
  warn: { badge: "bg-amber-100 text-amber-700 border-amber-200", row: "bg-amber-50/30" },
  warning: { badge: "bg-amber-100 text-amber-700 border-amber-200", row: "bg-amber-50/30" },
  info: { badge: "bg-blue-100 text-blue-700 border-blue-200", row: "" },
  log: { badge: "bg-gray-100 text-gray-600 border-gray-200", row: "" },
  debug: { badge: "bg-gray-100 text-gray-500 border-gray-200", row: "" },
};

function ConsoleLogsList({
  entries,
  bugTimestampMs,
}: {
  entries: { timestamp: number; level: string; message: string; trace?: string | null }[];
  bugTimestampMs?: number;
}) {
  if (entries.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Terminal className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No console logs available</p>
        <p className="text-[11px] mt-1.5 text-dark-600/30">Console capture is available for issues detected after March 19, 2026.</p>
      </div>
    );
  }

  return (
    <div className="space-y-1 max-h-64 overflow-y-auto">
      {entries.map((entry, i) => {
        const style = LEVEL_STYLES[entry.level] || LEVEL_STYLES.log;
        const isNearBug = bugTimestampMs != null && Math.abs(entry.timestamp - bugTimestampMs) <= 2000;
        return (
          <div
            key={i}
            className={`flex items-start gap-2 px-2.5 py-1.5 rounded-lg text-xs ${style.row} ${
              isNearBug ? "ring-1 ring-red-300/50" : ""
            }`}
          >
            <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-medium uppercase border leading-none mt-0.5 ${style.badge}`}>
              {entry.level}
            </span>
            <span className="font-mono text-dark-900 break-all whitespace-pre-wrap leading-relaxed min-w-0">
              {entry.message}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function formatSize(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes >= 1_048_576) return `${(bytes / 1_048_576).toFixed(1)} MB`;
  if (bytes >= 1_024) return `${(bytes / 1_024).toFixed(0)} KB`;
  return `${bytes} B`;
}

function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms >= 1_000) return `${(ms / 1_000).toFixed(2)}s`;
  return `${Math.round(ms)}ms`;
}

const STATUS_STYLES: Record<string, string> = {
  "2": "text-green-700 bg-green-50 border-green-200",
  "3": "text-amber-700 bg-amber-50 border-amber-200",
  "4": "text-red-600 bg-red-50 border-red-200",
  "5": "text-red-700 bg-red-100 border-red-300",
};

function NetworkRequestsList({
  requests,
  bugTimestampMs,
}: {
  requests: {
    timestamp: number;
    url: string;
    method?: string;
    status?: number | null;
    duration_ms?: number | null;
    response_size?: number | null;
    request_size?: number | null;
  }[];
  bugTimestampMs?: number;
}) {
  if (requests.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-8 text-dark-600/40">
        <Wifi className="h-6 w-6 mb-2" />
        <p className="text-xs font-mono">No network requests available</p>
        <p className="text-[11px] mt-1.5 text-dark-600/30">Network capture is available for issues detected after March 19, 2026.</p>
      </div>
    );
  }

  return (
    <div className="space-y-1 max-h-64 overflow-y-auto">
      {requests.map((req, i) => {
        const statusGroup = req.status != null ? String(req.status)[0] : null;
        const statusStyle = statusGroup ? STATUS_STYLES[statusGroup] || "text-gray-600 bg-gray-50 border-gray-200" : "text-gray-400 bg-gray-50 border-gray-200";
        const isNearBug = bugTimestampMs != null && Math.abs(req.timestamp - bugTimestampMs) <= 2000;
        const isError = statusGroup === "4" || statusGroup === "5";

        return (
          <div
            key={i}
            className={`flex items-start gap-2 px-2.5 py-1.5 rounded-lg text-xs ${
              isError ? "bg-red-50/30" : ""
            } ${isNearBug ? "ring-1 ring-red-300/50" : ""}`}
          >
            <span className="shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold uppercase bg-gray-100 text-gray-600 border border-gray-200 leading-none mt-0.5">
              {req.method || "GET"}
            </span>
            <span className={`shrink-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-medium border leading-none mt-0.5 ${statusStyle}`}>
              {req.status ?? "—"}
            </span>
            <span className="font-mono text-dark-900 truncate min-w-0 mt-0.5" title={req.url}>
              {req.url}
            </span>
            <div className="shrink-0 flex items-center gap-2 ml-auto text-dark-600/50 font-mono mt-0.5">
              <span>{formatDuration(req.duration_ms)}</span>
              <span>{formatSize(req.response_size)}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

const VISIBLE_USERS = 3;

function AffectedUsersSection({ users }: { users: string[] }) {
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
}

export function IssueDetailSimplifiedInner() {
  const { id } = useParams();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const project = useProject();
  const queryClient = useQueryClient();
  const { isAdmin } = useDashboardAuth();
  const reviewMode = pathname?.startsWith("/dashboard/review/") ?? false;

  const occurrenceParam = searchParams.get("occurrence");

  const [selectedOcc, setSelectedOcc] = useState<any>(null);
  const [iframeLoading, setIframeLoading] = useState(true);
  const [iframeError, setIframeError] = useState(false);
  const [iframeKey, setIframeKey] = useState(0);
  const [toast, setToast] = useState<{ message: string; url?: string } | null>(null);
  const [reviewToast, setReviewToast] = useState("");
  const [showStatusMenu, setShowStatusMenu] = useState(false);
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [stepsCopied, setStepsCopied] = useState(false);
  const [reportCopied, setReportCopied] = useState(false);
  const [contextTab, setContextTab] = useState<"session" | "console" | "network">("session");
  const [includedPendingIds, setIncludedPendingIds] = useState<Set<string>>(new Set());
  const [splitMode, setSplitMode] = useState(false);
  const [splitSelected, setSplitSelected] = useState<Set<string>>(new Set());
  const statusRef = useRef<HTMLDivElement>(null);
  const embedFixAttempted = useRef<string | null>(null);

  const { data: pendingBundle, isLoading: pendingLoading } = useQuery({
    queryKey: ["pending-issue-bundle", project?.id, id],
    queryFn: () => pendingApi.bundle(project.id, id as string),
    enabled: !!project?.id && !!id && reviewMode,
  });

  const { data: group, isLoading: groupLoading } = useQuery({
    queryKey: ["issue-group", project?.id, id],
    queryFn: () => groupsApi.get(project.id, id as string),
    enabled: !!project?.id && !!id && !reviewMode,
  });

  const { data: occurrences = [] } = useQuery({
    queryKey: ["issue-group-occurrences", project?.id, id],
    queryFn: () => groupsApi.occurrences(project.id, id as string),
    enabled: !!project?.id && !!id && !reviewMode,
  });

  const isLoading = reviewMode ? pendingLoading : groupLoading;
  const groupFromPending = useMemo(() => {
    if (!pendingBundle?.sessions?.length) return null;
    const first = pendingBundle.sessions[0] as Record<string, unknown>;
    return {
      ...pendingIssueAsGroup(first),
      session_count: pendingBundle.session_count as number,
    };
  }, [pendingBundle]);
  const occurrencesFromPending = useMemo(
    () =>
      (pendingBundle?.sessions ?? []).map((s: Record<string, unknown>) =>
        pendingIssueAsOccurrence(s),
      ),
    [pendingBundle],
  );
  const displayGroup = reviewMode ? groupFromPending : group;
  const displayOccurrences = reviewMode ? occurrencesFromPending : occurrences;

  const { data: integrations = [] } = useQuery({
    queryKey: ["integrations", project?.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project?.id,
    staleTime: 300_000,
  });

  useEffect(() => {
    if (!reviewMode) return;
    if (!pendingBundle?.sessions?.length) return;
    const sessions = pendingBundle.sessions as Record<string, unknown>[];
    if (occurrenceParam) {
      const found = sessions.find((s) => s.id === occurrenceParam);
      if (found) {
        setSelectedOcc(pendingIssueAsOccurrence(found));
        return;
      }
    }
    setSelectedOcc((prev: { id?: string } | null) => {
      if (prev?.id && sessions.some((s) => s.id === prev.id)) {
        return pendingIssueAsOccurrence(sessions.find((s) => s.id === prev.id)!);
      }
      return pendingIssueAsOccurrence(sessions[0]);
    });
  }, [reviewMode, pendingBundle, occurrenceParam]);

  useEffect(() => {
    if (reviewMode) return;
    if (occurrences.length === 0) return;
    if (occurrenceParam) {
      const found = occurrences.find((o: any) => o.id === occurrenceParam);
      if (found) {
        setSelectedOcc(found);
        return;
      }
    }
    if (!selectedOcc) setSelectedOcc(occurrences[0]);
  }, [reviewMode, occurrences, occurrenceParam, selectedOcc]);

  // Fetch full occurrence detail (with technical_details) on demand for the selected occurrence
  const { data: occurrenceDetail } = useQuery({
    queryKey: ["occurrence-detail", project?.id, id, selectedOcc?.id],
    queryFn: () => groupsApi.occurrenceDetail(project.id, id as string, selectedOcc.id),
    enabled: !!project?.id && !!id && !!selectedOcc?.id && !reviewMode,
    staleTime: 120_000,
  });

  // Merge technical_details from the detail query into selectedOcc for rendering
  const enrichedSelectedOcc = useMemo(() => {
    if (!selectedOcc) return null;
    if (reviewMode) return selectedOcc;
    if (occurrenceDetail && occurrenceDetail.id === selectedOcc.id) {
      return { ...selectedOcc, technical_details: occurrenceDetail.technical_details };
    }
    return selectedOcc;
  }, [selectedOcc, occurrenceDetail, reviewMode]);

  const enableEmbed = useMutation({
    mutationFn: (issueId: string) =>
      reviewMode
        ? pendingApi.enableReplayEmbed(project.id, issueId)
        : issuesApi.enableReplayEmbed(project.id, issueId),
    onSuccess: () => {
      if (reviewMode) {
        queryClient.invalidateQueries({ queryKey: ["pending-issue-bundle", project?.id, id] });
      } else {
        queryClient.invalidateQueries({ queryKey: ["issue-group-occurrences", project?.id, id] });
      }
    },
  });

  useEffect(() => {
    if (
      selectedOcc &&
      selectedOcc.replay_url &&
      !selectedOcc.replay_embed_token &&
      embedFixAttempted.current !== selectedOcc.id
    ) {
      embedFixAttempted.current = selectedOcc.id;
      enableEmbed.mutate(selectedOcc.id);
    }
  }, [selectedOcc]);

  useEffect(() => {
    setIframeLoading(true);
    setIframeError(false);
    setIframeKey((k) => k + 1);
  }, [selectedOcc?.id]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (statusRef.current && !statusRef.current.contains(e.target as Node)) {
        setShowStatusMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const updateGroup = useMutation({
    mutationFn: (data: any) => groupsApi.update(project.id, id as string, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
    },
  });

  const sendLinear = useMutation({
    mutationFn: () => intApi.sendToLinear(project.id, id as string, id as string),
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      const ref = data.linear_identifier || data.linear_issue_id;
      setToast({ message: ref ? `Created Linear issue: ${ref}` : "Created Linear issue", url: data.url });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  const sendSlack = useMutation({
    mutationFn: () => intApi.sendToSlack(project.id, id as string, id as string),
    onSuccess: () => {
      setToast({ message: "Sent to Slack!" });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Error: ${err.message}` });
      setTimeout(() => setToast(null), 4000);
    },
  });

  const deleteGroup = useMutation({
    mutationFn: () => groupsApi.delete(project.id, id as string),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
      router.push("/dashboard");
    },
  });

  const splitMut = useMutation({
    mutationFn: () =>
      groupsApi.split(project.id, id as string, Array.from(splitSelected)),
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: ["issue-group"] });
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
      queryClient.invalidateQueries({ queryKey: ["issue-group-occurrences"] });
      setSplitSelected(new Set());
      setSplitMode(false);
      setToast({
        message: `Split into new group: ${data.new_group?.title || "New group"}`,
      });
      setTimeout(() => setToast(null), 4000);
    },
    onError: (err: any) => {
      setToast({ message: `Split failed: ${err.message || "Unknown error"}` });
      setTimeout(() => setToast(null), 6000);
    },
  });

  const invalidateReviewQueries = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["pending-issue-bundle", project?.id, id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues", project?.id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues-grouped", project?.id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues-stats", project?.id] });
  }, [queryClient, project?.id, id]);

  const bundleSessionIdsKey = useMemo(() => {
    const sessions = pendingBundle?.sessions as { id: string }[] | undefined;
    if (!sessions?.length) return "";
    return [...sessions.map((s) => s.id)].sort().join(",");
  }, [pendingBundle?.sessions]);

  useEffect(() => {
    if (!reviewMode || !pendingBundle?.sessions?.length) return;
    setIncludedPendingIds(
      new Set((pendingBundle.sessions as { id: string }[]).map((s) => s.id)),
    );
  }, [reviewMode, bundleSessionIdsKey, pendingBundle?.sessions?.length]);

  const approveMut = useMutation({
    mutationFn: () =>
      pendingApi.approveBundle(project.id, id as string, {
        pending_issue_ids: Array.from(includedPendingIds),
      }),
    onSuccess: () => {
      invalidateReviewQueries();
      setReviewToast("Issue approved and published");
      setTimeout(() => setReviewToast(""), 4000);
      router.push("/dashboard/review");
    },
    onError: (err: any) => {
      setReviewToast(`Error: ${err.message}`);
      setTimeout(() => setReviewToast(""), 4000);
    },
  });

  const rejectMut = useMutation({
    mutationFn: (reason?: string) => pendingApi.rejectBundle(project.id, id as string, reason),
    onSuccess: () => {
      invalidateReviewQueries();
      setReviewToast("Issue rejected");
      setShowRejectModal(false);
      setRejectReason("");
      setTimeout(() => setReviewToast(""), 4000);
      router.push("/dashboard/review");
    },
    onError: (err: any) => {
      setReviewToast(`Error: ${err.message}`);
      setTimeout(() => setReviewToast(""), 4000);
    },
  });

  useEffect(() => {
    function isTyping() {
      const el = document.activeElement;
      if (!el) return false;
      const tag = el.tagName.toLowerCase();
      return tag === "input" || tag === "textarea" || tag === "select" || (el as HTMLElement).isContentEditable;
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (isTyping()) return;
      if (reviewMode) {
        if (e.key === "Escape") {
          e.preventDefault();
          router.push("/dashboard/review");
        }
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        router.push("/dashboard");
        return;
      }
      if (e.key === "1" && !e.metaKey && !e.ctrlKey) {
        updateGroup.mutate({ status: "open", feedback: null, feedback_note: null });
        return;
      }
      if (e.key === "2" && !e.metaKey && !e.ctrlKey) {
        updateGroup.mutate({ status: "resolved" });
        return;
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [router, updateGroup, reviewMode]);

  function copyStepsToClipboard() {
    if (!selectedOcc?.user_journey) return;
    const text = selectedOcc.user_journey
      .map((step: any, i: number) => {
        const label = typeof step === "string" ? step : step.action || step.page || JSON.stringify(step);
        return `${i + 1}. ${label}`;
      })
      .join("\n");
    navigator.clipboard.writeText(text);
    setStepsCopied(true);
    setTimeout(() => setStepsCopied(false), 2000);
  }

  function copyBugReport() {
    const parts: string[] = [];
    const meta = selectedOcc?.session_metadata || {};

    // Direct agent instruction
    parts.push("Fix the following bug:");

    // Bug identity block
    const identity = [
      `**Bug:** ${displayGroup.title}`,
      displayGroup.severity && `**Severity:** ${displayGroup.severity}`,
      (displayGroup as any).type && `**Type:** ${(displayGroup as any).type}`,
      meta.start_url && `**Page URL:** ${meta.start_url}`,
      displayGroup.affected_element && `**Affected element:** ${displayGroup.affected_element}`,
    ].filter(Boolean);
    parts.push(identity.join("\n"));

    // What is broken
    if (displayGroup.description) {
      parts.push(`## What is broken\n${displayGroup.description}`);
    }

    // Expected behavior derived from issue type
    const expectedMap: Record<string, string> = {
      broken_flow: "The user action should complete successfully without errors or failures.",
      ux_confusion: "The interface should clearly communicate what actions are available and how to proceed.",
      performance_block: "The page or action should complete within acceptable time limits without blocking the user.",
      silent_failure: "The action should produce the correct outcome and the system state should reflect the user's intent.",
      abandoned_journey: "The user should be able to complete the full flow without dropping off mid-process.",
      repeated_friction: "The user should be able to complete their task smoothly without repeated attempts or workarounds.",
    };
    const bugType = ((displayGroup as any).type || "").toLowerCase();
    const expectedBehavior = expectedMap[bugType] || "The feature should work without the described issue.";
    parts.push(`## Expected behavior\n${expectedBehavior}`);

    // Steps to reproduce
    if (selectedOcc?.user_journey?.length) {
      const steps = selectedOcc.user_journey
        .map((step: any, i: number) => {
          const label = typeof step === "string" ? step : step.action || step.page || JSON.stringify(step);
          return `${i + 1}. ${label}`;
        })
        .join("\n");
      parts.push(`## Steps to reproduce\n${steps}`);
    }

    // Console errors (ERROR level only)
    const consoleErrors = (enrichedSelectedOcc?.technical_details?.console_logs ?? [])
      .filter((e: any) => e.level?.toLowerCase() === "error");
    if (consoleErrors.length) {
      const logLines = consoleErrors
        .map((e: any) => {
          let line = `[ERROR] ${e.message}`;
          if (e.trace) line += `\n    ${e.trace}`;
          return line;
        })
        .join("\n");
      parts.push(`## Console errors\n\`\`\`\n${logLines}\n\`\`\``);
    }

    // Failed network requests (4xx/5xx only)
    const failedRequests = (enrichedSelectedOcc?.technical_details?.network_requests ?? [])
      .filter((r: any) => r.status != null && r.status >= 400);
    if (failedRequests.length) {
      const netLines = failedRequests
        .map((r: any) => {
          const duration = r.duration_ms != null ? ` (${Math.round(r.duration_ms)}ms)` : "";
          return `${r.method || "GET"} ${r.status} ${r.url}${duration}`;
        })
        .join("\n");
      parts.push(`## Failed network requests\n\`\`\`\n${netLines}\n\`\`\``);
    }

    // Environment (compact, agent-relevant fields only)
    const envItems = [
      meta.$browser && `- Browser: ${meta.$browser}`,
      meta.$os && `- OS: ${meta.$os}`,
      selectedOcc?.created_at && `- Time: ${new Date(selectedOcc.created_at).toISOString()}`,
    ].filter(Boolean);
    if (envItems.length) {
      parts.push(`## Environment\n${envItems.join("\n")}`);
    }

    // Session replay link
    const replayLink = posthogExternalUrl || replayUrl;
    if (replayLink) {
      const timestamp = enrichedSelectedOcc?.technical_details?.replay_timestamp;
      parts.push(`## Session replay\n${replayLink}${timestamp ? ` (bug at ${timestamp})` : ""}`);
    }

    // Verification footer
    parts.push("---\nTo verify: reproduce the steps above and confirm the bug no longer occurs.");

    navigator.clipboard.writeText(parts.join("\n\n")).then(() => {
      setReportCopied(true);
      setTimeout(() => setReportCopied(false), 2000);
    }).catch(() => {
      // Clipboard write failed (e.g. page lost focus) — don't show false "Copied!" feedback
    });
  }

  function jumpToMoment() {
    if (replayTimestampMs != null) {
      setIframeKey((k) => k + 1);
      setIframeLoading(true);
    }
  }

  if (isLoading || !displayGroup) {
    return (
      <div className="min-h-screen flex flex-col bg-vanilla-100">
        <div className="flex items-center h-16 px-6 border-b border-dark-900/10 bg-white shrink-0">
          <div className="w-8 h-8 rounded-md bg-gray-100 animate-pulse" />
          <div className="ml-4 h-5 w-48 bg-gray-200 rounded animate-pulse" />
        </div>
      </div>
    );
  }

  const isSlackConfigured = integrations.some((i: any) => i.type === "slack");

  const sampleReplayUrl = !reviewMode && group ? group.sample_replay_url : undefined;
  const replayUrl = selectedOcc?.replay_url || sampleReplayUrl;
  const replayEmbedToken = selectedOcc?.replay_embed_token;
  const replayTimestampMs: number | undefined = enrichedSelectedOcc?.technical_details?.replay_timestamp_ms;
  const replaySeekUrl =
    replayUrl && replayTimestampMs != null
      ? `${replayUrl.split("?")[0]}?t=${Math.floor(replayTimestampMs / 1000)}`
      : replayUrl;
  const posthogAppReplayUrl = resolvePosthogOpenReplayUrl({
    replayUrl,
    posthogHost: project?.posthog_host,
    posthogProjectId: project?.posthog_project_id,
    sessionId: selectedOcc?.session_id,
    seekToSeconds: replayTimestampMs != null ? replayTimestampMs / 1000 : undefined,
  });
  /** Review tab: open PostHog embed URL in new tab; board: full PostHog app */
  const posthogExternalUrl = reviewMode ? replaySeekUrl || replayUrl || null : posthogAppReplayUrl;

  const currentIdx = displayOccurrences.findIndex((o: any) => o.id === selectedOcc?.id);
  const affectedUsersList = Array.from(
    new Set(displayOccurrences.map((o: any) => o.session_metadata?.person || o.session_id))
  ).filter(Boolean) as string[];

  const isResolved =
    displayGroup.status === "resolved" ||
    displayGroup.feedback === "false_positive" ||
    displayGroup.feedback === "not_relevant";
  const statusLabel = isResolved ? "Resolved" : "Open";
  const statusColor = isResolved
    ? "bg-green-100 text-green-700 border border-green-200"
    : "bg-sky-100 text-sky-700 border border-sky-200";

  const occMeta = selectedOcc?.session_metadata || {};

  return (
    <div className="h-screen flex flex-col bg-vanilla-100 overflow-hidden">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          <p>{toast.message}</p>
          {toast.url && (
            <a
              href={toast.url}
              target="_blank"
              rel="noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-xs text-blue-200 hover:text-blue-100 underline"
            >
              Open in Linear <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      )}

      {reviewToast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {reviewToast}
        </div>
      )}

      {showRejectModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
          <div className="bg-white rounded-xl border border-dark-900/10 shadow-2xl p-6 w-full max-w-md mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold text-dark-900">Reject Issue</h3>
              <button
                type="button"
                onClick={() => {
                  setShowRejectModal(false);
                  setRejectReason("");
                }}
                className="text-dark-600/40 hover:text-dark-900 transition-colors"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <textarea
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Reason for rejection (optional)..."
              rows={3}
              className="w-full px-3 py-2 border border-dark-900/10 rounded-lg text-sm text-dark-900 outline-none focus:ring-2 focus:ring-red-400 placeholder:text-dark-600/40 resize-none"
            />
            <div className="flex justify-end gap-2 mt-4">
              <button
                type="button"
                onClick={() => {
                  setShowRejectModal(false);
                  setRejectReason("");
                }}
                className="px-4 py-2 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => rejectMut.mutate(rejectReason || undefined)}
                disabled={rejectMut.isPending}
                className="inline-flex items-center gap-2 px-4 py-2 bg-red-500 text-white text-sm font-semibold rounded-lg hover:bg-red-600 disabled:opacity-50 transition-colors"
              >
                {rejectMut.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Reject
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="flex items-center justify-between h-16 px-6 border-b border-dark-900/10 bg-white shrink-0 z-10">
        <div className="flex items-center gap-4 min-w-0">
          <button
            onClick={() => router.push(reviewMode ? "/dashboard/review" : "/dashboard")}
            className="flex items-center gap-1.5 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">{reviewMode ? "Back to review" : "Back to board"}</span>
          </button>
          <div className="w-px h-4 bg-dark-900/10" />
          <div className="flex items-center gap-3 min-w-0">
            <SeverityBadge severity={displayGroup.severity} />
            {reviewMode && (displayGroup as { type?: string }).type && (
              <TypeBadge type={(displayGroup as { type: string }).type} />
            )}
            <h1 className="text-sm font-semibold text-dark-900 truncate max-w-lg" title={displayGroup.title}>
              {displayGroup.title}
            </h1>
            {reviewMode &&
              (displayGroup as { session_count?: number }).session_count != null &&
              (displayGroup as { session_count: number }).session_count > 1 && (
                <span className="text-[10px] font-mono font-semibold text-dark-600/70 px-2 py-0.5 rounded-md bg-dark-900/5 shrink-0">
                  {(displayGroup as { session_count: number }).session_count} sessions
                </span>
              )}
            {reviewMode && (displayGroup as { review_status?: string }).review_status && (
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[10px] font-mono font-bold uppercase tracking-wider shrink-0 ${
                  (displayGroup as { review_status: string }).review_status === "pending"
                    ? "bg-amber-50 border-amber-200 text-amber-800"
                    : (displayGroup as { review_status: string }).review_status === "approved"
                      ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                      : "bg-red-50 border-red-200 text-red-700"
                }`}
              >
                {(displayGroup as { review_status: string }).review_status === "pending" && "Pending"}
                {(displayGroup as { review_status: string }).review_status === "approved" && (
                  <>
                    <CheckCircle2 className="h-3 w-3" /> Approved
                  </>
                )}
                {(displayGroup as { review_status: string }).review_status === "rejected" && (
                  <>
                    <XCircle className="h-3 w-3" /> Rejected
                  </>
                )}
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={copyBugReport}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600 hover:bg-vanilla-100 transition-colors"
          >
            {reportCopied ? (
              <Check className="h-3.5 w-3.5 text-green-600" />
            ) : (
              <Copy className="h-3.5 w-3.5" />
            )}
            {reportCopied ? "Copied!" : "Copy for AI"}
          </button>
          <div className="w-px h-4 bg-dark-900/10" />
          {reviewMode && (displayGroup as { review_status?: string }).review_status === "pending" && (
            <>
              <button
                type="button"
                onClick={() => approveMut.mutate()}
                disabled={approveMut.isPending || includedPendingIds.size === 0}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-emerald-500 text-white hover:bg-emerald-600 disabled:opacity-50 transition-colors"
                title={
                  includedPendingIds.size === 0
                    ? "Select at least one session to approve"
                    : undefined
                }
              >
                {approveMut.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
                Approve
                {displayOccurrences.length > 1 && (
                  <span className="opacity-90">({includedPendingIds.size})</span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setShowRejectModal(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-red-200 text-red-600 bg-white hover:bg-red-50 transition-colors"
              >
                <XCircle className="h-3.5 w-3.5" />
                Reject
              </button>
              <div className="w-px h-4 bg-dark-900/10" />
            </>
          )}
          {!reviewMode && (
            <>
          <div className="relative" ref={statusRef}>
            <button
              onClick={() => setShowStatusMenu(!showStatusMenu)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-medium uppercase tracking-wider rounded-md transition-colors ${statusColor}`}
            >
              {statusLabel}
              <ChevronDown className="h-3 w-3 opacity-50" />
            </button>
            {showStatusMenu && (
              <div className="absolute top-full right-0 mt-1 w-40 bg-white border border-dark-900/10 rounded-lg shadow-lg overflow-hidden py-1 z-50">
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "open", feedback: null, feedback_note: null });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-sky-700 hover:bg-vanilla-100"
                >
                  Open
                </button>
                <button
                  onClick={() => {
                    updateGroup.mutate({ status: "resolved" });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-green-700 hover:bg-vanilla-100"
                >
                  Resolve
                </button>
                <div className="border-t border-dark-900/5 my-1" />
                <button
                  onClick={() => {
                    updateGroup.mutate({ feedback: "not_relevant", status: "open" });
                    setShowStatusMenu(false);
                  }}
                  className="w-full text-left px-3 py-2 text-sm text-dark-600 hover:bg-vanilla-100"
                >
                  Dismiss
                </button>
              </div>
            )}
          </div>
          <div className="w-px h-4 bg-dark-900/10" />
          <button
            disabled
            title="Linear integration coming soon"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600/40 cursor-not-allowed opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            Create Ticket
          </button>
          {isSlackConfigured && (
            <button
              onClick={() => sendSlack.mutate()}
              disabled={sendSlack.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg border border-dark-900/10 text-dark-600 hover:bg-vanilla-100 transition-colors disabled:opacity-50"
            >
              {sendSlack.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <MessageSquare className="h-3.5 w-3.5" />
              )}
              Slack
            </button>
          )}
          {displayOccurrences.length > 1 && (
            <button
              onClick={() => {
                setSplitMode(!splitMode);
                setSplitSelected(new Set());
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors ${
                splitMode
                  ? "bg-dark-900 text-white border-dark-900"
                  : "border-dark-900/10 text-dark-600 hover:bg-vanilla-100"
              }`}
            >
              <Scissors className="h-3.5 w-3.5" />
              {splitMode ? "Cancel Split" : "Split"}
            </button>
          )}
          <button
            onClick={() => {
              if (window.confirm("Delete this issue permanently?")) deleteGroup.mutate();
            }}
            title="Delete Issue"
            className="p-1.5 text-dark-600/30 hover:text-red-500 hover:bg-red-50 rounded-md transition-colors"
          >
            <Trash2 className="h-4 w-4" />
          </button>
            </>
          )}
        </div>
      </div>

      <div className="flex-1 flex overflow-hidden">
        <div className="flex-[6] p-6 lg:p-10 flex flex-col overflow-y-auto">
          <div className="w-full bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden flex flex-col">
            <div className="flex items-center justify-between gap-4 px-5 py-3 border-b border-dark-900/10 bg-[#FAFAFA]">
              <div className="flex items-center gap-3 min-w-0">
                {splitMode && selectedOcc && (
                  <input
                    type="checkbox"
                    checked={splitSelected.has(selectedOcc.id)}
                    onChange={() => {
                      const oid = selectedOcc.id as string;
                      setSplitSelected((prev) => {
                        const next = new Set(prev);
                        if (next.has(oid)) next.delete(oid);
                        else next.add(oid);
                        return next;
                      });
                    }}
                    className="h-4 w-4 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer shrink-0"
                  />
                )}
                <span className="text-sm font-semibold text-dark-900 shrink-0">
                  Session {currentIdx + 1} of {displayOccurrences.length}
                </span>
                {selectedOcc && (
                  <span className="text-xs text-dark-600/60 font-mono flex items-center gap-2 min-w-0 truncate">
                    <User className="h-3 w-3 shrink-0" />
                    {occMeta.person || selectedOcc.session_id?.slice(0, 16) || "Anonymous"}
                    {selectedOcc.created_at && ` · ${timeAgo(selectedOcc.created_at)}`}
                  </span>
                )}
                {displayOccurrences.length > 1 && (
                  <div className="flex items-center gap-1 ml-auto shrink-0">
                    <button
                      onClick={() => currentIdx > 0 && setSelectedOcc(displayOccurrences[currentIdx - 1])}
                      disabled={currentIdx <= 0}
                      className="p-1.5 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-40 transition-colors text-dark-600"
                      title="Previous Session"
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() =>
                        currentIdx < displayOccurrences.length - 1 &&
                        setSelectedOcc(displayOccurrences[currentIdx + 1])
                      }
                      disabled={currentIdx >= displayOccurrences.length - 1}
                      className="p-1.5 border border-dark-900/10 rounded-lg hover:bg-vanilla-100 disabled:opacity-40 transition-colors text-dark-600"
                      title="Next Session"
                    >
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </div>
                )}
              </div>
              {reviewMode &&
                (displayGroup as { review_status?: string }).review_status === "pending" &&
                selectedOcc?.id && (
                  <label className="flex items-center gap-2 shrink-0 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={includedPendingIds.has(selectedOcc.id)}
                      onChange={() => {
                        const pid = selectedOcc.id as string;
                        setIncludedPendingIds((prev) => {
                          const next = new Set(prev);
                          if (next.has(pid)) next.delete(pid);
                          else next.add(pid);
                          return next;
                        });
                      }}
                      className="rounded border-dark-900/20 text-emerald-600 focus:ring-emerald-500"
                    />
                    <span className="text-xs font-medium text-dark-600 whitespace-nowrap">
                      Include in approval
                      {displayOccurrences.length > 1 && (
                        <span className="font-normal text-dark-600/50">
                          {" "}
                          ({includedPendingIds.size}/{displayOccurrences.length})
                        </span>
                      )}
                    </span>
                  </label>
                )}
            </div>
            <div className="w-full bg-[#1A1A1A] aspect-video relative flex flex-col">
              {replayEmbedToken && replayUrl && !iframeError ? (
                <>
                  {iframeLoading && (
                    <div className="absolute inset-0 flex items-center justify-center z-10">
                      <Loader2 className="h-8 w-8 animate-spin text-dark-600/50" />
                    </div>
                  )}
                  <iframe
                    key={iframeKey}
                    src={replaySeekUrl}
                    className="w-full h-full"
                    allow="fullscreen"
                    style={{ border: "none" }}
                    onLoad={() => setIframeLoading(false)}
                    onError={() => {
                      setIframeLoading(false);
                      setIframeError(true);
                    }}
                  />
                </>
              ) : replayUrl && enableEmbed.isPending ? (
                <div className="m-auto text-center flex flex-col items-center">
                  <Loader2 className="h-8 w-8 animate-spin mb-3 text-dark-600/30" />
                  <p className="text-sm text-dark-600/30">Loading replay...</p>
                </div>
              ) : replayUrl ? (
                <div className="m-auto text-center flex flex-col items-center">
                  <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
                  <p className="text-sm font-medium text-dark-600/30">
                    {iframeError ? "Replay failed to load" : "Replay embedding unavailable"}
                  </p>
                  <a
                    href={posthogExternalUrl ?? replayUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-4 inline-flex items-center gap-1.5 px-5 py-2.5 text-sm font-medium bg-white/10 text-white rounded-xl hover:bg-white/20 transition-colors"
                  >
                    {reviewMode ? "See in PostHog" : "Watch in PostHog"}
                    <ExternalLink className="h-4 w-4" />
                  </a>
                </div>
              ) : (
                <div className="m-auto text-center flex flex-col items-center">
                  <Monitor className="h-12 w-12 mb-3 text-dark-600/20" />
                  <p className="text-sm font-medium text-dark-600/30">No replay available</p>
                </div>
              )}
            </div>
            <div className="flex items-center justify-between px-5 py-3 border-t border-dark-900/10 bg-white">
              <div className="flex items-center gap-4">
                {replayTimestampMs != null ? (
                  <div className="flex items-center gap-3">
                    <button
                      onClick={jumpToMoment}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-900/90 transition-colors"
                    >
                      <Play className="h-3 w-3 fill-current" />
                      Jump to bug
                    </button>
                    <div className="flex items-center gap-1.5 text-xs font-medium text-dark-600/70">
                      <div className="w-1.5 h-1.5 rounded-full bg-red-500 animate-pulse" />
                      {formatReplayTimestamp(replayTimestampMs)}
                    </div>
                  </div>
                ) : (
                  <div />
                )}
              </div>
              <div className="flex items-center gap-3 shrink-0 ml-auto">
                {(reviewMode || isAdmin) && (() => {
                  const gcsPath = enrichedSelectedOcc?.technical_details?.video_clip_gcs_path;
                  if (!gcsPath || !selectedOcc?.session_id) return null;
                  const clipIndex = videoApi.parseV2ClipIndex(gcsPath);
                  if (clipIndex == null) return null;
                  return (
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          const { getAccessToken } = await import("@/lib/auth");
                          const token = await getAccessToken();
                          const url = videoApi.v2ClipDownloadUrl(project.id, selectedOcc.session_id, clipIndex) + "&redirect=false";
                          const res = await fetch(url, {
                            headers: { Authorization: `Bearer ${token}` },
                          });
                          if (!res.ok) throw new Error(`Failed: ${res.status}`);
                          const data = await res.json();
                          if (data.proxy) {
                            // Signed URLs unavailable (local dev) — fetch video through proxy and open as blob
                            const proxyRes = await fetch(`${process.env.NEXT_PUBLIC_API_URL}${data.url}`, {
                              headers: { Authorization: `Bearer ${token}` },
                            });
                            if (!proxyRes.ok) throw new Error(`Proxy failed: ${proxyRes.status}`);
                            const blob = await proxyRes.blob();
                            window.open(URL.createObjectURL(blob), "_blank");
                          } else {
                            window.open(data.url, "_blank");
                          }
                        } catch {
                          const fallback = videoApi.gcsConsoleUrl(gcsPath);
                          if (fallback) window.open(fallback, "_blank");
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-emerald-600 hover:text-emerald-700 transition-colors"
                      title="Watch the video clip analyzed by the LLM"
                    >
                      <Video className="h-3.5 w-3.5" />
                      <span className="hidden sm:inline">View Analyzed Clip</span>
                    </button>
                  );
                })()}
                {posthogExternalUrl && (
                  <a
                    href={posthogExternalUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors"
                    title={reviewMode ? "Open PostHog embed in new tab" : "Open in PostHog (full replay)"}
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">{reviewMode ? "See in PostHog" : "PostHog"}</span>
                  </a>
                )}
              </div>
            </div>
            {selectedOcc && (
              <div className="border-t border-dark-900/10">
                <div className="flex items-center border-b border-dark-900/10 bg-[#FAFAFA]">
                  {([
                    { id: "session" as const, label: "Session", icon: Globe },
                    { id: "console" as const, label: "Console", icon: Terminal, count: (enrichedSelectedOcc?.technical_details?.console_logs ?? []).length },
                    { id: "network" as const, label: "Network", icon: Wifi, count: (enrichedSelectedOcc?.technical_details?.network_requests ?? []).length },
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
                        {"count" in tab && typeof tab.count === "number" && tab.count > 0 && (
                          <span className={`ml-1 px-1.5 py-0.5 text-[10px] rounded-full leading-none ${
                            active ? "bg-dark-900/10 text-dark-900" : "bg-dark-900/5 text-dark-600/50"
                          }`}>
                            {tab.count}
                          </span>
                        )}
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
                        <span
                          className="font-medium text-dark-900"
                          title={selectedOcc.created_at
                            ? new Date(selectedOcc.created_at).toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC")
                            : undefined}
                        >
                          {selectedOcc.created_at
                            ? new Date(selectedOcc.created_at).toLocaleString()
                            : "-"}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          Location
                        </span>
                        <span className="font-medium text-dark-900">{occMeta.$geoip_country_name || "-"}</span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          Browser
                        </span>
                        <span className="font-medium text-dark-900">{occMeta.$browser || "-"}</span>
                      </div>
                      <div>
                        <span className="block text-xs font-mono text-dark-600/50 uppercase tracking-wider mb-1">
                          OS
                        </span>
                        <span className="font-medium text-dark-900">{occMeta.$os || "-"}</span>
                      </div>
                    </div>
                  )}

                  {contextTab === "console" && (
                    <ConsoleLogsList
                      entries={enrichedSelectedOcc?.technical_details?.console_logs ?? []}
                      bugTimestampMs={enrichedSelectedOcc?.technical_details?.replay_timestamp_ms}
                    />
                  )}

                  {contextTab === "network" && (
                    <NetworkRequestsList
                      requests={enrichedSelectedOcc?.technical_details?.network_requests ?? []}
                      bugTimestampMs={enrichedSelectedOcc?.technical_details?.replay_timestamp_ms}
                    />
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Floating split bar */}
        {splitMode && splitSelected.size > 0 && (
          <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 flex items-center gap-3 bg-dark-900 text-white px-5 py-3 rounded-xl shadow-2xl">
            <span className="text-sm font-mono">{splitSelected.size} session{splitSelected.size > 1 ? "s" : ""} selected</span>
            <button
              onClick={() => splitMut.mutate()}
              disabled={splitMut.isPending || splitSelected.size === displayOccurrences.length}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-sky-500 text-white rounded-lg hover:bg-sky-400 disabled:opacity-50 transition-colors"
              title={splitSelected.size === displayOccurrences.length ? "Must leave at least 1 session in original group" : undefined}
            >
              {splitMut.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Scissors className="h-3.5 w-3.5" />
              )}
              Split into New Group
            </button>
            {splitSelected.size === displayOccurrences.length && (
              <span className="text-[11px] text-amber-300">Leave at least 1 in original</span>
            )}
          </div>
        )}

        <div className="flex-[4] border-l border-dark-900/10 bg-white flex flex-col overflow-y-auto">
          <div className="p-6 lg:p-10 space-y-10">
            <section>
              <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
                Issue Details
              </h2>
              <p className="text-base text-dark-600 leading-relaxed">
                {selectedOcc?.description || selectedOcc?.affected_element || displayGroup.description || displayGroup.affected_element || "No detailed description provided."}
              </p>
            </section>
            {reviewMode &&
              (displayGroup as { review_status?: string; rejection_reason?: string }).review_status ===
                "rejected" &&
              (displayGroup as { rejection_reason?: string }).rejection_reason && (
                <section>
                  <h2 className="text-sm font-mono font-bold text-red-600 uppercase tracking-wider mb-3">
                    Rejection Reason
                  </h2>
                  <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm text-red-700">
                    {(displayGroup as { rejection_reason: string }).rejection_reason}
                  </div>
                </section>
              )}
            {affectedUsersList.length > 0 && (
              <AffectedUsersSection users={affectedUsersList} />
            )}
            {selectedOcc?.user_journey && selectedOcc.user_journey.length > 0 && (
              <section>
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-sm font-mono font-bold text-dark-900 uppercase tracking-wider flex items-center gap-2">
                    <Laptop className="h-4 w-4 text-dark-600/50" />
                    Steps to Reproduce
                  </h2>
                  <button
                    onClick={copyStepsToClipboard}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium text-dark-600/60 hover:text-dark-900 hover:bg-dark-900/5 rounded-md transition-all duration-200 ease-out active:scale-[0.97]"
                  >
                    {stepsCopied ? (
                      <Check className="h-3 w-3 text-green-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    {stepsCopied ? "Copied!" : "Copy"}
                  </button>
                </div>
                <div className="bg-[#FAFAFA] border border-dark-900/5 rounded-xl p-5">
                  <UserJourney steps={selectedOcc.user_journey} />
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
