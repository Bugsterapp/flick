"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi } from "@/lib/api";
import { Loader2, AlertCircle, ArrowLeft, ArrowRight, Check, Key, ExternalLink, ChevronDown } from "lucide-react";
import Link from "next/link";

export default function NewProjectPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [step, setStep] = useState(1);
  const [name, setName] = useState("");
  const [host, setHost] = useState("https://us.posthog.com");
  const [apiKey, setApiKey] = useState("");
  const [projectId, setProjectId] = useState("");
  const [error, setError] = useState("");
  const [missingScopes, setMissingScopes] = useState<string[]>([]);

  const create = useMutation({
    mutationFn: () =>
      projectsApi.create({
        name,
        posthog_host: host,
        posthog_api_key: apiKey,
        posthog_project_id: projectId,
      }),
    onSuccess: async () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      window.dispatchEvent(new Event("projects:changed"));
      await new Promise<void>((resolve) => {
        const onLoaded = () => {
          window.removeEventListener("projects:loaded", onLoaded);
          resolve();
        };
        window.addEventListener("projects:loaded", onLoaded);
        setTimeout(onLoaded, 5000);
      });
      router.push("/dashboard");
    },
    onError: (err: any) => {
      const detail = err?.detail;
      if (typeof detail === "object" && Array.isArray(detail?.missing_scopes)) {
        setMissingScopes(detail.missing_scopes);
        setError(detail.message || "Your PostHog API key is missing required permissions.");
      } else {
        setMissingScopes([]);
        setError(err.message || "Failed to create project");
      }
    },
  });

  const handleNext = () => {
    if (step === 1 && name.trim()) {
      setStep(2);
    }
  };

  return (
    <div className="min-h-screen bg-vanilla-100 flex flex-col pt-16 items-center px-4 w-full">
      <div className="w-full max-w-[540px]">
        {/* Progress indicator */}
        <div className="flex items-center justify-between mb-8 px-2">
          <div className="flex items-center gap-3">
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors ${step >= 1 ? 'bg-dark-900 text-white' : 'bg-gray-200 text-dark-600'}`}>
              {step > 1 ? <Check className="w-4 h-4" /> : '1'}
            </div>
            <span className={`text-sm font-medium ${step >= 1 ? 'text-dark-900' : 'text-dark-600'}`}>Project Details</span>
          </div>
          <div className={`h-px flex-1 mx-4 transition-colors ${step > 1 ? 'bg-dark-900' : 'bg-dark-900/10'}`} />
          <div className="flex items-center gap-3">
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors ${step >= 2 ? 'bg-dark-900 text-white' : 'bg-gray-200 text-dark-600'}`}>
              2
            </div>
            <span className={`text-sm font-medium ${step >= 2 ? 'text-dark-900' : 'text-dark-600'}`}>Connect PostHog</span>
          </div>
        </div>

        <div className="bg-white border border-dark-900/10 rounded-2xl p-8 shadow-sm">
          {error && (
            <div className="mb-6 bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-600 font-medium">
              <div className="flex items-start gap-2">
                <AlertCircle className="h-5 w-5 shrink-0" />
                <span>{error}</span>
              </div>
              {missingScopes.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5 ml-7">
                  {missingScopes.map((scope) => (
                    <span
                      key={scope}
                      className="px-2 py-0.5 text-[11px] font-mono font-medium rounded-md bg-red-100 text-red-700 border border-red-300"
                    >
                      {scope}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {step === 1 && (
            <div className="space-y-6 animate-in fade-in slide-in-from-right-4 duration-300">
              <div>
                <h1 className="text-2xl font-semibold font-sans text-dark-900 tracking-tight mb-2">Name your project</h1>
                <p className="text-sm text-dark-600">What application are we tracking? You can always change this later.</p>
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                  Project Name
                </label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleNext()}
                  placeholder="My Awesome App"
                  autoFocus
                  className="w-full px-4 py-3 border border-dark-900/10 rounded-xl bg-vanilla-100 text-base focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-medium text-dark-900"
                />
              </div>

              <div className="pt-4 flex items-center justify-between">
                <Link 
                  href="/dashboard" 
                  className="text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
                >
                  Cancel
                </Link>
                <button
                  onClick={handleNext}
                  disabled={!name.trim()}
                  className="px-6 py-2.5 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black active:scale-[0.97] disabled:opacity-50 disabled:active:scale-100 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm"
                >
                  Continue
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-6 animate-in fade-in slide-in-from-right-4 duration-300">
              <div>
                <h1 className="text-2xl font-semibold font-sans text-dark-900 tracking-tight mb-2">Connect PostHog</h1>
                <p className="text-sm text-dark-600">Bugster uses your PostHog Session Replay data to automatically detect bugs. We need read access to your session recordings.</p>
              </div>

              {/* Instructions Panel */}
              <div className="bg-vanilla-100/50 border border-dark-900/10 rounded-xl p-4 space-y-4">
                <h3 className="font-mono text-xs font-bold text-dark-900 uppercase tracking-wider flex items-center gap-2">
                  <Key className="w-3.5 h-3.5" /> How to get your API Key
                </h3>
                <ol className="text-sm text-dark-600 space-y-2 list-decimal list-inside ml-1 marker:text-dark-900/50 marker:font-medium">
                  <li>Go to your PostHog <a href="https://us.posthog.com/settings/user-api-keys" target="_blank" rel="noreferrer" className="text-sky-500 hover:text-sky-600 font-medium inline-flex items-center gap-0.5">Settings &rarr; Personal API Keys <ExternalLink className="w-3 h-3" /></a></li>
                  <li>Click <strong>Create personal API key</strong></li>
                  <li>Enable the following scopes (see list below)</li>
                  <li>Copy the key and paste it below. Also grab your Project ID from <a href="https://us.posthog.com/settings/project" target="_blank" rel="noreferrer" className="text-sky-500 hover:text-sky-600 font-medium inline-flex items-center gap-0.5">Project Settings <ExternalLink className="w-3 h-3" /></a></li>
                </ol>

                <div className="bg-white border border-dark-900/10 rounded-lg p-3 space-y-2">
                  <p className="text-[11px] font-mono font-semibold text-dark-900 uppercase tracking-wider">Required Scopes</p>
                  <div className="space-y-1.5">
                    {[
                      { scope: "session_recording", level: "Read", hint: "Access your session replays and snapshot data" },
                      { scope: "query", level: "Read", hint: "Run queries to extract session events" },
                      { scope: "sharing_configuration", level: "Write", hint: "Generate embeddable replay links to show you exactly where issues occur" },
                    ].map((item) => (
                      <div key={item.scope} className="flex items-start gap-2">
                        <span className="px-2 py-0.5 text-[11px] font-mono font-medium rounded-md bg-sky-50 text-sky-700 border border-sky-200 shrink-0">
                          {item.scope} &rarr; {item.level}
                        </span>
                        <span className="text-[11px] text-dark-600/70 pt-0.5">{item.hint}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                    Host Region
                  </label>
                  <div className="relative">
                    <select
                      value={host}
                      onChange={(e) => setHost(e.target.value)}
                      className="w-full appearance-none px-4 py-3 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all font-medium text-dark-900"
                    >
                      <option value="https://us.posthog.com">US Cloud (us.posthog.com)</option>
                      <option value="https://eu.posthog.com">EU Cloud (eu.posthog.com)</option>
                    </select>
                    <div className="pointer-events-none absolute inset-y-0 right-0 flex items-center px-4 text-dark-600">
                      <ChevronDown className="h-4 w-4" />
                    </div>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                    Personal API Key
                  </label>
                  <input
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="phx_..."
                    className="w-full px-4 py-3 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-mono"
                  />
                </div>

                <div>
                  <label className="block text-xs font-mono font-semibold text-dark-900 uppercase tracking-wider mb-2">
                    Project ID
                  </label>
                  <input
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    placeholder="12345"
                    className="w-full px-4 py-3 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all placeholder:text-dark-600/40 font-mono"
                  />
                </div>
              </div>

              <div className="pt-4 flex items-center justify-between">
                <button
                  onClick={() => setStep(1)}
                  className="text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors flex items-center gap-1"
                >
                  <ArrowLeft className="w-4 h-4" />
                  Back
                </button>
                <button
                  onClick={() => create.mutate()}
                  disabled={create.isPending || !apiKey || !projectId}
                  className="px-6 py-2.5 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black active:scale-[0.98] disabled:opacity-50 disabled:active:scale-100 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm"
                >
                  {create.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                  Finish & Create
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
