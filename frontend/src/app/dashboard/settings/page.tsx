"use client";

import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi } from "@/lib/api";
import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Loader2,
  Trash2,
  AlertTriangle,
  Blocks,
} from "lucide-react";
import {
  PostHogIntegrationOAuth,
  LinearIntegrationOAuth,
  SlackIntegrationOAuth,
} from "@/components/IntegrationCards";

export default function SettingsPage() {
  const { isAdmin } = useDashboardAuth();
  const project = useProject();
  const queryClient = useQueryClient();
  const router = useRouter();
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const deleteProject = useMutation({
    mutationFn: () => projectsApi.delete(project?.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      router.push("/dashboard");
    },
  });

  const toggleReview = useMutation({
    mutationFn: (enabled: boolean) =>
      projectsApi.update(project?.id, { review_required: enabled }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
    },
  });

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
          <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-dark-900 text-sm">Review Mode</h3>
                <p className="text-xs text-dark-600 mt-0.5 max-w-md">
                  When enabled, detected issues go through a review queue before becoming visible. You can approve or reject each issue individually.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={!!project.review_required}
                onClick={() => toggleReview.mutate(!project.review_required)}
                disabled={toggleReview.isPending}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors disabled:opacity-50 ${
                  project.review_required ? "bg-sky-500" : "bg-vanilla-200"
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full bg-white shadow-sm ring-1 ring-dark-900/5 transition-transform ${
                    project.review_required ? "translate-x-[18px]" : "translate-x-0"
                  }`}
                />
              </button>
            </div>
          </div>
          <div className="bg-white border border-red-200 rounded-2xl p-6 shadow-sm">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold text-dark-900 text-sm">Delete Project</h3>
                <p className="text-xs text-dark-600 mt-0.5 max-w-md">
                  Permanently delete this project and all of its associated data, including issues and configurations. This action cannot be undone.
                </p>
              </div>
              {!deleteConfirm ? (
                <button
                  onClick={() => setDeleteConfirm(true)}
                  className="px-4 py-2 bg-white text-red-600 border border-red-200 text-sm font-semibold rounded-xl hover:bg-red-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
                >
                  <Trash2 className="h-4 w-4" />
                  Delete Project
                </button>
              ) : (
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => setDeleteConfirm(false)}
                    disabled={isDeleting}
                    className="px-4 py-2 bg-white text-dark-600 border border-dark-900/10 text-sm font-semibold rounded-xl hover:bg-vanilla-100 disabled:opacity-50 transition-all duration-200 ease-out active:scale-[0.97]"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={() => {
                      setIsDeleting(true);
                      deleteProject.mutate(undefined, {
                        onError: () => setIsDeleting(false)
                      });
                    }}
                    disabled={isDeleting}
                    className="px-4 py-2 bg-red-600 text-white text-sm font-semibold rounded-xl hover:bg-red-700 disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
                  >
                    {isDeleting ? <Loader2 className="h-4 w-4 animate-spin" /> : <AlertTriangle className="h-4 w-4" />}
                    Confirm Delete
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {isAdmin && (
        <section>
          <h2 className="text-lg font-semibold font-sans text-dark-900 mb-4">Integrations</h2>
          <div className="space-y-4">
            <PostHogIntegrationOAuth project={project} />
            <LinearIntegrationOAuth projectId={project.id} />
            <SlackIntegrationOAuth projectId={project.id} />
          </div>
        </section>
      )}

      {!isAdmin && (
        <section>
          <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
            <p className="text-sm text-dark-600 mb-4">
              Manage PostHog, Linear, and Slack in the Integrations page.
            </p>
            <Link
              href="/dashboard/integrations"
              className="inline-flex items-center gap-2 px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black transition-colors"
            >
              <Blocks className="h-4 w-4" />
              Open Integrations
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
