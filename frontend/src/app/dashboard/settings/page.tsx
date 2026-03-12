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
      <h3 className="font-semibold text-gray-900">PostHog Connection</h3>
      <div className="bg-green-50 border border-green-200 rounded-lg p-3 flex items-center gap-2 text-sm text-green-700">
        <CheckCircle2 className="h-4 w-4" />
        Connected to PostHog project <strong>{project.posthog_project_id}</strong>
      </div>
      <div className="grid grid-cols-2 gap-4 text-sm">
        <div>
          <span className="text-gray-500">Host:</span>{" "}
          <span className="font-mono">{project.posthog_host}</span>
        </div>
        <div>
          <span className="text-gray-500">API Key:</span>{" "}
          <span className="font-mono">
            {project.posthog_api_key?.slice(0, 8)}...
          </span>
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
      <div className="space-y-3">
        <h3 className="font-semibold text-gray-900">{title}</h3>
        <div className="bg-green-50 border border-green-200 rounded-lg p-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm text-green-700">
            <CheckCircle2 className="h-4 w-4" />
            Connected
          </div>
          <button
            onClick={() => remove.mutate()}
            className="text-xs text-red-600 hover:text-red-800 flex items-center gap-1"
          >
            <Trash2 className="h-3 w-3" /> Disconnect
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div>
        <h3 className="font-semibold text-gray-900">{title}</h3>
        <p className="text-sm text-gray-500 mt-0.5">{description}</p>
      </div>
      {fields.map((f) => (
        <div key={f.key}>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            {f.label}
          </label>
          <input
            type={f.type || "text"}
            placeholder={f.placeholder}
            value={values[f.key] || ""}
            onChange={(e) =>
              setValues((v) => ({ ...v, [f.key]: e.target.value }))
            }
            className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
          />
        </div>
      ))}
      <div className="flex items-center gap-3">
        <button
          onClick={() => save.mutate()}
          disabled={save.isPending || fields.some((f) => !values[f.key])}
          className="px-4 py-2 bg-gray-900 text-white text-sm rounded-lg hover:bg-gray-800 disabled:opacity-50 flex items-center gap-2"
        >
          {save.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Save
        </button>
        {toast && <span className="text-sm text-green-600">{toast}</span>}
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
        <h3 className="font-semibold text-gray-900">Slack</h3>
        <div className="bg-green-50 border border-green-200 rounded-lg p-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm text-green-700">
            <CheckCircle2 className="h-4 w-4" />
            Connected{config.channel ? ` to ${config.channel}` : ""}
          </div>
          <button
            onClick={() => remove.mutate()}
            className="text-xs text-red-600 hover:text-red-800 flex items-center gap-1"
          >
            <Trash2 className="h-3 w-3" /> Disconnect
          </button>
        </div>

        {/* Auto-notify toggle */}
        <div className="flex items-center justify-between">
          <div>
            <p className="text-sm font-medium text-gray-700">Auto-notify on analysis</p>
            <p className="text-xs text-gray-500">
              Automatically send Slack alerts when new issues are found
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={isAutoNotify}
            onClick={() => updateConfig.mutate({ auto_notify: !isAutoNotify })}
            className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
              isAutoNotify ? "bg-blue-600" : "bg-gray-200"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow ring-0 transition-transform ${
                isAutoNotify ? "translate-x-5" : "translate-x-0"
              }`}
            />
          </button>
        </div>

        {/* Severity picker */}
        {isAutoNotify && (
          <div>
            <p className="text-sm font-medium text-gray-700 mb-2">
              Notify for severities
            </p>
            <div className="flex gap-2">
              {SEVERITIES.map((sev) => {
                const active = currentSeverities.includes(sev);
                return (
                  <button
                    key={sev}
                    type="button"
                    onClick={() => toggleSeverity(sev)}
                    className={`px-3 py-1 text-xs font-medium rounded-full border transition-colors ${
                      active ? SEVERITY_ACTIVE[sev] : SEVERITY_COLORS[sev]
                    }`}
                  >
                    {sev.charAt(0).toUpperCase() + sev.slice(1)}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div>
        <h3 className="font-semibold text-gray-900">Slack</h3>
        <p className="text-sm text-gray-500 mt-0.5">
          Send issue notifications to a Slack channel via webhook.
        </p>
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Webhook URL
        </label>
        <input
          type="text"
          placeholder="https://hooks.slack.com/services/..."
          value={webhookUrl}
          onChange={(e) => setWebhookUrl(e.target.value)}
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Channel (optional)
        </label>
        <input
          type="text"
          placeholder="#ux-issues"
          value={channel}
          onChange={(e) => setChannel(e.target.value)}
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
      </div>
      <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
        <input
          type="checkbox"
          checked={autoNotify}
          onChange={(e) => setAutoNotify(e.target.checked)}
          className="rounded border-gray-300"
        />
        Enable auto-notify on analysis completion
      </label>
      {autoNotify && (
        <div>
          <p className="text-sm font-medium text-gray-700 mb-2">
            Notify for severities
          </p>
          <div className="flex gap-2">
            {SEVERITIES.map((sev) => {
              const active = notifySeverities.includes(sev);
              return (
                <button
                  key={sev}
                  type="button"
                  onClick={() => toggleSeverity(sev)}
                  className={`px-3 py-1 text-xs font-medium rounded-full border transition-colors ${
                    active ? SEVERITY_ACTIVE[sev] : SEVERITY_COLORS[sev]
                  }`}
                >
                  {sev.charAt(0).toUpperCase() + sev.slice(1)}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <div className="flex items-center gap-3">
        <button
          onClick={() => save.mutate()}
          disabled={save.isPending || !webhookUrl}
          className="px-4 py-2 bg-gray-900 text-white text-sm rounded-lg hover:bg-gray-800 disabled:opacity-50 flex items-center gap-2"
        >
          {save.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Save
        </button>
        {toast && <span className="text-sm text-green-600">{toast}</span>}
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
    <div className="space-y-4">
      <h3 className="font-semibold text-gray-900">Create New Project</h3>
      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm text-red-700 flex items-center gap-2">
          <AlertCircle className="h-4 w-4" />
          {error}
        </div>
      )}
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          Project Name
        </label>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="My App"
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          PostHog Host
        </label>
        <select
          value={host}
          onChange={(e) => setHost(e.target.value)}
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        >
          <option value="https://us.posthog.com">US Cloud (us.posthog.com)</option>
          <option value="https://eu.posthog.com">EU Cloud (eu.posthog.com)</option>
        </select>
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          PostHog Personal API Key
        </label>
        <input
          type="password"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder="phx_..."
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
      </div>
      <div>
        <label className="block text-sm font-medium text-gray-700 mb-1">
          PostHog Project ID
        </label>
        <input
          value={projectId}
          onChange={(e) => setProjectId(e.target.value)}
          placeholder="12345"
          className="w-full px-3 py-2 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500"
        />
      </div>
      <button
        onClick={() => create.mutate()}
        disabled={create.isPending || !name || !apiKey || !projectId}
        className="px-4 py-2 bg-gray-900 text-white text-sm rounded-lg hover:bg-gray-800 disabled:opacity-50 flex items-center gap-2"
      >
        {create.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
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
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">Settings</h1>
        <button
          onClick={() => setShowNew(!showNew)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-sm border rounded-lg hover:bg-gray-50"
        >
          <Plus className="h-3.5 w-3.5" />
          New Project
        </button>
      </div>

      {showNew && (
        <div className="border rounded-lg p-5 bg-white">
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
        <>
          <div className="border rounded-lg p-5 bg-white">
            <PostHogSettings project={project} />
          </div>

          <div className="border rounded-lg p-5 bg-white">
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

          <div className="border rounded-lg p-5 bg-white">
            <SlackIntegrationForm projectId={project.id} />
          </div>
        </>
      )}
    </div>
  );
}
