"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { pendingIssues as pendingApi, videoApi } from "@/lib/api";
import { SeverityBadge } from "@/components/SeverityBadge";
import { TypeBadge } from "@/components/TypeBadge";
import Link from "next/link";
import { resolvePosthogOpenReplayUrl } from "@/lib/utils";
import {
  CheckCircle2,
  XCircle,
  Loader2,
  Inbox,
  CheckCheck,
  ExternalLink,
  X,
  Video,
  Trash2,
} from "lucide-react";

function timeAgo(dateStr: string): string {
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export default function ReviewPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();
  const queryClient = useQueryClient();

  if (!isAdmin) return null;
  const [tab, setTab] = useState<"pending" | "approved" | "rejected">("pending");
  const [toast, setToast] = useState("");
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());

  // Clear selection on tab change
  useEffect(() => {
    setSelected(new Set());
  }, [tab]);

  const { data: items = [], isLoading } = useQuery({
    queryKey: ["pending-issues-grouped", project?.id, tab],
    queryFn: () => pendingApi.grouped(project.id, tab),
    enabled: !!project?.id,
  });

  const { data: stats } = useQuery({
    queryKey: ["pending-issues-stats", project?.id],
    queryFn: () => pendingApi.stats(project.id),
    enabled: !!project?.id,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["pending-issues", project?.id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues-grouped", project?.id] });
    queryClient.invalidateQueries({ queryKey: ["pending-issues-stats", project?.id] });
  };

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 4000);
  };

  const toggleSelect = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (selected.size === items.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(items.map((item: any) => item.canonical_pending_id)));
    }
  };

  const approveMut = useMutation({
    mutationFn: ({
      canonicalId,
      pendingIds,
    }: {
      canonicalId: string;
      pendingIds: string[];
    }) => pendingApi.approveBundle(project.id, canonicalId, { pending_issue_ids: pendingIds }),
    onSuccess: () => {
      invalidate();
      showToast("Issue approved");
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  const rejectMut = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason?: string }) =>
      pendingApi.rejectBundle(project.id, id, reason),
    onSuccess: () => {
      invalidate();
      showToast("Issue rejected");
      setRejectingId(null);
      setRejectReason("");
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  const approveAllMut = useMutation({
    mutationFn: () => pendingApi.approveAll(project.id),
    onSuccess: (data: any) => {
      invalidate();
      showToast(`Approved ${data.approved_count} issues`);
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  const bulkMut = useMutation({
    mutationFn: (body: { canonical_pending_ids: string[]; action: string; reason?: string }) =>
      pendingApi.bulkAction(project.id, body),
    onSuccess: (data: any) => {
      invalidate();
      setSelected(new Set());
      showToast(`${data.affected_count} issues updated`);
    },
    onError: (err: any) => showToast(`Error: ${err.message}`),
  });

  const tabs = [
    { key: "pending" as const, label: "Pending", count: stats?.pending },
    { key: "approved" as const, label: "Approved", count: stats?.approved },
    { key: "rejected" as const, label: "Rejected", count: stats?.rejected },
  ];

  const allChecked = items.length > 0 && selected.size === items.length;
  const someChecked = selected.size > 0;

  return (
    <div className="p-6 md:p-10 max-w-[1400px] mx-auto w-full">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Reject modal */}
      {rejectingId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
          <div className="bg-white rounded-xl border border-dark-900/10 shadow-2xl p-6 w-full max-w-md mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold text-dark-900">Reject Issue</h3>
              <button
                onClick={() => { setRejectingId(null); setRejectReason(""); }}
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
                onClick={() => { setRejectingId(null); setRejectReason(""); }}
                className="px-4 py-2 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => rejectMut.mutate({ id: rejectingId, reason: rejectReason || undefined })}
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

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Issue Review</h1>
          <p className="text-sm text-dark-600 mt-1">
            Review detected issues before they become visible
          </p>
        </div>

        {tab === "pending" && (stats?.pending ?? 0) > 0 && (
          <button
            onClick={() => approveAllMut.mutate()}
            disabled={approveAllMut.isPending}
            className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500 text-white text-sm font-semibold rounded-lg hover:bg-emerald-600 disabled:opacity-50 transition-colors"
          >
            {approveAllMut.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CheckCheck className="h-4 w-4" />
            )}
            Approve All ({stats?.pending})
          </button>
        )}
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-3 gap-4 mb-8">
          {[
            { label: "PENDING", value: stats.pending, color: "text-amber-500" },
            { label: "APPROVED", value: stats.approved, color: "text-emerald-500" },
            { label: "REJECTED", value: stats.rejected, color: "text-red-500" },
          ].map((s) => (
            <div key={s.label} className="bg-white border border-dark-900/10 rounded-lg p-5 flex flex-col justify-between shadow-sm">
              <p className="text-xs font-mono text-dark-600/70 uppercase tracking-wider">{s.label}</p>
              <p className={`text-4xl font-semibold font-mono mt-2 ${s.color}`}>{s.value}</p>
            </div>
          ))}
        </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-1 mb-6 border-b border-dark-900/10">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`px-4 py-2.5 text-sm font-medium transition-colors border-b-2 -mb-px ${
              tab === t.key
                ? "border-dark-900 text-dark-900"
                : "border-transparent text-dark-600/60 hover:text-dark-900"
            }`}
          >
            {t.label}
            {t.count != null && t.count > 0 && (
              <span className={`ml-1.5 inline-flex items-center justify-center h-5 min-w-[20px] px-1.5 rounded-full text-[10px] font-bold ${
                tab === t.key
                  ? "bg-dark-900 text-white"
                  : "bg-dark-900/10 text-dark-600"
              }`}>
                {t.count}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* Bulk action bar */}
      {someChecked && (
        <div className="flex items-center gap-3 mb-4 px-4 py-3 bg-dark-900/5 border border-dark-900/10 rounded-lg">
          <span className="text-sm font-medium text-dark-900">{selected.size} selected</span>
          <div className="flex items-center gap-2 ml-auto">
            {tab !== "approved" && (
              <button
                onClick={() => bulkMut.mutate({ canonical_pending_ids: [...selected], action: "approve" })}
                disabled={bulkMut.isPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-500 text-white text-xs font-semibold rounded-lg hover:bg-emerald-600 disabled:opacity-50 transition-colors"
              >
                {bulkMut.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                )}
                Approve Selected
              </button>
            )}
            {tab !== "rejected" && (
              <button
                onClick={() => bulkMut.mutate({ canonical_pending_ids: [...selected], action: "reject" })}
                disabled={bulkMut.isPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-red-500 text-white text-xs font-semibold rounded-lg hover:bg-red-600 disabled:opacity-50 transition-colors"
              >
                {bulkMut.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Trash2 className="h-3.5 w-3.5" />
                )}
                Reject Selected
              </button>
            )}
            <button
              onClick={() => setSelected(new Set())}
              className="px-3 py-1.5 text-xs font-medium text-dark-600 hover:text-dark-900 transition-colors"
            >
              Deselect
            </button>
          </div>
        </div>
      )}

      {/* Table */}
      {isLoading ? (
        <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
          <div className="divide-y divide-dark-900/10">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="p-4 flex items-center gap-4">
                <div className="flex-1 space-y-2">
                  <div className="h-4 w-3/4 bg-gray-200 rounded-lg animate-pulse" />
                  <div className="h-3 w-1/2 bg-gray-100 rounded-lg animate-pulse" />
                </div>
                <div className="flex gap-2">
                  <div className="h-7 w-20 rounded-lg bg-gray-100 animate-pulse" />
                  <div className="h-7 w-20 rounded-lg bg-gray-100 animate-pulse" />
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : items.length === 0 ? (
        <div className="text-center py-16 bg-white border border-dark-900/10 rounded-xl shadow-sm">
          <Inbox className="h-10 w-10 text-dark-600/20 mx-auto mb-3" />
          <h3 className="font-medium text-dark-900">
            No {tab} issues
          </h3>
          <p className="text-sm text-dark-600/70 mt-1">
            {tab === "pending"
              ? "All clear! New issues will appear here when analysis runs."
              : `Issues you've ${tab} will appear here.`}
          </p>
        </div>
      ) : (
        <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden overflow-x-auto">
          {/* Table header */}
          <div className="grid grid-cols-[40px_1fr_88px_200px_120px_auto] gap-4 p-4 border-b border-dark-900/10 bg-[#FAFAFA] min-w-[1000px]">
            <div className="flex items-center justify-center">
              <input
                type="checkbox"
                checked={allChecked}
                ref={(el) => { if (el) el.indeterminate = someChecked && !allChecked; }}
                onChange={toggleAll}
                className="h-4 w-4 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer"
              />
            </div>
            <div className="text-xs font-medium text-dark-600">Issue</div>
            <div className="text-xs font-medium text-dark-600 text-center">Sessions</div>
            <div className="text-xs font-medium text-dark-600">Tags</div>
            <div className="text-xs font-medium text-dark-600 text-right">Detected</div>
            <div className="text-xs font-medium text-dark-600 text-right min-w-[220px]">Actions</div>
          </div>

          <div className="divide-y divide-dark-900/10 min-w-[1000px]">
            {items.map((item: any) => (
              <div
                key={item.canonical_pending_id}
                className={`grid grid-cols-[40px_1fr_88px_200px_120px_auto] gap-4 p-4 items-center hover:bg-vanilla-50 transition-colors group ${
                  selected.has(item.canonical_pending_id) ? "bg-sky-50/50" : ""
                }`}
              >
                {/* Checkbox */}
                <div className="flex items-center justify-center">
                  <input
                    type="checkbox"
                    checked={selected.has(item.canonical_pending_id)}
                    onChange={() => toggleSelect(item.canonical_pending_id)}
                    className="h-4 w-4 rounded border-dark-900/20 text-dark-900 focus:ring-dark-900/20 cursor-pointer"
                  />
                </div>

                {/* Issue info */}
                <div className="min-w-0">
                  <Link
                    href={`/dashboard/review/${item.canonical_pending_id}`}
                    className="text-sm font-medium text-dark-900 hover:text-sky-600 transition-colors line-clamp-1"
                  >
                    {item.title}
                  </Link>
                  {item.affected_element && (
                    <p className="text-xs text-dark-600/60 font-mono truncate mt-0.5">
                      {item.affected_element}
                    </p>
                  )}
                </div>

                <div className="text-center">
                  <span className="inline-flex items-center justify-center min-w-[2rem] px-2 py-0.5 rounded-md bg-dark-900/5 text-xs font-mono font-semibold text-dark-800">
                    {item.session_count ?? 1}
                  </span>
                </div>

                {/* Tags */}
                <div className="flex items-center gap-1.5 flex-wrap">
                  <SeverityBadge severity={item.severity} />
                  <TypeBadge type={item.type} />
                </div>

                {/* Time */}
                <div className="text-right">
                  <span className="text-xs text-dark-600/60 font-mono">
                    {timeAgo(item.created_at)}
                  </span>
                </div>

                {/* Actions */}
                <div className="flex items-center gap-1.5 justify-end min-w-[220px] shrink-0">
                  {tab === "pending" ? (
                    <>
                      <button
                        onClick={() =>
                          approveMut.mutate({
                            canonicalId: item.canonical_pending_id,
                            pendingIds: item.pending_ids ?? [item.canonical_pending_id],
                          })
                        }
                        disabled={
                          approveMut.isPending &&
                          approveMut.variables?.canonicalId === item.canonical_pending_id
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-500 text-white text-xs font-semibold rounded-lg hover:bg-emerald-600 disabled:opacity-50 transition-colors"
                        title="Approve all sessions in this group"
                      >
                        {approveMut.isPending &&
                        approveMut.variables?.canonicalId === item.canonical_pending_id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        )}
                        Approve
                      </button>
                      <button
                        onClick={() => setRejectingId(item.canonical_pending_id)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-white text-red-500 border border-red-200 text-xs font-semibold rounded-lg hover:bg-red-50 transition-colors"
                        title="Reject entire group (all sessions)"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Reject
                      </button>
                    </>
                  ) : tab === "approved" ? (
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approved
                    </span>
                  ) : (
                    <div className="text-right">
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-red-500">
                        <XCircle className="h-3.5 w-3.5" />
                        Rejected
                      </span>
                      {item.rejection_reason && (
                        <p className="text-[10px] text-dark-600/50 mt-0.5 truncate max-w-[140px]" title={item.rejection_reason}>
                          {item.rejection_reason}
                        </p>
                      )}
                    </div>
                  )}
                  {item.technical_details?.video_clip_gcs_path && item.session_id && (() => {
                    const clipIndex = videoApi.parseV2ClipIndex(item.technical_details.video_clip_gcs_path);
                    if (clipIndex == null) return null;
                    return (
                      <button
                        type="button"
                        onClick={async (e) => {
                          e.preventDefault();
                          try {
                            const { getAccessToken } = await import("@/lib/auth");
                            const token = await getAccessToken();
                            const url = videoApi.v2ClipDownloadUrl(project.id, item.session_id, clipIndex) + "&redirect=false";
                            const res = await fetch(url, {
                              headers: { Authorization: `Bearer ${token}` },
                            });
                            if (!res.ok) throw new Error(`Failed: ${res.status}`);
                            const data = await res.json();
                            if (data.proxy) {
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
                            const fallback = videoApi.gcsConsoleUrl(item.technical_details.video_clip_gcs_path);
                            if (fallback) window.open(fallback, "_blank");
                          }
                        }}
                        className="p-1.5 text-dark-600/40 hover:text-emerald-600 transition-colors"
                        title="Watch analyzed video clip"
                      >
                        <Video className="h-3.5 w-3.5" />
                      </button>
                    );
                  })()}
                  {item.technical_details?.braintrust_trace_url && (
                    <a
                      href={item.technical_details.braintrust_trace_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="p-1.5 text-dark-600/40 hover:text-amber-600 transition-colors"
                      title="View Braintrust trace"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  {item.replay_url && (
                    <a
                      href={
                        resolvePosthogOpenReplayUrl({
                          replayUrl: item.replay_url,
                          posthogHost: project?.posthog_host,
                          posthogProjectId: project?.posthog_project_id,
                          sessionId: item.session_id ?? undefined,
                          seekToSeconds: undefined,
                        }) ?? item.replay_url
                      }
                      target="_blank"
                      rel="noopener noreferrer"
                      className="p-1.5 text-dark-600/40 hover:text-sky-500 transition-colors"
                      title="Open in PostHog (full replay)"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
