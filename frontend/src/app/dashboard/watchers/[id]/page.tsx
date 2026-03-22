"use client";

import { use, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowLeft,
  Eye,
  Play,
  Pencil,
  Trash2,
  Power,
  PowerOff,
  Globe,
  User,
  Clock,
  AlertCircle,
  Zap,
  Calendar,
  CheckCircle2,
  XCircle,
  Loader2,
  X,
  Target,
  TerminalSquare,
  ChevronRight,
  Database,
} from "lucide-react";
import {
  DUMMY_WATCHERS,
  DUMMY_RUNS,
  detectionModeLabel,
  relativeTime,
  formatDuration,
  type Watcher,
  type WatcherRun,
  type DetectionMode,
  type WatcherFilters,
} from "@/lib/dummy-watchers";

interface WatcherDraft {
  name: string;
  description: string;
  prompt: string;
  detectionMode: DetectionMode;
  customEvent: string;
  filters: WatcherFilters;
  maxSessionsPerRun: number;
  maxSessionsPerMonth: number;
  isScheduled: boolean;
}

function watcherToDraft(w: Watcher): WatcherDraft {
  return {
    name: w.name,
    description: w.description,
    prompt: w.prompt,
    detectionMode: w.detectionMode,
    customEvent: w.customEvent ?? "",
    filters: { ...w.filters },
    maxSessionsPerRun: w.maxSessionsPerRun,
    maxSessionsPerMonth: w.maxSessionsPerMonth,
    isScheduled: w.isScheduled,
  };
}

export default function WatcherDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const router = useRouter();
  const [watcher, setWatcher] = useState<Watcher | null>(
    () => DUMMY_WATCHERS.find((w) => w.id === id) ?? null,
  );
  const [runs] = useState<WatcherRun[]>(
    () => DUMMY_RUNS.filter((r) => r.watcherId === id).sort(
      (a, b) => new Date(b.startedAt).getTime() - new Date(a.startedAt).getTime(),
    ),
  );
  const [toast, setToast] = useState("");
  const [showEdit, setShowEdit] = useState(false);
  const [showDelete, setShowDelete] = useState(false);
  const [draft, setDraft] = useState<WatcherDraft | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3000);
  }, []);

  if (!watcher) {
    return (
      <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full">
        <Link
          href="/dashboard/watchers"
          className="inline-flex items-center gap-1.5 text-sm text-dark-600 hover:text-dark-900 transition-colors mb-6"
        >
          <ArrowLeft className="h-4 w-4" />
          Watchers
        </Link>
        <p className="text-dark-600/50">Watcher not found.</p>
      </div>
    );
  }

  const usagePercent = watcher.maxSessionsPerMonth > 0
    ? Math.min(100, Math.round((watcher.sessionsUsedThisMonth / watcher.maxSessionsPerMonth) * 100))
    : 0;

  function handleToggleActive() {
    const wasActive = watcher?.isActive;
    setWatcher((prev) => prev ? { ...prev, isActive: !prev.isActive } : prev);
    showToast(wasActive ? "Watcher paused" : "Watcher activated");
  }

  function handleRunNow() {
    showToast("Run started");
  }

  function handleDelete() {
    showToast("Watcher deleted");
    router.push("/dashboard/watchers");
  }

  function openEdit() {
    if (!watcher) return;
    setDraft(watcherToDraft(watcher));
    setShowEdit(true);
  }

  function saveEdit() {
    if (!draft || !draft.name.trim()) return;
    setWatcher((prev) =>
      prev
        ? {
            ...prev,
            name: draft.name,
            description: draft.description,
            prompt: draft.prompt,
            detectionMode: draft.detectionMode,
            filters: draft.filters,
            customEvent: draft.customEvent || undefined,
            maxSessionsPerRun: draft.maxSessionsPerRun,
            maxSessionsPerMonth: draft.maxSessionsPerMonth,
            isScheduled: draft.isScheduled,
            updatedAt: new Date().toISOString(),
          }
        : prev,
    );
    setShowEdit(false);
    showToast("Watcher updated");
  }

  const activeFilters = Object.entries(watcher.filters).filter(
    ([, v]) => v !== undefined && v !== "" && v !== false && v !== 0,
  );

  return (
    <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full space-y-8">
      {toast && (
        <div className="fixed top-6 right-6 z-50 px-4 py-2.5 bg-dark-900 text-white text-sm font-medium rounded-xl shadow-lg animate-in fade-in slide-in-from-top-2 duration-200">
          {toast}
        </div>
      )}

      <Link
        href="/dashboard/watchers"
        className="inline-flex items-center gap-1.5 text-sm text-dark-600 hover:text-dark-900 transition-colors"
      >
        <ArrowLeft className="h-4 w-4" />
        Watchers
      </Link>

      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-dark-900/5 flex items-center justify-center shrink-0">
            <Eye className="w-5 h-5 text-dark-600/60" strokeWidth={1.5} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">{watcher.name}</h1>
              <span
                className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono font-bold uppercase tracking-wider border ${
                  watcher.isActive
                    ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                    : "bg-vanilla-100 border-dark-900/10 text-dark-600/50"
                }`}
              >
                {watcher.isActive ? "Active" : "Paused"}
              </span>
            </div>
            <p className="text-sm text-dark-600 mt-0.5">{watcher.description}</p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={handleRunNow}
            className="inline-flex items-center gap-2 px-3.5 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 transition-all duration-200 ease-out active:scale-[0.97] shadow-sm"
          >
            <Play className="h-3.5 w-3.5" />
            Run Now
          </button>
          <button
            onClick={openEdit}
            className="p-2 rounded-xl border border-dark-900/10 text-dark-600/60 hover:text-dark-900 hover:bg-vanilla-100 transition-all"
            title="Edit"
          >
            <Pencil className="h-4 w-4" />
          </button>
          <button
            onClick={handleToggleActive}
            className={`p-2 rounded-xl border transition-all ${
              watcher.isActive
                ? "border-sky-500/30 bg-sky-50 text-sky-500 hover:bg-sky-100"
                : "border-dark-900/10 bg-white text-dark-600/50 hover:bg-vanilla-100"
            }`}
            title={watcher.isActive ? "Pause" : "Activate"}
          >
            {watcher.isActive ? <Power className="h-4 w-4" /> : <PowerOff className="h-4 w-4" />}
          </button>
          <button
            onClick={() => setShowDelete(true)}
            className="p-2 rounded-xl border border-transparent text-dark-600/30 hover:text-red-500 hover:bg-red-50 hover:border-red-200 transition-all"
            title="Delete"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Pipeline Summary + Usage */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Pipeline / Config */}
        <div className="lg:col-span-2 space-y-6">
          <div className="bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden">
            <div className="px-6 py-4 border-b border-dark-900/5 bg-vanilla-50/50">
              <h2 className="text-sm font-semibold text-dark-900">Agent Pipeline</h2>
            </div>
            
            <div className="p-6 space-y-8 relative">
              {/* Vertical line connecting nodes */}
              <div className="absolute left-[39px] top-10 bottom-10 w-px bg-dark-900/10 z-0 hidden sm:block" />

              {/* Node 1: Trigger & Filters */}
              <div className="flex items-start gap-4 relative z-10">
                <div className="w-8 h-8 rounded-full bg-vanilla-100 border border-dark-900/10 flex items-center justify-center shrink-0 shadow-sm mt-0.5 hidden sm:flex">
                  <Zap className="h-4 w-4 text-dark-900" />
                </div>
                <div className="flex-1">
                  <h3 className="text-sm font-semibold text-dark-900 mb-2 flex items-center gap-2">
                    <span className="sm:hidden"><Zap className="h-4 w-4" /></span>
                    1. Trigger & Filters
                  </h3>
                  <div className="bg-vanilla-50/50 border border-dark-900/5 rounded-xl p-4 space-y-3">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] font-mono text-dark-600/50 uppercase tracking-wider">Mode</span>
                      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 text-xs font-semibold bg-white border border-dark-900/10 rounded-md shadow-sm">
                        {detectionModeLabel(watcher.detectionMode)}
                      </span>
                      {watcher.customEvent && (
                        <>
                          <span className="text-dark-600/30 font-mono text-xs">→</span>
                          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 text-xs font-mono bg-white border border-dark-900/10 rounded-md shadow-sm">
                            {watcher.customEvent}
                          </span>
                        </>
                      )}
                    </div>
                    {activeFilters.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-2 border-t border-dark-900/5">
                        {activeFilters.map(([key, value]) => {
                          const labels: Record<string, { icon: typeof Globe; label: string }> = {
                            visited_url: { icon: Globe, label: "URL" },
                            person_distinct_id: { icon: User, label: "Person" },
                            min_duration_seconds: { icon: Clock, label: "Min Duration" },
                            has_console_errors: { icon: AlertCircle, label: "Console Errors" },
                          };
                          const config = labels[key];
                          if (!config) return null;
                          const Icon = config.icon;
                          return (
                            <span
                              key={key}
                              className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] font-mono text-dark-900 bg-white border border-dark-900/10 rounded-md shadow-sm"
                            >
                              <Icon className="h-3 w-3 text-dark-600/50" />
                              <span className="text-dark-600/70">{config.label}:</span>
                              <span className="font-semibold">{String(value)}</span>
                            </span>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* Node 2: Instructions */}
              <div className="flex items-start gap-4 relative z-10">
                <div className="w-8 h-8 rounded-full bg-vanilla-100 border border-dark-900/10 flex items-center justify-center shrink-0 shadow-sm mt-0.5 hidden sm:flex">
                  <TerminalSquare className="h-4 w-4 text-dark-900" />
                </div>
                <div className="flex-1">
                  <h3 className="text-sm font-semibold text-dark-900 mb-2 flex items-center gap-2">
                    <span className="sm:hidden"><TerminalSquare className="h-4 w-4" /></span>
                    2. Analysis Instructions
                  </h3>
                  <div className="bg-vanilla-50/50 border border-dark-900/5 rounded-xl p-4">
                    <p className="text-sm text-dark-900 leading-relaxed font-mono whitespace-pre-wrap">
                      {watcher.prompt || <span className="text-dark-600/50 italic font-sans">No custom instructions provided. Running default heuristics.</span>}
                    </p>
                  </div>
                </div>
              </div>

              {/* Node 3: Execution */}
              <div className="flex items-start gap-4 relative z-10">
                <div className="w-8 h-8 rounded-full bg-vanilla-100 border border-dark-900/10 flex items-center justify-center shrink-0 shadow-sm mt-0.5 hidden sm:flex">
                  <Database className="h-4 w-4 text-dark-900" />
                </div>
                <div className="flex-1">
                  <h3 className="text-sm font-semibold text-dark-900 mb-2 flex items-center gap-2">
                    <span className="sm:hidden"><Database className="h-4 w-4" /></span>
                    3. Execution & Limits
                  </h3>
                  <div className="bg-vanilla-50/50 border border-dark-900/5 rounded-xl p-4 flex flex-wrap items-center gap-x-6 gap-y-3">
                    <div className="flex items-center gap-2">
                      <Calendar className="h-4 w-4 text-dark-600/50" />
                      <span className="text-sm text-dark-900 font-medium">
                        {watcher.isScheduled ? "Auto-scheduled runs" : "Manual runs only"}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="w-4 h-4 rounded border border-dark-900/10 bg-white flex items-center justify-center text-[10px] font-mono font-bold text-dark-900">{watcher.maxSessionsPerRun}</div>
                      <span className="text-sm text-dark-900 font-medium">
                        Sessions per run
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Usage card */}
        <div>
          <div className="bg-white border border-dark-900/10 rounded-2xl p-5 shadow-sm space-y-4 sticky top-6">
            <h2 className="text-sm font-semibold text-dark-900">Monthly Usage</h2>
            <div>
              <div className="flex items-end justify-between mb-2">
                <span className="text-3xl font-semibold text-dark-900 font-mono tracking-tight">
                  {watcher.sessionsUsedThisMonth}
                </span>
                <span className="text-sm text-dark-600/50 font-mono">/ {watcher.maxSessionsPerMonth}</span>
              </div>
              <div className="w-full h-1.5 bg-dark-900/5 rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    usagePercent >= 90
                      ? "bg-red-500"
                      : usagePercent >= 70
                        ? "bg-amber-500"
                        : "bg-emerald-500"
                  }`}
                  style={{ width: `${Math.max(2, usagePercent)}%` }}
                />
              </div>
            </div>

            <div className="pt-4 border-t border-dark-900/5 space-y-3">
              <div className="flex items-center justify-between text-sm">
                <span className="text-dark-600/60">Total runs</span>
                <span className="font-medium text-dark-900">{runs.length}</span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-dark-600/60">Issues found</span>
                <span className="font-medium text-dark-900">{runs.reduce((s, r) => s + r.issuesFound, 0)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Run history */}
      <section>
        <h2 className="text-sm font-semibold text-dark-900 mb-4">Run History</h2>
        {runs.length === 0 ? (
          <div className="border border-dashed border-dark-900/10 rounded-2xl p-8 text-center bg-white shadow-sm">
            <p className="text-sm text-dark-600/50">
              This watcher hasn&apos;t run yet. Click &ldquo;Run Now&rdquo; to start.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {runs.map((run) => (
              <div
                key={run.id}
                className="flex items-center justify-between p-4 bg-white border border-dark-900/10 rounded-2xl shadow-sm hover:shadow-md transition-all duration-200"
              >
                <div className="flex items-center gap-4">
                  <div className="flex items-center justify-center w-8 h-8 rounded-full bg-vanilla-50 border border-dark-900/5">
                    {run.status === "completed" && <CheckCircle2 className="h-4 w-4 text-emerald-500" />}
                    {run.status === "running" && <Loader2 className="h-4 w-4 text-sky-500 animate-spin" />}
                    {run.status === "failed" && <XCircle className="h-4 w-4 text-red-500" />}
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-dark-900 capitalize">{run.status}</span>
                      <span className="text-[11px] font-mono text-dark-600/50">{relativeTime(run.startedAt)}</span>
                    </div>
                    {run.completedAt && (
                      <div className="text-xs text-dark-600/70 mt-0.5">
                        Duration: {formatDuration(run.startedAt, run.completedAt)}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-6">
                  <div className="hidden sm:block text-right">
                    <div className="text-sm font-semibold text-dark-900">{run.sessionsProcessed}</div>
                    <div className="text-xs text-dark-600/60">Sessions</div>
                  </div>
                  <div className="w-px h-8 bg-dark-900/5 hidden sm:block" />
                  <div className="text-right min-w-[4rem]">
                    <div className={`text-sm font-semibold ${run.issuesFound > 0 ? "text-amber-600" : "text-dark-900"}`}>
                      {run.issuesFound}
                    </div>
                    <div className="text-xs text-dark-600/60">Issues</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Delete confirmation */}
      {showDelete && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4"
          onClick={() => setShowDelete(false)}
        >
          <div
            className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 relative animate-in fade-in slide-in-from-bottom-2 duration-200"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={() => setShowDelete(false)}
              className="absolute top-4 right-4 text-dark-400 hover:text-dark-600 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-3 mb-4">
              <div className="h-10 w-10 rounded-full bg-red-100 flex items-center justify-center shrink-0">
                <Trash2 className="h-5 w-5 text-red-600" />
              </div>
              <h3 className="text-lg font-semibold text-dark-900">Delete watcher</h3>
            </div>
            <p className="text-sm text-dark-600 mb-6">
              Are you sure you want to delete <span className="font-semibold text-dark-900">{watcher.name}</span>?
              This will remove the watcher and all its run history.
            </p>
            <div className="flex items-center justify-end gap-3">
              <button
                onClick={() => setShowDelete(false)}
                className="px-4 py-2 bg-white text-dark-600 border border-dark-900/10 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-all duration-200 ease-out active:scale-[0.97]"
              >
                Cancel
              </button>
              <button
                onClick={handleDelete}
                className="px-4 py-2 bg-red-600 text-white text-sm font-semibold rounded-xl hover:bg-red-700 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
              >
                <Trash2 className="h-4 w-4" />
                Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit modal */}
      {showEdit && draft && (
        <EditModal
          draft={draft}
          setDraft={setDraft}
          onSave={saveEdit}
          onClose={() => setShowEdit(false)}
        />
      )}
    </div>
  );
}

function EditModal({
  draft,
  setDraft,
  onSave,
  onClose,
}: {
  draft: WatcherDraft;
  setDraft: (d: WatcherDraft) => void;
  onSave: () => void;
  onClose: () => void;
}) {
  const [activeStep, setActiveStep] = useState<"identity" | "trigger" | "instructions" | "limits">("identity");

  const STEPS = [
    { id: "identity", label: "Identity", icon: Target },
    { id: "trigger", label: "Trigger & Filters", icon: Zap },
    { id: "instructions", label: "Instructions", icon: TerminalSquare },
    { id: "limits", label: "Limits", icon: Database },
  ] as const;

  const MODES: { value: DetectionMode; label: string }[] = [
    { value: "unified", label: "Unified" },
    { value: "event_centric", label: "Event-Centric" },
    { value: "agentic", label: "Agentic" },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-dark-900/40 backdrop-blur-sm px-4 pt-[8vh] overflow-y-auto pb-10"
      onClick={onClose}
    >
      <div
        className="bg-[#FAFAFA] rounded-[24px] shadow-2xl w-full max-w-4xl relative animate-in fade-in slide-in-from-bottom-4 duration-300 overflow-hidden flex flex-col md:flex-row border border-dark-900/10"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Left Sidebar - Pipeline Steps */}
        <div className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-dark-900/10 p-6 shrink-0 flex flex-col">
          <div className="flex items-center justify-between mb-8">
            <h3 className="text-lg font-semibold text-dark-900">
              Edit Watcher
            </h3>
            <button
              onClick={onClose}
              className="text-dark-600/40 hover:text-dark-900 transition-colors p-1.5 rounded-lg hover:bg-dark-900/5 md:hidden"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          <div className="flex-1 space-y-2">
            {STEPS.map((step, idx) => {
              const Icon = step.icon;
              const isActive = activeStep === step.id;
              const isPast = STEPS.findIndex(s => s.id === activeStep) > idx;
              
              return (
                <div key={step.id} className="relative">
                  {idx !== STEPS.length - 1 && (
                    <div className="absolute left-[19px] top-10 bottom-[-8px] w-px bg-dark-900/10" />
                  )}
                  <button
                    onClick={() => setActiveStep(step.id)}
                    className={`w-full flex items-center gap-3 p-2 rounded-xl transition-all duration-200 text-left ${
                      isActive 
                        ? "bg-dark-900/5 text-dark-900 font-medium" 
                        : isPast 
                          ? "text-dark-900 hover:bg-dark-900/5" 
                          : "text-dark-600/50 hover:text-dark-900 hover:bg-dark-900/5"
                    }`}
                  >
                    <div className={`w-6 h-6 rounded-md flex items-center justify-center shrink-0 transition-colors ${
                      isActive 
                        ? "bg-dark-900 text-white" 
                        : isPast
                          ? "bg-dark-900/10 text-dark-900"
                          : "bg-dark-900/5 text-dark-600/50"
                    }`}>
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <span className="text-sm">{step.label}</span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right Content Area */}
        <div className="flex-1 flex flex-col bg-[#FAFAFA] relative">
          <button
            onClick={onClose}
            className="absolute top-6 right-6 text-dark-600/40 hover:text-dark-900 transition-colors p-1.5 rounded-lg hover:bg-dark-900/5 hidden md:block z-10"
          >
            <X className="h-5 w-5" />
          </button>

          <div className="flex-1 p-8 overflow-y-auto max-h-[60vh] md:max-h-[70vh]">
            {activeStep === "identity" && (
              <motion.div
                key="identity"
                initial={{ opacity: 0, x: 10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.2, ease: "easeOut" }}
                className="max-w-xl mx-auto space-y-6"
              >
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Identity</h2>
                    <p className="text-sm text-dark-600 mt-1">Name and describe what this agent does.</p>
                  </div>
                  
                  <div className="space-y-4 bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm">
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-1.5">Agent Name</label>
                      <input
                        type="text"
                        value={draft.name}
                        onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                        className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                        autoFocus
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-1.5">Short Description</label>
                      <input
                        type="text"
                        value={draft.description}
                        onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                        className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                      />
                    </div>
                  </div>
                </div>
              </motion.div>
            )}

            {activeStep === "trigger" && (
              <motion.div
                key="trigger"
                initial={{ opacity: 0, x: 10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.2, ease: "easeOut" }}
                className="max-w-xl mx-auto space-y-6"
              >
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Trigger & Filters</h2>
                    <p className="text-sm text-dark-600 mt-1">When should this agent run and what sessions should it grab?</p>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm space-y-6">
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-2">Detection Mode</label>
                      <div className="flex rounded-xl border border-dark-900/10 overflow-hidden bg-vanilla-50 p-1 gap-1">
                        {MODES.map((m) => (
                          <button
                            key={m.value}
                            onClick={() => setDraft({ ...draft, detectionMode: m.value })}
                            className={`flex-1 px-3 py-2 text-xs font-semibold rounded-lg transition-all duration-200 ${
                              draft.detectionMode === m.value
                                ? "bg-white text-dark-900 shadow-sm border border-dark-900/5"
                                : "text-dark-600 hover:text-dark-900 border border-transparent"
                            }`}
                          >
                            {m.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    {draft.detectionMode === "event_centric" && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        className="overflow-hidden"
                      >
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Custom PostHog Event</label>
                        <input
                          type="text"
                          value={draft.customEvent}
                          onChange={(e) => setDraft({ ...draft, customEvent: e.target.value })}
                          placeholder="e.g. paid_onboarding"
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all font-mono"
                        />
                      </motion.div>
                    )}

                    <div className="pt-4 border-t border-dark-900/5">
                      <label className="block text-xs font-semibold text-dark-900 mb-3">Session Filters</label>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <Globe className="w-3 h-3" /> Target URL
                          </label>
                          <input
                            type="text"
                            value={draft.filters.visited_url ?? ""}
                            onChange={(e) =>
                              setDraft({ ...draft, filters: { ...draft.filters, visited_url: e.target.value || undefined } })
                            }
                            placeholder="/onboarding"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                          />
                        </div>
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <User className="w-3 h-3" /> Person / ID
                          </label>
                          <input
                            type="text"
                            value={draft.filters.person_distinct_id ?? ""}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                filters: { ...draft.filters, person_distinct_id: e.target.value || undefined },
                              })
                            }
                            placeholder="user@example.com"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                          />
                        </div>
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <Clock className="w-3 h-3" /> Min Duration (s)
                          </label>
                          <input
                            type="number"
                            value={draft.filters.min_duration_seconds ?? ""}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                filters: {
                                  ...draft.filters,
                                  min_duration_seconds: e.target.value ? Number(e.target.value) : undefined,
                                },
                              })
                            }
                            placeholder="0"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                          />
                        </div>
                        <div className="flex items-end pb-1">
                          <label className="flex items-center gap-2 cursor-pointer group">
                            <button
                              type="button"
                              role="switch"
                              aria-checked={!!draft.filters.has_console_errors}
                              onClick={() =>
                                setDraft({
                                  ...draft,
                                  filters: { ...draft.filters, has_console_errors: !draft.filters.has_console_errors || undefined },
                                })
                              }
                              className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                                draft.filters.has_console_errors ? "bg-sky-500" : "bg-dark-900/20 group-hover:bg-dark-900/30"
                              }`}
                            >
                              <span
                                className={`pointer-events-none inline-block h-3.5 w-3.5 mt-[1px] ml-[1px] rounded-full bg-white shadow-sm transition-transform ${
                                  draft.filters.has_console_errors ? "translate-x-[14px]" : "translate-x-0"
                                }`}
                              />
                            </button>
                            <span className="flex items-center gap-1.5 text-xs font-medium text-dark-900">
                              <AlertCircle className="w-3.5 h-3.5 text-dark-600/50" />
                              Errors only
                            </span>
                          </label>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </motion.div>
            )}

            {activeStep === "instructions" && (
              <motion.div
                key="instructions"
                initial={{ opacity: 0, x: 10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.2, ease: "easeOut" }}
                className="max-w-xl mx-auto space-y-6"
              >
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Instructions</h2>
                    <p className="text-sm text-dark-600 mt-1">What should the AI look for in these sessions?</p>
                  </div>
                  
                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm">
                    <textarea
                      value={draft.prompt}
                      onChange={(e) => setDraft({ ...draft, prompt: e.target.value })}
                      placeholder="e.g. Focus on the onboarding wizard. Look for users getting stuck on any step, forms that fail to submit..."
                      rows={8}
                      className="w-full px-3 py-3 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-vanilla-50/50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all resize-none leading-relaxed"
                    />
                  </div>
                </div>
              </motion.div>
            )}

            {activeStep === "limits" && (
              <motion.div
                key="limits"
                initial={{ opacity: 0, x: 10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ duration: 0.2, ease: "easeOut" }}
                className="max-w-xl mx-auto space-y-6"
              >
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Limits & Schedule</h2>
                    <p className="text-sm text-dark-600 mt-1">Control budgets and automation.</p>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm space-y-6">
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Sessions per run</label>
                        <input
                          type="number"
                          value={draft.maxSessionsPerRun}
                          onChange={(e) => setDraft({ ...draft, maxSessionsPerRun: Math.max(1, Number(e.target.value) || 1) })}
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Monthly limit</label>
                        <input
                          type="number"
                          value={draft.maxSessionsPerMonth}
                          onChange={(e) => setDraft({ ...draft, maxSessionsPerMonth: Math.max(1, Number(e.target.value) || 1) })}
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                        />
                      </div>
                    </div>

                    <div className="pt-4 border-t border-dark-900/5 flex items-center justify-between">
                      <div>
                        <span className="text-sm font-semibold text-dark-900 block">Auto-schedule</span>
                        <span className="text-xs text-dark-600/70 mt-0.5 block">Run automatically in the background</span>
                      </div>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={draft.isScheduled}
                        onClick={() => setDraft({ ...draft, isScheduled: !draft.isScheduled })}
                        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                          draft.isScheduled ? "bg-emerald-500" : "bg-dark-900/20 hover:bg-dark-900/30"
                        }`}
                      >
                        <span
                          className={`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full bg-white shadow-sm transition-transform ${
                            draft.isScheduled ? "translate-x-[18px]" : "translate-x-0"
                          }`}
                        />
                      </button>
                    </div>
                  </div>
                </div>
              </motion.div>
            )}
          </div>

          <div className="px-8 py-5 border-t border-dark-900/10 bg-white flex items-center justify-between mt-auto z-10 relative">
            <div>
              {activeStep !== "identity" && (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex - 1].id);
                  }}
                  className="px-4 py-2 text-dark-600 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-colors"
                >
                  Back
                </button>
              )}
            </div>
            
            <div className="flex items-center gap-3">
              {activeStep === "limits" ? (
                <button
                  onClick={onSave}
                  disabled={!draft.name.trim()}
                  className="px-6 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 disabled:opacity-40 disabled:cursor-not-allowed transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  Save Changes
                </button>
              ) : (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex + 1].id);
                  }}
                  className="px-5 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 flex items-center gap-2 transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
