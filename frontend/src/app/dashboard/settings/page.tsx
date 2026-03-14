"use client";

import { useProject } from "@/lib/project-context";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi, integrations as intApi } from "@/lib/api";
import { useState } from "react";
import {
  Loader2,
  CheckCircle2,
  AlertCircle,
  Plus,
  Trash2,
} from "lucide-react";

function PostHogSettings({ project }: { project: any }) {
  return (
    <div className="space-y-4">
      <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">PostHog Connection</h3>
      <div className="bg-green-100 border border-bugster-dark rounded p-4 flex flex-col gap-3 shadow-[2px_2px_0px_0px_#1A1A1A]">
        <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
          <CheckCircle2 className="h-5 w-5 text-green-600" />
          Connected to PostHog project <strong className="font-mono bg-white px-1.5 py-0.5 rounded border border-bugster-dark">{project.posthog_project_id}</strong>
        </div>
        <div className="grid grid-cols-2 gap-4 text-sm mt-1 pt-3 border-t border-bugster-dark/20">
          <div>
            <span className="text-gray-500 font-mono text-xs uppercase tracking-wider block mb-1">Host</span>
            <span className="font-mono text-bugster-dark font-medium">{project.posthog_host}</span>
          </div>
          <div>
            <span className="text-gray-500 font-mono text-xs uppercase tracking-wider block mb-1">Credentials</span>
            <span className="font-mono text-bugster-dark font-medium">stored securely</span>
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
        <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">{title}</h3>
        <div className="bg-[#FFF] border border-bugster-dark rounded p-4 flex flex-col gap-3 shadow-[2px_2px_0px_0px_#1A1A1A]">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
              Connected to {title}
            </div>
            <button
              onClick={() => remove.mutate()}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-bugster-red text-bugster-red bg-red-50 hover:bg-red-100 rounded transition-colors"
            >
              Disconnect
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">{title}</h3>
        <p className="text-sm text-gray-500 mt-1">{description}</p>
      </div>
      <div className="bg-[#FFF] border border-bugster-dark rounded p-5 shadow-sm space-y-4">
        {fields.map((f) => (
          <div key={f.key}>
            <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
              {f.label}
            </label>
            <input
              type={f.type || "text"}
              placeholder={f.placeholder}
              value={values[f.key] || ""}
              onChange={(e) =>
                setValues((v) => ({ ...v, [f.key]: e.target.value }))
              }
              className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
            />
          </div>
        ))}
        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={() => save.mutate()}
            disabled={save.isPending || fields.some((f) => !values[f.key])}
            className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
          >
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            Connect {title}
          </button>
          {toast && <span className="text-sm font-medium text-green-600 bg-green-50 px-2 py-1 rounded border border-green-200">{toast}</span>}
        </div>
      </div>
    </div>
  );
}

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

const SEVERITY_COLORS: Record<string, string> = {
  critical: "bg-red-100 text-red-700 border-red-300",
  high: "bg-orange-100 text-orange-700 border-orange-300",
  medium: "bg-yellow-100 text-yellow-700 border-yellow-300",
  low: "bg-blue-100 text-blue-700 border-blue-300",
};

const SEVERITY_ACTIVE: Record<string, string> = {
  critical: "bg-red-600 text-white border-red-600",
  high: "bg-orange-600 text-white border-orange-600",
  medium: "bg-yellow-600 text-white border-yellow-600",
  low: "bg-blue-600 text-white border-blue-600",
};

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
        <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Slack</h3>
        <div className="bg-[#FFF] border border-bugster-dark rounded p-4 flex flex-col gap-5 shadow-[2px_2px_0px_0px_#1A1A1A]">
          <div className="flex items-center justify-between border-b border-bugster-dark/10 pb-4">
            <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
              Connected{config.channel ? ` to ${config.channel}` : ""}
            </div>
            <button
              onClick={() => remove.mutate()}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-bugster-red text-bugster-red bg-red-50 hover:bg-red-100 rounded transition-colors"
            >
              Disconnect
            </button>
          </div>

          {/* Auto-notify toggle */}
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-bugster-dark">Auto-notify on analysis</p>
              <p className="text-xs text-gray-500 mt-0.5">
                Automatically send Slack alerts when new issues are found
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={isAutoNotify}
              onClick={() => updateConfig.mutate({ auto_notify: !isAutoNotify })}
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-bugster-dark transition-colors ${
                isAutoNotify ? "bg-bugster-blue" : "bg-bugster-bg"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full border border-bugster-dark bg-white shadow-sm transition-transform ${
                  isAutoNotify ? "translate-x-[18px]" : "translate-x-0"
                }`}
              />
            </button>
          </div>

          {/* Severity picker */}
          {isAutoNotify && (
            <div className="pt-2 border-t border-bugster-dark/10">
              <p className="text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-3">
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
                      className={`px-3 py-1 text-[10px] font-mono font-medium rounded-full border border-bugster-dark uppercase tracking-wider transition-colors ${
                        active ? "bg-bugster-blue text-white shadow-[2px_2px_0px_0px_#1A1A1A]" : "bg-[#FFF] text-bugster-dark hover:bg-bugster-yellow/20"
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
        <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Slack</h3>
        <p className="text-sm text-gray-500 mt-1">
          Send issue notifications to a Slack channel via webhook.
        </p>
      </div>
      <div className="bg-[#FFF] border border-bugster-dark rounded p-5 shadow-sm space-y-4">
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            Webhook URL
          </label>
          <input
            type="text"
            placeholder="https://hooks.slack.com/services/..."
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            Channel (optional)
          </label>
          <input
            type="text"
            placeholder="#ux-issues"
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
          />
        </div>
        
        <label className="flex items-center gap-3 text-sm text-bugster-dark cursor-pointer mt-2 bg-bugster-bg p-3 border border-bugster-dark/20 rounded">
          <input
            type="checkbox"
            checked={autoNotify}
            onChange={(e) => setAutoNotify(e.target.checked)}
            className="w-4 h-4 rounded border-bugster-dark text-bugster-blue focus:ring-bugster-blue"
          />
          <span className="font-medium">Enable auto-notify on analysis completion</span>
        </label>
        
        {autoNotify && (
          <div className="pt-2">
            <p className="text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-3">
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
                    className={`px-3 py-1 text-[10px] font-mono font-medium rounded-full border border-bugster-dark uppercase tracking-wider transition-colors ${
                      active ? "bg-bugster-blue text-white shadow-[2px_2px_0px_0px_#1A1A1A]" : "bg-[#FFF] text-bugster-dark hover:bg-bugster-yellow/20"
                    }`}
                  >
                    {sev}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={() => save.mutate()}
            disabled={save.isPending || !webhookUrl}
            className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
          >
            {save.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            Connect Slack
          </button>
          {toast && <span className="text-sm font-medium text-green-600 bg-green-50 px-2 py-1 rounded border border-green-200">{toast}</span>}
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
    <div className="space-y-5">
      <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Create New Project</h3>
      {error && (
        <div className="bg-red-50 border border-bugster-red rounded p-3 text-sm text-bugster-red flex items-center gap-2 font-medium">
          <AlertCircle className="h-4 w-4" />
          {error}
        </div>
      )}
      <div className="space-y-4">
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            Project Name
          </label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="My App"
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            PostHog Host
          </label>
          <select
            value={host}
            onChange={(e) => setHost(e.target.value)}
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all"
          >
            <option value="https://us.posthog.com">US Cloud (us.posthog.com)</option>
            <option value="https://eu.posthog.com">EU Cloud (eu.posthog.com)</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            PostHog Personal API Key
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="phx_..."
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
          />
        </div>
        <div>
          <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
            PostHog Project ID
          </label>
          <input
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            placeholder="12345"
            className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all placeholder:text-gray-400"
          />
        </div>
      </div>
      <button
        onClick={() => create.mutate()}
        disabled={create.isPending || !name || !apiKey || !projectId}
        className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
      >
        {create.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
        Create Project
      </button>
    </div>
  );
}

export default function SettingsPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [showNew, setShowNew] = useState(false);

  return (
    <div className="max-w-2xl mx-auto py-8 px-6 space-y-8">
      <div className="flex items-center justify-between border-b border-bugster-dark pb-6 mb-2">
        <h1 className="text-2xl font-bold font-mono text-bugster-dark tracking-tight">Settings</h1>
        <button
          onClick={() => setShowNew(!showNew)}
          className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium border border-bugster-dark rounded bg-[#FFF] text-bugster-dark hover:bg-bugster-yellow/20 transition-colors shadow-sm"
        >
          <Plus className="h-4 w-4" />
          New Project
        </button>
      </div>

      {showNew && (
        <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
          <NewProjectForm
            onCreated={() => {
              setShowNew(false);
              queryClient.invalidateQueries({ queryKey: ["projects"] });
              window.dispatchEvent(new Event("projects:changed"));
            }}
          />
        </div>
      )}

      {project && (
        <div className="space-y-6">
          <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
            <PostHogSettings project={project} />
          </div>

          <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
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

          <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
            <SlackIntegrationForm projectId={project.id} />
          </div>
        </div>
      )}
    </div>
  );
}
