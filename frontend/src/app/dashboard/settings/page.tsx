"use client";

import { useState } from "react";
import { useProject } from "@/lib/project-context";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi, integrations as intApi } from "@/lib/api";
import {
  Loader2,
  CheckCircle2,
  AlertCircle,
  Plus,
} from "lucide-react";
import { Button } from "@/components/landing/ui/button";
import { FadeIn, StaggerContainer, StaggerItem } from "@/components/landing/ui/fade-in";
import { cn } from "@/lib/utils";

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

function PostHogSettings({ project }: { project: any }) {
  return (
    <div className="space-y-4">
      <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog Connection</h3>
      <div className="bg-vanilla-100 border border-dark-900/10 rounded-[12px] p-5 flex flex-col gap-3 shadow-sm">
        <div className="flex items-center gap-2 text-sm text-dark-900 font-medium">
          <CheckCircle2 className="h-5 w-5 text-green-500" />
          Connected to PostHog project <strong className="font-mono bg-white px-2 py-1 rounded border border-dark-900/10 shadow-sm ml-1">{project.posthog_project_id}</strong>
        </div>
        <div className="grid grid-cols-2 gap-4 text-sm mt-2 pt-4 border-t border-dark-900/10">
          <div>
            <span className="text-dark-600 font-mono text-[10px] uppercase tracking-wider block mb-1">Host</span>
            <span className="font-mono text-dark-900 font-bold">{project.posthog_host}</span>
          </div>
          <div>
            <span className="text-dark-600 font-mono text-[10px] uppercase tracking-wider block mb-1">Credentials</span>
            <span className="font-mono text-dark-900 font-bold">stored securely</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function IntegrationForm({
  projectId,
  type,
  title,
  description,
  fields,
}: {
  projectId: string;
  type: string;
  title: string;
  description: string;
  fields: { key: string; label: string; placeholder: string; type?: string }[];
}) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>({});
  const [toast, setToast] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const existing = integrations?.find((i: any) => i.type === type);

  const save = useMutation({
    mutationFn: () => intApi.save(projectId, type, values),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setToast("Saved!");
      setTimeout(() => setToast(""), 3000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const remove = useMutation({
    mutationFn: () => intApi.delete(projectId, type),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setValues({});
    },
  });

  if (existing) {
    return (
      <div className="space-y-4">
        <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">{title}</h3>
        <div className="bg-vanilla-100 border border-dark-900/10 rounded-[12px] p-5 flex flex-col gap-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm text-dark-900 font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-500" />
              Connected to {title}
            </div>
            <Button disableScramble variant="outline" size="small" className="!text-red-500 hover:!bg-red-50 !border-red-200" onClick={() => remove.mutate()}>
              Disconnect
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">{title}</h3>
        <p className="text-sm text-dark-600 mt-1 font-sans">{description}</p>
      </div>
      <div className="bg-vanilla-100 border border-dark-900/10 rounded-[16px] p-6 space-y-4 shadow-sm">
        {fields.map((f) => (
          <div key={f.key}>
            <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
              {f.label}
            </label>
            <input
              type={f.type || "text"}
              placeholder={f.placeholder}
              value={values[f.key] || ""}
              onChange={(e) =>
                setValues((v) => ({ ...v, [f.key]: e.target.value }))
              }
              className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
            />
          </div>
        ))}
        <div className="flex items-center gap-3 pt-4">
          <Button
            disableScramble
            variant="accent"
            size="default"
            onClick={() => save.mutate()}
            disabled={save.isPending || fields.some((f) => !values[f.key])}
          >
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
            Connect {title}
          </Button>
          {toast && <span className="text-sm font-medium font-sans text-green-600 bg-green-50 px-3 py-1.5 rounded-lg border border-green-200">{toast}</span>}
        </div>
      </div>
    </div>
  );
}

function SlackIntegrationForm({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [webhookUrl, setWebhookUrl] = useState("");
  const [channel, setChannel] = useState("");
  const [autoNotify, setAutoNotify] = useState(false);
  const [notifySeverities, setNotifySeverities] = useState<string[]>(["critical", "high"]);
  const [toast, setToast] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const existing = integrations?.find((i: any) => i.type === "slack");
  const config = existing?.config || {};

  const save = useMutation({
    mutationFn: () =>
      intApi.save(projectId, "slack", {
        webhook_url: webhookUrl,
        channel,
        auto_notify: autoNotify,
        notify_severities: notifySeverities,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setToast("Saved!");
      setTimeout(() => setToast(""), 3000);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const updateConfig = useMutation({
    mutationFn: (patch: Record<string, any>) =>
      intApi.save(projectId, "slack", { ...config, ...patch }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const remove = useMutation({
    mutationFn: () => intApi.delete(projectId, "slack"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
      setWebhookUrl("");
      setChannel("");
      setAutoNotify(false);
      setNotifySeverities(["critical", "high"]);
    },
  });

  const toggleSeverity = (sev: string) => {
    const current = config.notify_severities || notifySeverities;
    const next = current.includes(sev)
      ? current.filter((s: string) => s !== sev)
      : [...current, sev];
    if (existing) {
      updateConfig.mutate({ notify_severities: next });
    } else {
      setNotifySeverities(next);
    }
  };

  if (existing) {
    const currentSeverities: string[] = config.notify_severities || ["critical", "high"];
    const isAutoNotify = !!config.auto_notify;

    return (
      <div className="space-y-4">
        <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">Slack</h3>
        <div className="bg-vanilla-100 border border-dark-900/10 rounded-[12px] p-5 flex flex-col gap-5 shadow-sm">
          <div className="flex items-center justify-between border-b border-dark-900/10 pb-4">
            <div className="flex items-center gap-2 text-sm text-dark-900 font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-500" />
              Connected{config.channel ? ` to ${config.channel}` : ""}
            </div>
            <Button disableScramble variant="outline" size="small" className="!text-red-500 hover:!bg-red-50 !border-red-200" onClick={() => remove.mutate()}>
              Disconnect
            </Button>
          </div>

          {/* Auto-notify toggle */}
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-bold font-sans text-dark-900">Auto-notify on analysis</p>
              <p className="text-xs text-dark-600 mt-0.5 font-sans">
                Automatically send Slack alerts when new issues are found
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={isAutoNotify}
              onClick={() => updateConfig.mutate({ auto_notify: !isAutoNotify })}
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-[1.5px] border-[#050505] transition-colors ${
                isAutoNotify ? "bg-sky-500" : "bg-white"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-4 w-4 mt-[1.5px] ml-[2px] rounded-full bg-[#050505] shadow-sm transition-transform ${
                  isAutoNotify ? "translate-x-[18px]" : "translate-x-0"
                }`}
              />
            </button>
          </div>

          {/* Severity picker */}
          {isAutoNotify && (
            <div className="pt-4 border-t border-dark-900/10">
              <p className="text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
                Notify for severities
              </p>
              <div className="flex gap-2 flex-wrap">
                {SEVERITIES.map((sev) => {
                  const active = currentSeverities.includes(sev);
                  return (
                    <button
                      key={sev}
                      type="button"
                      onClick={() => toggleSeverity(sev)}
                      className={`px-3 py-1 text-[10px] font-mono font-bold rounded-[6px] border-[1.5px] uppercase tracking-wider transition-colors ${
                        active ? "bg-sky-500 text-dark-900 border-[#050505]" : "bg-white text-dark-600 border-dark-900/20 hover:border-dark-900/50"
                      }`}
                    >
                      {sev}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">Slack</h3>
        <p className="text-sm text-dark-600 mt-1 font-sans">
          Send issue notifications to a Slack channel via webhook.
        </p>
      </div>
      <div className="bg-vanilla-100 border border-dark-900/10 rounded-[16px] p-6 shadow-sm space-y-5">
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            Webhook URL
          </label>
          <input
            type="text"
            placeholder="https://hooks.slack.com/services/..."
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            Channel (optional)
          </label>
          <input
            type="text"
            placeholder="#ux-issues"
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          />
        </div>
        
        <label className="flex items-center gap-3 text-sm font-sans text-dark-900 cursor-pointer mt-4 bg-white p-3 border border-dark-900/10 rounded-[10px]">
          <input
            type="checkbox"
            checked={autoNotify}
            onChange={(e) => setAutoNotify(e.target.checked)}
            className="w-4 h-4 rounded border-dark-900/20 text-sky-500 focus:ring-sky-500/50 accent-sky-500"
          />
          <span className="font-medium">Enable auto-notify on analysis completion</span>
        </label>
        
        {autoNotify && (
          <div className="pt-4">
            <p className="text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-3">
              Notify for severities
            </p>
            <div className="flex gap-2 flex-wrap">
              {SEVERITIES.map((sev) => {
                const active = notifySeverities.includes(sev);
                return (
                  <button
                    key={sev}
                    type="button"
                    onClick={() => toggleSeverity(sev)}
                    className={`px-3 py-1 text-[10px] font-mono font-bold rounded-[6px] border-[1.5px] uppercase tracking-wider transition-colors ${
                      active ? "bg-sky-500 text-dark-900 border-[#050505]" : "bg-white text-dark-600 border-dark-900/20 hover:border-dark-900/50"
                    }`}
                  >
                    {sev}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div className="flex items-center gap-3 pt-4 border-t border-dark-900/10">
          <Button
            disableScramble
            variant="accent"
            size="default"
            onClick={() => save.mutate()}
            disabled={save.isPending || !webhookUrl}
          >
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
            Connect Slack
          </Button>
          {toast && <span className="text-sm font-medium font-sans text-green-600 bg-green-50 px-3 py-1.5 rounded-lg border border-green-200">{toast}</span>}
        </div>
      </div>
    </div>
  );
}

function NewProjectForm({ onCreated }: { onCreated: () => void }) {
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
      onCreated();
      setName("");
      setApiKey("");
      setProjectId("");
    },
    onError: (err: any) => setError(err.message),
  });

  return (
    <div className="space-y-6">
      <h3 className="font-bold font-mono text-dark-900 uppercase tracking-wider text-sm">Create New Project</h3>
      {error && (
        <div className="bg-red-50 border border-red-200 rounded-[10px] p-3 text-sm text-red-600 flex items-center gap-2 font-medium font-sans">
          <AlertCircle className="h-4 w-4" />
          {error}
        </div>
      )}
      <div className="space-y-4">
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            Project Name
          </label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="My App"
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            PostHog Host
          </label>
          <select
            value={host}
            onChange={(e) => setHost(e.target.value)}
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          >
            <option value="https://us.posthog.com">US Cloud (us.posthog.com)</option>
            <option value="https://eu.posthog.com">EU Cloud (eu.posthog.com)</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            PostHog Personal API Key
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="phx_..."
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-bold text-dark-900 uppercase tracking-wider mb-2">
            PostHog Project ID
          </label>
          <input
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            placeholder="12345"
            className="w-full px-4 py-2.5 border-[1.5px] border-dark-900/10 rounded-[10px] bg-white text-sm font-sans text-dark-900 focus:ring-2 focus:ring-sky-500/50 outline-none transition-shadow"
          />
        </div>
      </div>
      <Button
        disableScramble
        variant="accent"
        onClick={() => create.mutate()}
        disabled={create.isPending || !name || !apiKey || !projectId}
        className="w-full sm:w-auto"
      >
        {create.isPending && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
        Create Project
      </Button>
    </div>
  );
}

export default function SettingsPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState("general");
  const [showNew, setShowNew] = useState(false);

  const tabs = [
    { id: "general", label: "General" },
    { id: "integrations", label: "Integrations" },
  ];

  return (
    <div className="flex-1 p-6 md:p-10 max-w-[1200px] w-full mx-auto">
      <div className="flex items-center justify-between mb-10">
        <div>
          <h1 className="font-mono text-3xl font-bold tracking-tight text-dark-900">Settings</h1>
          <p className="font-sans text-dark-600 mt-1">Manage your workspace and developer settings.</p>
        </div>
        <Button
          disableScramble
          variant="outline"
          onClick={() => setShowNew(!showNew)}
          className="gap-2 bg-white"
        >
          <Plus className="h-4 w-4" />
          New Project
        </Button>
      </div>

      {showNew && (
        <div className="mb-8">
          <div className="p-6 sm:p-8 bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm max-w-xl">
            <NewProjectForm
              onCreated={() => {
                setShowNew(false);
                queryClient.invalidateQueries({ queryKey: ["projects"] });
                window.dispatchEvent(new Event("projects:changed"));
              }}
            />
          </div>
        </div>
      )}

      {project && !showNew && (
        <div className="flex flex-col md:flex-row gap-10 items-start">
          
          {/* Settings Navigation */}
          <div className="w-full md:w-[200px] shrink-0">
            <nav className="flex flex-row md:flex-col gap-2 overflow-x-auto pb-4 md:pb-0">
              {tabs.map((tab) => (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={cn(
                    "text-left px-4 py-2.5 rounded-lg font-sans text-sm font-medium transition-colors whitespace-nowrap border-[1px]",
                    activeTab === tab.id
                      ? "bg-white border-dark-900/10 text-dark-900 shadow-sm"
                      : "border-transparent text-dark-600 hover:bg-dark-900/5 hover:text-dark-900"
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </nav>
          </div>

          {/* Content Area */}
          <div className="flex-1 w-full max-w-[800px]">
            <FadeIn key={activeTab}>
              
              {activeTab === "general" && (
                <div className="space-y-8">
                  <div className="p-6 sm:p-8 bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm">
                    <h2 className="font-mono text-xl font-bold text-dark-900 mb-6 pb-4 border-b border-dark-900/10">Workspace Settings</h2>
                    <form className="space-y-6 max-w-md" onSubmit={(e) => e.preventDefault()}>
                      <div className="space-y-2">
                        <label className="block font-sans text-sm font-medium text-dark-600 ml-1">Workspace Name</label>
                        <input 
                          type="text" 
                          defaultValue={project.name}
                          className="w-full bg-vanilla-100 border-[1.5px] border-dark-900/10 rounded-[10px] px-4 py-2.5 font-sans font-medium text-dark-900 focus:outline-none focus:border-sky-500 transition-colors"
                        />
                      </div>
                      <div className="space-y-2">
                        <label className="block font-sans text-sm font-medium text-dark-600 ml-1">Workspace ID</label>
                        <div className="flex gap-2">
                          <input 
                            type="text" 
                            defaultValue={project.id}
                            readOnly
                            className="w-full bg-vanilla-200 border-[1px] border-transparent rounded-[10px] px-4 py-2.5 font-mono text-sm text-dark-600 cursor-not-allowed"
                          />
                          <Button disableScramble variant="outline" className="shrink-0 !rounded-[10px] !py-2.5 !px-4">Copy</Button>
                        </div>
                      </div>
                      <Button disableScramble size="large" variant="accent" className="w-full sm:w-auto mt-4 !rounded-[10px]">Save Changes</Button>
                    </form>
                  </div>

                  <div className="p-6 sm:p-8 bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm">
                    <PostHogSettings project={project} />
                  </div>

                  <div className="p-6 sm:p-8 bg-white border-[1px] border-red-200 rounded-[20px] shadow-sm">
                    <h2 className="font-mono text-xl font-bold text-red-500 mb-2">Danger Zone</h2>
                    <p className="font-sans text-sm text-dark-600 mb-6">Permanently delete this workspace and all associated data. This action cannot be undone.</p>
                    <Button disableScramble variant="outline" className="!text-red-500 !border-red-200 hover:!bg-red-50 !rounded-[10px]">Delete Workspace</Button>
                  </div>
                </div>
              )}

              {activeTab === "integrations" && (
                <div className="space-y-8">
                  <div className="p-6 sm:p-8 bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm">
                    <IntegrationForm
                      projectId={project.id}
                      type="linear"
                      title="Linear"
                      description="Create issues in Linear directly from detected UX problems."
                      fields={[
                        {
                          key: "api_key",
                          label: "API Key",
                          placeholder: "lin_api_...",
                          type: "password",
                        },
                        {
                          key: "team_id",
                          label: "Team ID",
                          placeholder: "Linear team UUID",
                        },
                      ]}
                    />
                  </div>

                  <div className="p-6 sm:p-8 bg-white border-[1px] border-dark-900/10 rounded-[20px] shadow-sm">
                    <SlackIntegrationForm projectId={project.id} />
                  </div>
                </div>
              )}

            </FadeIn>
          </div>
        </div>
      )}
    </div>
  );
}
