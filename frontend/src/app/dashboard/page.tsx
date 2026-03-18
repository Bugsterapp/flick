"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useProject } from "@/lib/project-context";
import { issueGroups as groupsApi } from "@/lib/api";
import { IssueGroupCardCompact, IssueTableRow, classifyIssue } from "@/components/IssueGroupCard";
import {
  Play,
  Loader2,
  LayoutGrid,
  List,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

const PAGE_SIZE = 25;

type IssueTab = "new" | "open" | "closed";
type ViewMode = "board" | "list";

function getStatusUpdateForColumn(column: IssueTab): Record<string, unknown> {
  switch (column) {
    case "new":
      return { status: "open", feedback: null, feedback_note: null };
    case "open":
      return { status: "accepted" };
    case "closed":
      return { status: "resolved" };
  }
}

const COLUMN_CONFIG: { key: IssueTab; label: string; muted?: boolean }[] = [
  { key: "new", label: "Needs Review" },
  { key: "open", label: "In Progress" },
  { key: "closed", label: "Closed", muted: true },
];

const VIEW_KEY = "flick-issues-view";

export default function DashboardPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [dragOverColumn, setDragOverColumn] = useState<IssueTab | null>(null);
  const [toast, setToast] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("list");
  const [collapsedSections, setCollapsedSections] = useState<Set<IssueTab>>(new Set());
  const [page, setPage] = useState(0);

  useEffect(() => {
    const saved = localStorage.getItem(VIEW_KEY);
    if (saved === "list" || saved === "board") setViewMode(saved);
  }, []);

  function switchView(mode: ViewMode) {
    setViewMode(mode);
    localStorage.setItem(VIEW_KEY, mode);
  }

  const params: Record<string, string> = {
    limit: String(PAGE_SIZE),
    offset: String(page * PAGE_SIZE),
  };

  const { data: groupsResult, isLoading, isFetching } = useQuery({
    queryKey: ["issue-groups", project?.id, params],
    queryFn: () => groupsApi.list(project.id, params),
    enabled: !!project?.id,
    placeholderData: keepPreviousData,
  });
  const allGroups = groupsResult?.data ?? [];
  const totalCount = groupsResult?.count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  const board = useMemo(() => {
    const columns: Record<IssueTab, any[]> = { new: [], open: [], closed: [] };
    allGroups.forEach((g: any) => {
      columns[classifyIssue(g)].push(g);
    });
    return columns;
  }, [allGroups]);

  const moveIssue = useMutation({
    mutationFn: ({ groupId, data }: { groupId: string; data: any }) =>
      groupsApi.update(project.id, groupId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["issue-groups"] });
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  function handleDragStart(e: React.DragEvent, groupId: string) {
    e.dataTransfer.setData("text/plain", groupId);
    e.dataTransfer.effectAllowed = "move";
  }

  function handleDragOver(e: React.DragEvent, column: IssueTab) {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    setDragOverColumn(column);
  }

  function handleDragLeave() {
    setDragOverColumn(null);
  }

  function handleDrop(e: React.DragEvent, column: IssueTab) {
    e.preventDefault();
    setDragOverColumn(null);
    const groupId = e.dataTransfer.getData("text/plain");
    if (!groupId) return;
    const group = allGroups.find((g: any) => g.id === groupId);
    if (!group) return;
    if (classifyIssue(group) === column) return;
    moveIssue.mutate({ groupId, data: getStatusUpdateForColumn(column) });
  }

  function toggleSection(key: IssueTab) {
    const next = new Set(collapsedSections);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setCollapsedSections(next);
  }

  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-gray-900 text-white px-4 py-2 rounded-lg text-sm shadow-lg">
          {toast}
        </div>
      )}

      {/* Header */}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Issues</h1>
          <p className="text-sm text-dark-600 mt-0.5">
            Triage and manage UX issues detected by Flick
          </p>
        </div>

        {/* View Toggle */}
        <div className="inline-flex items-center rounded-lg border border-dark-900/10 overflow-hidden">
          <button
            onClick={() => switchView("board")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors ${
              viewMode === "board"
                ? "bg-dark-900 text-white"
                : "bg-white text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            <LayoutGrid className="h-3.5 w-3.5" />
            Board
          </button>
          <button
            onClick={() => switchView("list")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors border-l border-dark-900/10 ${
              viewMode === "list"
                ? "bg-dark-900 text-white"
                : "bg-white text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            <List className="h-3.5 w-3.5" />
            List
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        {isLoading ? (
          viewMode === "board" ? (
            <div className="flex gap-6 h-full min-w-[900px]">
              {[1, 2, 3].map((i) => (
                <div key={i} className="flex-1 flex flex-col min-w-[300px]">
                  <div className="h-4 w-24 bg-dark-900/10 rounded mb-4 animate-pulse" />
                  <div className="space-y-3">
                    {[1, 2, 3].map((j) => (
                      <div key={j} className="h-32 bg-white rounded-xl border border-dark-900/10 animate-pulse" />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="bg-white border border-dark-900/10 rounded-xl overflow-hidden">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="flex items-center gap-4 px-4 py-3 border-b border-dark-900/10 last:border-b-0">
                  <div className="w-2 h-2 rounded-full bg-gray-200 animate-pulse" />
                  <div className="flex-1 h-4 bg-gray-100 rounded animate-pulse" />
                  <div className="h-4 w-16 bg-gray-100 rounded animate-pulse" />
                </div>
              ))}
            </div>
          )
        ) : allGroups.length === 0 ? (
          <div className="h-full flex items-center justify-center min-h-[300px]">
            <div className="text-center max-w-md mx-auto bg-white p-10 rounded-2xl border border-dark-900/10 shadow-sm">
              <div className="w-16 h-16 bg-sky-50 rounded-2xl flex items-center justify-center mx-auto mb-6">
                <Play className="h-8 w-8 text-sky-500 fill-current translate-x-0.5" />
              </div>
              <h3 className="text-xl font-semibold font-sans text-dark-900 mb-2 tracking-tight">Welcome to Flick!</h3>
              <p className="text-sm text-dark-600 leading-relaxed">
                Connect your PostHog account in Settings to start analyzing sessions. Your detected bugs will appear here.
              </p>
            </div>
          </div>
        ) : viewMode === "board" ? (
          <div
            className={`flex gap-6 min-w-[900px] transition-opacity duration-200 ${
              isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
            }`}
          >
            {COLUMN_CONFIG.map((col) => (
              <div
                key={col.key}
                className="flex-1 flex flex-col min-w-[300px] max-w-[450px]"
                onDragOver={(e) => handleDragOver(e, col.key)}
                onDragLeave={handleDragLeave}
                onDrop={(e) => handleDrop(e, col.key)}
              >
                <div className="flex items-center justify-between mb-4 px-1 shrink-0">
                  <h2
                    className={`text-xs font-mono font-bold uppercase tracking-wider ${
                      col.muted ? "text-dark-600/50" : "text-dark-900"
                    }`}
                  >
                    {col.label}
                  </h2>
                  <span
                    className={`text-xs font-mono font-medium px-2 py-0.5 rounded-full ${
                      col.muted ? "text-dark-600/50 bg-dark-900/5" : "text-dark-600 bg-dark-900/5"
                    }`}
                  >
                    {board[col.key].length}
                  </span>
                </div>
                <div
                  className={`flex-1 overflow-y-auto pb-8 space-y-3 pr-2 rounded-xl transition-all duration-150 min-h-[200px] ${
                    dragOverColumn === col.key
                      ? "bg-sky-50/50 ring-2 ring-sky-500/30 ring-inset"
                      : ""
                  } ${col.muted ? "opacity-70 hover:opacity-100 transition-opacity" : ""}`}
                >
                  {board[col.key].map((group: any) => (
                    <div
                      key={group.id}
                      draggable
                      onDragStart={(e) => handleDragStart(e, group.id)}
                      className="cursor-grab active:cursor-grabbing"
                    >
                      <IssueGroupCardCompact group={group} />
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div
            className={`max-w-[1400px] mx-auto w-full transition-opacity duration-200 ${
              isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
            }`}
          >
            <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
              <div className="grid grid-cols-[auto_1fr_80px_auto_100px] gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
                <div className="w-2" />
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">
                  Issue
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-center">
                  Sessions
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider">
                  Status
                </span>
                <span className="text-xs font-mono font-bold text-dark-600/70 uppercase tracking-wider text-right">
                  Last Seen
                </span>
              </div>

              {COLUMN_CONFIG.map((col) => {
                const items = board[col.key];
                if (items.length === 0) return null;
                const isCollapsed = collapsedSections.has(col.key);

                return (
                  <div
                    key={col.key}
                    onDragOver={(e) => handleDragOver(e, col.key)}
                    onDragLeave={handleDragLeave}
                    onDrop={(e) => handleDrop(e, col.key)}
                  >
                    <button
                      onClick={() => toggleSection(col.key)}
                      className={`w-full flex items-center gap-2 px-4 py-2 text-left border-b border-dark-900/10 transition-colors ${
                        dragOverColumn === col.key ? "bg-sky-50" : "bg-vanilla-100/50 hover:bg-vanilla-100"
                      }`}
                    >
                      {isCollapsed ? (
                        <ChevronRight className="h-3.5 w-3.5 text-dark-600/50" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5 text-dark-600/50" />
                      )}
                      <span
                        className={`text-xs font-mono font-bold uppercase tracking-wider ${
                          col.muted ? "text-dark-600/50" : "text-dark-900"
                        }`}
                      >
                        {col.label}
                      </span>
                      <span className="text-xs font-mono text-dark-600/50 ml-1">{items.length}</span>
                    </button>

                    {!isCollapsed && (
                      <div className="divide-y divide-dark-900/5">
                        {items.map((group: any) => (
                          <div
                            key={group.id}
                            draggable
                            onDragStart={(e) => handleDragStart(e, group.id)}
                            className="cursor-grab active:cursor-grabbing"
                          >
                            <IssueTableRow group={group} />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Pagination */}
        {!isLoading && totalCount > 0 && (
          <div className="flex items-center justify-between mt-4 px-1">
            <p className="text-sm text-dark-600/70 font-mono">
              Showing {page * PAGE_SIZE + 1}&ndash;{Math.min((page + 1) * PAGE_SIZE, totalCount)} of {totalCount} issues
            </p>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <ChevronLeft className="h-4 w-4" />
                Previous
              </button>
              <span className="text-sm font-mono text-dark-600">
                Page {page + 1} of {totalPages}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                disabled={page >= totalPages - 1}
                className="inline-flex items-center gap-1 px-3 py-1.5 border border-dark-900/10 rounded-md bg-white text-sm font-medium text-dark-900 hover:bg-vanilla-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Next
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
