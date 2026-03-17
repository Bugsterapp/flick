"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi } from "@/lib/api";
import { Loader2, AlertCircle, ArrowLeft } from "lucide-react";
import Link from "next/link";

export default function NewProjectPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [host, setHost] = useState("https://us.posthog.com");
  const [apiKey, setApiKey] = useState("");
  const [projectId, setProjectId] = useState("");
  const [error, setError] = useState("");

  const create = useMutation({
    mutationFn: () =>
      projectsApi.create({
        name,
        posthog_host: host,
        posthog_api_key: apiKey,
        posthog_project_id: projectId,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      router.push("/dashboard");
    },
    onError: (err: any) => setError(err.message || "Failed to create project"),
  });

  return (
    <div className="min-h-screen bg-vanilla-200 flex flex-col pt-12 items-center px-4 w-full">
      <div className="w-full max-w-[480px]">
        <Link 
          href="/dashboard" 
          className="inline-flex items-center gap-2 text-sm text-dark-600 hover:text-dark-900 transition-colors mb-6 font-medium"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Dashboard
        </Link>

        <div className="bg-white border border-dark-900/10 rounded-2xl p-8 shadow-sm">
          <div className="mb-6">
            <h1 className="text-2xl font-bold font-mono text-dark-900 tracking-tight mb-1">Create New Project</h1>
            <p className="text-sm text-dark-600/80">Set up your project and connect your PostHog account to start analyzing sessions.</p>
          </div>

          {error && (
            <div className="mb-6 bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-600 flex items-start gap-2 font-medium">
              <AlertCircle className="h-5 w-5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-6">
            <div>
              <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                Project Name
              </label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="My Awesome App"
                className="w-full px-4 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-medium"
              />
            </div>

            <div className="pt-5 border-t border-dark-900/10 space-y-5">
              <div className="flex items-center gap-2 mb-1">
                <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
                <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog Credentials</h3>
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                  Host Region
                </label>
                <div className="relative">
                  <select
                    value={host}
                    onChange={(e) => setHost(e.target.value)}
                    className="w-full appearance-none px-4 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all font-medium text-dark-900"
                  >
                    <option value="https://us.posthog.com">US Cloud (us.posthog.com)</option>
                    <option value="https://eu.posthog.com">EU Cloud (eu.posthog.com)</option>
                  </select>
                  <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-4 text-dark-600">
                    <svg className="h-4 w-4 fill-current" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><path d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z"/></svg>
                  </div>
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider">
                    Personal API Key
                  </label>
                  <a href="https://us.posthog.com/settings/user-api-keys" target="_blank" rel="noreferrer" className="text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors">Where is this?</a>
                </div>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="phx_..."
                  className="w-full px-4 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-mono"
                />
                <p className="text-[11px] text-dark-600/70 mt-1.5 font-medium">Needs access to Session Recordings.</p>
              </div>

              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider">
                    Project ID
                  </label>
                  <a href="https://us.posthog.com/settings/project" target="_blank" rel="noreferrer" className="text-xs font-medium text-sky-500 hover:text-sky-600 transition-colors">Where is this?</a>
                </div>
                <input
                  value={projectId}
                  onChange={(e) => setProjectId(e.target.value)}
                  placeholder="12345"
                  className="w-full px-4 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-mono"
                />
              </div>
            </div>

            <div className="pt-2">
              <button
                onClick={() => create.mutate()}
                disabled={create.isPending || !name || !apiKey || !projectId}
                className="w-full py-3 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black active:scale-[0.98] disabled:opacity-50 disabled:active:scale-100 flex items-center justify-center gap-2 transition-all duration-200 ease-out shadow-sm"
              >
                {create.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                Create Project
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
