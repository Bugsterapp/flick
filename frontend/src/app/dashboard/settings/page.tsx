"use client";

import { useProject } from "@/lib/project-context";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { projectMembers as projectMembersApi, projects as projectsApi } from "@/lib/api";
import { useState, useEffect, useCallback, useMemo } from "react";
import { useRouter } from "next/navigation";
import {
  Loader2,
  Trash2,
  AlertTriangle,
  X,
  Filter,
  User,
  Globe,
  Clock,
  AlertCircle,
  Plus,
  Tag,
} from "lucide-react";
import Link from "next/link";
import { Blocks } from "lucide-react";
import type { AnalysisFilters, PersonPropertyFilter } from "@/lib/use-analysis-filters";

type DeleteStep = "idle" | "name-confirm" | "final-warning" | "deleting";

export default function SettingsPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const router = useRouter();
  const [deleteStep, setDeleteStep] = useState<DeleteStep>("idle");
  const [confirmInput, setConfirmInput] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const nameMatches = confirmInput === project?.name;

  const deleteProject = useMutation({
    mutationFn: () => projectsApi.delete(project!.id, confirmInput),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      router.push("/dashboard");
    },
    onError: (err: any) => {
      setDeleteError(err?.message || "Failed to delete project");
      setDeleteStep("final-warning");
    },
  });

  const resetDelete = useCallback(() => {
    setDeleteStep("idle");
    setConfirmInput("");
    setDeleteError(null);
  }, []);

  useEffect(() => {
    if (deleteStep === "idle") return;
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") resetDelete();
    };
    document.addEventListener("keydown", handleEsc);
    return () => document.removeEventListener("keydown", handleEsc);
  }, [deleteStep, resetDelete]);

  if (!project) {
    return (
      <div className="max-w-[1400px] mx-auto py-10 px-6 md:px-10 w-full">
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Project Settings</h1>
        <p className="mt-4 text-dark-600">No project selected.</p>
      </div>
    );
  }

  return (
    <div className="max-w-[1400px] mx-auto py-10 px-6 md:px-10 w-full space-y-10">
      <div>
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Project Settings</h1>
        <p className="text-sm text-dark-600 mt-1">Manage integrations and configuration for {project.name}</p>
      </div>

      <section>
        <h2 className="text-lg font-semibold font-sans text-dark-900 mb-4">General</h2>
        <div className="space-y-4">
          <div className="bg-white border border-red-200 rounded-2xl p-6 shadow-sm">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-dark-900 text-sm">Delete Project</h3>
                <p className="text-xs text-dark-600 mt-0.5 max-w-md">
                  Permanently delete this project and all of its associated data, including issues and configurations. This action cannot be undone.
                </p>
              </div>
              <button
                onClick={() => setDeleteStep("name-confirm")}
                className="px-4 py-2 bg-white text-red-600 border border-red-200 text-sm font-semibold rounded-xl hover:bg-red-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
              >
                <Trash2 className="h-4 w-4" />
                Delete Project
              </button>
            </div>
          </div>
        </div>
      </section>

      <ProjectMembersSection projectId={project.id} />

      <AnalysisFiltersSection projectId={project.id} />

      <section>
        <h2 className="text-lg font-semibold font-sans text-dark-900 mb-4">Integrations</h2>
        <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <p className="text-sm text-dark-600">
              Manage PostHog, Linear, and Slack connections.
            </p>
            <Link
              href="/dashboard/integrations"
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-semibold text-dark-900 border border-dark-900/10 rounded-xl hover:bg-vanilla-100 transition-colors active:scale-[0.97]"
            >
              <Blocks className="h-4 w-4 text-dark-600/70" />
              Integrations
            </Link>
          </div>
        </div>
      </section>

      {/* Modal 1: Name confirmation */}
      {deleteStep === "name-confirm" && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4"
          onClick={resetDelete}
        >
          <div
            className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 relative"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={resetDelete}
              className="absolute top-4 right-4 text-dark-400 hover:text-dark-600 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="h-10 w-10 rounded-full bg-red-100 flex items-center justify-center shrink-0">
                <AlertTriangle className="h-5 w-5 text-red-600" />
              </div>
              <h3 className="text-lg font-semibold text-dark-900">Delete project</h3>
            </div>

            <p className="text-sm text-dark-600 mb-4">
              This will permanently delete the project and all associated data. To confirm, type the project name below:
            </p>

            <div className="mb-4 px-3 py-2 bg-vanilla-50 border border-dark-900/10 rounded-lg">
              <code className="text-sm font-mono font-semibold text-dark-900">{project.name}</code>
            </div>

            <input
              type="text"
              value={confirmInput}
              onChange={(e) => setConfirmInput(e.target.value)}
              placeholder="Type project name to confirm"
              autoFocus
              className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 focus:outline-none focus:ring-2 focus:ring-red-500/20 focus:border-red-300 transition-all"
            />

            <div className="flex items-center justify-end gap-3 mt-6">
              <button
                onClick={resetDelete}
                className="px-4 py-2 bg-white text-dark-600 border border-dark-900/10 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-all duration-200 ease-out active:scale-[0.97]"
              >
                Cancel
              </button>
              <button
                onClick={() => setDeleteStep("final-warning")}
                disabled={!nameMatches}
                className="px-4 py-2 bg-red-600 text-white text-sm font-semibold rounded-xl hover:bg-red-700 disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
              >
                Continue
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal 2: Final warning */}
      {(deleteStep === "final-warning" || deleteStep === "deleting") && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4"
          onClick={deleteStep === "deleting" ? undefined : resetDelete}
        >
          <div
            className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 relative"
            onClick={(e) => e.stopPropagation()}
          >
            {deleteStep !== "deleting" && (
              <button
                onClick={resetDelete}
                className="absolute top-4 right-4 text-dark-400 hover:text-dark-600 transition-colors"
              >
                <X className="h-5 w-5" />
              </button>
            )}

            <div className="flex items-center gap-3 mb-4">
              <div className="h-10 w-10 rounded-full bg-red-100 flex items-center justify-center shrink-0">
                <AlertTriangle className="h-5 w-5 text-red-600" />
              </div>
              <h3 className="text-lg font-semibold text-dark-900">Are you absolutely sure?</h3>
            </div>

            <p className="text-sm text-dark-600 mb-3">
              You are about to permanently delete <span className="font-semibold text-dark-900">{project.name}</span>. The following data will be lost:
            </p>

            <ul className="text-sm text-dark-600 space-y-1 mb-4 ml-4 list-disc">
              <li>All detected issues and issue groups</li>
              <li>Analysis runs and processing history</li>
              <li>Integration configurations (Linear, Slack, PostHog)</li>
              <li>Project context and feedback rules</li>
              <li>All credentials associated with this project</li>
            </ul>

            <p className="text-sm font-medium text-red-600 mb-4">
              This action cannot be undone.
            </p>

            {deleteError && (
              <div className="mb-4 px-3 py-2 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
                {deleteError}
              </div>
            )}

            <div className="flex items-center justify-end gap-3">
              <button
                onClick={() => {
                  setDeleteError(null);
                  setDeleteStep("name-confirm");
                }}
                disabled={deleteStep === "deleting"}
                className="px-4 py-2 bg-white text-dark-600 border border-dark-900/10 text-sm font-semibold rounded-xl hover:bg-vanilla-100 disabled:opacity-50 transition-all duration-200 ease-out active:scale-[0.97]"
              >
                Go Back
              </button>
              <button
                onClick={() => {
                  setDeleteStep("deleting");
                  setDeleteError(null);
                  deleteProject.mutate();
                }}
                disabled={deleteStep === "deleting"}
                className="px-4 py-2 bg-red-600 text-white text-sm font-semibold rounded-xl hover:bg-red-700 disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
              >
                {deleteStep === "deleting" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Trash2 className="h-4 w-4" />
                )}
                Delete Everything
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


function ProjectMembersSection({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  const { data: members = [], isLoading } = useQuery({
    queryKey: ["project-members", projectId],
    queryFn: () => projectMembersApi.list(projectId),
    enabled: !!projectId,
  });

  const refreshProjectAccess = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["project-members", projectId] });
    queryClient.invalidateQueries({ queryKey: ["projects"] });
    window.dispatchEvent(new Event("projects:changed"));
  }, [projectId, queryClient]);

  const addMember = useMutation({
    mutationFn: () => projectMembersApi.add(projectId, email),
    onSuccess: () => {
      setEmail("");
      setError("");
      setToast("Access updated");
      refreshProjectAccess();
      setTimeout(() => setToast(""), 3000);
    },
    onError: (err: any) => {
      setError(err?.message || "Failed to add user");
    },
  });

  const removeMember = useMutation({
    mutationFn: (memberEmail: string) => projectMembersApi.remove(projectId, memberEmail),
    onSuccess: () => {
      setError("");
      setToast("Member removed");
      refreshProjectAccess();
      setTimeout(() => setToast(""), 3000);
    },
    onError: (err: any) => {
      setError(err?.message || "Failed to remove user");
    },
  });

  return (
    <section>
      <h2 className="text-lg font-semibold font-sans text-dark-900 mb-4">Project Access</h2>
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h3 className="font-semibold text-dark-900 text-sm">Members</h3>
            <p className="text-xs text-dark-600 mt-0.5 max-w-lg">
              Add people by email. If they have not signed up yet, access will activate when they create an account with that same email.
            </p>
          </div>
          {toast && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-green-50 border border-green-200 text-[10px] font-mono font-bold uppercase tracking-wider text-green-700">
              {toast}
            </span>
          )}
        </div>

        <div className="flex flex-col md:flex-row gap-3">
          <input
            type="email"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              if (error) setError("");
            }}
            placeholder="teammate@example.com"
            className="flex-1 px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-[border-color,box-shadow] duration-200 ease-out"
          />
          <button
            onClick={() => addMember.mutate()}
            disabled={!email.trim() || addMember.isPending}
            className="inline-flex items-center justify-center gap-2 px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-700 disabled:opacity-50 transition-[background-color,transform] duration-200 ease-out active:scale-[0.97]"
          >
            {addMember.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <User className="h-4 w-4" />}
            Add User
          </button>
        </div>

        {error && (
          <div className="px-3 py-2 bg-red-50 border border-red-200 rounded-lg text-sm text-red-700">
            {error}
          </div>
        )}

        {isLoading ? (
          <div className="space-y-2">
            {[1, 2].map((i) => (
              <div key={i} className="h-12 rounded-xl bg-vanilla-100 border border-dark-900/5 animate-pulse" />
            ))}
          </div>
        ) : members.length === 0 ? (
          <div className="border-2 border-dashed border-dark-900/10 rounded-xl p-6 text-sm text-dark-600 text-center">
            No members yet.
          </div>
        ) : (
          <div className="space-y-2">
            {members.map((member) => (
              <div
                key={member.email}
                className="flex items-center justify-between gap-3 px-4 py-3 border border-dark-900/10 rounded-xl"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium text-dark-900 truncate">{member.email}</p>
                  <span
                    className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono font-bold uppercase tracking-wider border mt-1 ${
                      member.is_pending
                        ? "bg-amber-50 border-amber-200 text-amber-700"
                        : "bg-sky-50 border-sky-200 text-sky-700"
                    }`}
                  >
                    {member.is_pending ? "Pending signup" : "Active"}
                  </span>
                </div>
                <button
                  onClick={() => removeMember.mutate(member.email)}
                  disabled={removeMember.isPending}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-red-600 border border-red-200 rounded-lg hover:bg-red-50 disabled:opacity-50 transition-[background-color,transform] duration-200 ease-out active:scale-[0.97] shrink-0"
                >
                  {removeMember.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                  Remove
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}


function cleanFilters(f: AnalysisFilters): AnalysisFilters | null {
  const clean: Record<string, unknown> = {};
  if (f.person_distinct_id) clean.person_distinct_id = f.person_distinct_id;
  if (f.visited_url) clean.visited_url = f.visited_url;
  if (f.min_duration_seconds && f.min_duration_seconds > 0) clean.min_duration_seconds = f.min_duration_seconds;
  if (f.has_console_errors) clean.has_console_errors = true;
  const validPpf = f.person_property_filters?.filter((p) => p.key.trim() && p.value.trim());
  if (validPpf && validPpf.length > 0) clean.person_property_filters = validPpf;
  return Object.keys(clean).length > 0 ? (clean as AnalysisFilters) : null;
}

function AnalysisFiltersSection({ projectId }: { projectId: string }) {
  const project = useProject();
  const queryClient = useQueryClient();
  const saved: AnalysisFilters = project?.analysis_filters ?? {};
  const [draft, setDraft] = useState<AnalysisFilters>(saved);
  const [toast, setToast] = useState("");

  useEffect(() => {
    setDraft(project?.analysis_filters ?? {});
  }, [project?.analysis_filters]);

  const hasActiveFilters = useMemo(() => cleanFilters(saved) !== null, [saved]);
  const isDirty = useMemo(() => JSON.stringify(cleanFilters(draft)) !== JSON.stringify(cleanFilters(saved)), [draft, saved]);

  const saveFilters = useMutation({
    mutationFn: () =>
      projectsApi.update(projectId, { analysis_filters: cleanFilters(draft) ?? undefined }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      setToast("Filters saved");
      setTimeout(() => setToast(""), 3000);
    },
  });

  const clearAll = useMutation({
    mutationFn: () =>
      projectsApi.update(projectId, { analysis_filters: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      setDraft({});
      setToast("Filters cleared");
      setTimeout(() => setToast(""), 3000);
    },
  });

  return (
    <section>
      <h2 className="text-lg font-semibold font-sans text-dark-900 mb-4">Analysis Filters</h2>
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm space-y-5">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 shrink-0 flex items-center justify-center w-8 h-8 rounded-[8px] bg-vanilla-100 border border-dark-900/10">
            <Filter className="w-4 h-4 text-dark-600" />
          </div>
          <div className="flex-1">
            <div className="flex items-center gap-2">
              <h3 className="font-semibold text-dark-900 text-sm">Session Filters</h3>
              {hasActiveFilters && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-sky-50 border border-sky-200 text-[10px] font-mono font-bold uppercase tracking-wider text-sky-700">
                  Active
                </span>
              )}
              {toast && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-green-50 border border-green-200 text-[10px] font-mono font-bold uppercase tracking-wider text-green-700">
                  {toast}
                </span>
              )}
            </div>
            <p className="text-xs text-dark-600 mt-0.5 max-w-lg">
              Narrow which PostHog sessions to analyze. Filter by user, URL, duration, or console errors. Filters are applied server-side via HogQL before sessions are fetched.
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {hasActiveFilters && (
              <button
                onClick={() => clearAll.mutate()}
                disabled={clearAll.isPending}
                className="text-xs font-medium text-dark-600 hover:text-dark-900 transition-colors px-2 py-1 rounded-lg hover:bg-vanilla-100 disabled:opacity-50"
              >
                Clear all
              </button>
            )}
            {isDirty && (
              <button
                onClick={() => saveFilters.mutate()}
                disabled={saveFilters.isPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-dark-900 text-white rounded-lg hover:bg-dark-700 disabled:opacity-50 transition-colors"
              >
                {saveFilters.isPending && <Loader2 className="h-3 w-3 animate-spin" />}
                Save
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="flex items-center gap-1.5 text-xs font-mono font-medium text-dark-600 mb-1.5">
              <User className="w-3.5 h-3.5" />
              Person / Distinct ID
            </label>
            <input
              type="text"
              value={draft.person_distinct_id ?? ""}
              onChange={(e) => setDraft({ ...draft, person_distinct_id: e.target.value })}
              placeholder="user@example.com or distinct_id"
              className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
            />
          </div>

          <div>
            <label className="flex items-center gap-1.5 text-xs font-mono font-medium text-dark-600 mb-1.5">
              <Globe className="w-3.5 h-3.5" />
              URL Contains
            </label>
            <input
              type="text"
              value={draft.visited_url ?? ""}
              onChange={(e) => setDraft({ ...draft, visited_url: e.target.value })}
              placeholder="yourdomain.com, /checkout, etc."
              className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
            />
          </div>

          <div>
            <label className="flex items-center gap-1.5 text-xs font-mono font-medium text-dark-600 mb-1.5">
              <Clock className="w-3.5 h-3.5" />
              Min Duration (seconds)
            </label>
            <input
              type="number"
              value={draft.min_duration_seconds ?? ""}
              onChange={(e) => setDraft({ ...draft, min_duration_seconds: e.target.value ? Number(e.target.value) : undefined })}
              placeholder="0"
              className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
            />
          </div>

          <div className="flex items-end">
            <label className="flex items-center gap-2.5 py-2 cursor-pointer">
              <button
                type="button"
                role="switch"
                aria-checked={!!draft.has_console_errors}
                onClick={() => setDraft({ ...draft, has_console_errors: !draft.has_console_errors })}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                  draft.has_console_errors ? "bg-sky-500" : "bg-vanilla-200"
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full bg-white shadow-sm ring-1 ring-dark-900/5 transition-transform ${
                    draft.has_console_errors ? "translate-x-[18px]" : "translate-x-0"
                  }`}
                />
              </button>
              <span className="flex items-center gap-1.5 text-xs font-mono font-medium text-dark-600">
                <AlertCircle className="w-3.5 h-3.5" />
                Only sessions with console errors
              </span>
            </label>
          </div>
        </div>

        <div className="border-t border-dark-900/10 pt-5">
          <div className="flex items-center justify-between mb-3">
            <label className="flex items-center gap-1.5 text-xs font-mono font-medium text-dark-600">
              <Tag className="w-3.5 h-3.5" />
              Person Property Filters
            </label>
            <button
              type="button"
              onClick={() =>
                setDraft({
                  ...draft,
                  person_property_filters: [
                    ...(draft.person_property_filters ?? []),
                    { key: "", value: "" },
                  ],
                })
              }
              className="inline-flex items-center gap-1 text-xs font-medium text-sky-600 hover:text-sky-700 transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              Add filter
            </button>
          </div>
          <p className="text-[11px] text-dark-500 mb-3">
            Filter sessions by person properties in PostHog (e.g. <code className="text-[11px] bg-vanilla-100 px-1 py-0.5 rounded">product_score = P1</code>).
          </p>
          {(draft.person_property_filters ?? []).length === 0 ? (
            <p className="text-xs text-dark-400 italic">No person property filters configured.</p>
          ) : (
            <div className="space-y-2">
              {(draft.person_property_filters ?? []).map((ppf, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <input
                    type="text"
                    value={ppf.key}
                    onChange={(e) => {
                      const updated = [...(draft.person_property_filters ?? [])];
                      updated[idx] = { ...updated[idx], key: e.target.value };
                      setDraft({ ...draft, person_property_filters: updated });
                    }}
                    placeholder="property key"
                    className="flex-1 px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                  />
                  <span className="text-xs text-dark-400 font-mono">=</span>
                  <input
                    type="text"
                    value={ppf.value}
                    onChange={(e) => {
                      const updated = [...(draft.person_property_filters ?? [])];
                      updated[idx] = { ...updated[idx], value: e.target.value };
                      setDraft({ ...draft, person_property_filters: updated });
                    }}
                    placeholder="value"
                    className="flex-1 px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      const updated = (draft.person_property_filters ?? []).filter((_, i) => i !== idx);
                      setDraft({ ...draft, person_property_filters: updated.length > 0 ? updated : undefined });
                    }}
                    className="shrink-0 p-1.5 text-dark-400 hover:text-red-500 transition-colors rounded-lg hover:bg-red-50"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
