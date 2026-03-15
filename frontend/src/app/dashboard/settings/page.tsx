"use client";

import { useProject } from "@/lib/project-context";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi, integrations as intApi } from "@/lib/api";
import { useState, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import {
  Loader2,
  CheckCircle2,
  AlertCircle,
  Plus,
  ExternalLink,
} from "lucide-react";

function PostHogIntegrationOAuth({ project }: { project: any }) {
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();
  const [redirecting, setRedirecting] = useState(false);
  const [toast, setToast] = useState("");

  const projectId = project?.id;

  const { data: integrations } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const existing = integrations?.find((i: any) => i.type === "posthog");
  const isOAuthConnected = !!existing?.config?.has_access_token;

  useEffect(() => {
    if (searchParams.get("posthog") === "connected") {
      setToast("PostHog connected via OAuth successfully!");
      const timer = setTimeout(() => setToast(""), 4000);
      return () => clearTimeout(timer);
    }
  }, [searchParams]);

  const remove = useMutation({
    mutationFn: () => intApi.delete(projectId, "posthog"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
      queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  async function handleConnect() {
    setRedirecting(true);
    try {
      const { authorize_url, state, code_verifier } = await intApi.getPostHogOAuthUrl(projectId);
      sessionStorage.setItem("posthog_oauth_state", state);
      sessionStorage.setItem("posthog_oauth_code_verifier", code_verifier);
      window.location.href = authorize_url;
    } catch (err: any) {
      setRedirecting(false);
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    }
  }

  if (isOAuthConnected) {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">PostHog Connection</h3>
        </div>
        <div className="bg-green-100 border border-bugster-dark rounded p-4 flex flex-col gap-3 shadow-[2px_2px_0px_0px_#1A1A1A]">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
              Connected via OAuth to project <strong className="font-mono bg-white px-1.5 py-0.5 rounded border border-bugster-dark">{existing.config.posthog_project_id || project.posthog_project_id}</strong>
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-bugster-red text-bugster-red bg-red-50 hover:bg-red-100 rounded transition-colors"
            >
              Disconnect
            </button>
          </div>
          <div className="grid grid-cols-2 gap-4 text-sm mt-1 pt-3 border-t border-bugster-dark/20">
            <div>
              <span className="text-gray-500 font-mono text-xs uppercase tracking-wider block mb-1">Host</span>
              <span className="font-mono text-bugster-dark font-medium">{existing.config.posthog_host || project.posthog_host}</span>
            </div>
            <div>
              <span className="text-gray-500 font-mono text-xs uppercase tracking-wider block mb-1">Auth</span>
              <span className="font-mono text-bugster-dark font-medium">OAuth (auto-refresh)</span>
            </div>
          </div>
        </div>
        {toast && (
          <span className="text-sm font-medium text-green-600 bg-green-50 px-2 py-1 rounded border border-green-200">
            {toast}
          </span>
        )}
      </div>
    );
  }

  if (project.posthog_project_id) {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">PostHog Connection</h3>
        </div>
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
              <span className="text-gray-500 font-mono text-xs uppercase tracking-wider block mb-1">Auth</span>
              <span className="font-mono text-bugster-dark font-medium">Personal API Key</span>
            </div>
          </div>
          <div className="pt-3 border-t border-bugster-dark/20">
            <p className="text-xs text-gray-500 mb-2">Upgrade to OAuth for automatic token refresh:</p>
            <button
              onClick={handleConnect}
              disabled={redirecting}
              className="px-4 py-2 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
            >
              {redirecting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ExternalLink className="h-4 w-4" />
              )}
              Connect with PostHog OAuth
            </button>
          </div>
        </div>
        {toast && (
          <span className="text-sm font-medium text-red-600 bg-red-50 px-2 py-1 rounded border border-red-200">
            {toast}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <div className="flex items-center gap-2">
          <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">PostHog Connection</h3>
        </div>
        <p className="text-sm text-gray-500 mt-1">
          Connect your PostHog account to analyze session replays.
        </p>
      </div>
      <div className="bg-[#FFF] border border-bugster-dark rounded p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Connect with PostHog
          </button>
          {toast && (
            <span className="text-sm font-medium text-red-600 bg-red-50 px-2 py-1 rounded border border-red-200">
              {toast}
            </span>
          )}
        </div>
        <p className="text-xs text-gray-400">
          You will be redirected to PostHog to authorize access to session recordings.
        </p>
      </div>
    </div>
  );
}

function LinearIntegrationOAuth({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();
  const [redirecting, setRedirecting] = useState(false);
  const [toast, setToast] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const existing = integrations?.find((i: any) => i.type === "linear");
  const config = existing?.config || {};
  const teams: { id: string; name: string; key: string }[] = config.teams || [];

  useEffect(() => {
    if (searchParams.get("linear") === "connected") {
      setToast("Linear connected successfully!");
      const timer = setTimeout(() => setToast(""), 4000);
      return () => clearTimeout(timer);
    }
  }, [searchParams]);

  const remove = useMutation({
    mutationFn: () => intApi.delete(projectId, "linear"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const selectTeam = useMutation({
    mutationFn: (teamId: string) => intApi.save(projectId, "linear", { team_id: teamId }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  async function handleConnect() {
    setRedirecting(true);
    try {
      const { authorize_url, state } = await intApi.getLinearOAuthUrl(projectId);
      sessionStorage.setItem("linear_oauth_state", state);
      window.location.href = authorize_url;
    } catch (err: any) {
      setRedirecting(false);
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    }
  }

  if (existing) {
    const selectedTeam = teams.find((t) => t.id === config.team_id);

    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <img src="/linear-icon.png" alt="Linear" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Linear</h3>
        </div>
        <div className="bg-[#FFF] border border-bugster-dark rounded p-4 flex flex-col gap-4 shadow-[2px_2px_0px_0px_#1A1A1A]">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
              Connected to Linear
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-bugster-red text-bugster-red bg-red-50 hover:bg-red-100 rounded transition-colors"
            >
              Disconnect
            </button>
          </div>

          {teams.length > 1 && (
            <div className="pt-3 border-t border-bugster-dark/10">
              <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
                Team
              </label>
              <select
                value={config.team_id || ""}
                onChange={(e) => selectTeam.mutate(e.target.value)}
                className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all"
              >
                <option value="">Select a team</option>
                {teams.map((team) => (
                  <option key={team.id} value={team.id}>
                    {team.name} ({team.key})
                  </option>
                ))}
              </select>
            </div>
          )}

          {teams.length === 1 && selectedTeam && (
            <div className="pt-3 border-t border-bugster-dark/10">
              <span className="text-xs font-mono text-gray-500 uppercase tracking-wider">Team</span>
              <p className="text-sm font-medium text-bugster-dark mt-0.5">
                {selectedTeam.name} ({selectedTeam.key})
              </p>
            </div>
          )}
        </div>
        {toast && (
          <span className="text-sm font-medium text-green-600 bg-green-50 px-2 py-1 rounded border border-green-200">
            {toast}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <div className="flex items-center gap-2">
          <img src="/linear-icon.png" alt="Linear" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Linear</h3>
        </div>
        <p className="text-sm text-gray-500 mt-1">
          Create issues in Linear directly from detected UX problems.
        </p>
      </div>
      <div className="bg-[#FFF] border border-bugster-dark rounded p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Integrate with Linear
          </button>
          {toast && (
            <span className="text-sm font-medium text-red-600 bg-red-50 px-2 py-1 rounded border border-red-200">
              {toast}
            </span>
          )}
        </div>
        <p className="text-xs text-gray-400">
          You will be redirected to Linear to authorize access.
        </p>
      </div>
    </div>
  );
}

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

function SlackIntegrationOAuth({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();
  const [redirecting, setRedirecting] = useState(false);
  const [toast, setToast] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const existing = integrations?.find((i: any) => i.type === "slack");
  const config = existing?.config || {};
  const channels: { id: string; name: string; is_private: boolean }[] = config.channels || [];

  useEffect(() => {
    if (searchParams.get("slack") === "connected") {
      setToast("Slack connected successfully!");
      const timer = setTimeout(() => setToast(""), 4000);
      return () => clearTimeout(timer);
    }
  }, [searchParams]);

  const updateConfig = useMutation({
    mutationFn: (patch: Record<string, any>) =>
      intApi.save(projectId, "slack", patch),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const remove = useMutation({
    mutationFn: () => intApi.delete(projectId, "slack"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  const toggleSeverity = (sev: string) => {
    const current: string[] = config.notify_severities || ["critical", "high"];
    const next = current.includes(sev)
      ? current.filter((s: string) => s !== sev)
      : [...current, sev];
    updateConfig.mutate({ notify_severities: next });
  };

  async function handleConnect() {
    setRedirecting(true);
    try {
      const { authorize_url, state } = await intApi.getSlackOAuthUrl(projectId);
      sessionStorage.setItem("slack_oauth_state", state);
      window.location.href = authorize_url;
    } catch (err: any) {
      setRedirecting(false);
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    }
  }

  if (existing) {
    const currentSeverities: string[] = config.notify_severities || ["critical", "high"];
    const isAutoNotify = !!config.auto_notify;
    const selectedChannel = channels.find((c) => c.id === config.channel_id);

    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <img src="https://upload.wikimedia.org/wikipedia/commons/d/d5/Slack_icon_2019.svg" alt="Slack" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Slack</h3>
        </div>
        <div className="bg-[#FFF] border border-bugster-dark rounded p-4 flex flex-col gap-5 shadow-[2px_2px_0px_0px_#1A1A1A]">
          <div className="flex items-center justify-between border-b border-bugster-dark/10 pb-4">
            <div className="flex items-center gap-2 text-sm text-bugster-dark font-medium">
              <CheckCircle2 className="h-5 w-5 text-green-600" />
              Connected to {config.team_name || "Slack"}
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-bugster-red text-bugster-red bg-red-50 hover:bg-red-100 rounded transition-colors"
            >
              Disconnect
            </button>
          </div>

          <div className="pt-1">
            <label className="block text-xs font-mono font-medium text-bugster-dark uppercase tracking-wider mb-1.5">
              Channel
            </label>
            {channels.length > 0 ? (
              <select
                value={config.channel_id || ""}
                onChange={(e) => {
                  const ch = channels.find((c) => c.id === e.target.value);
                  updateConfig.mutate({
                    channel_id: e.target.value,
                    channel_name: ch?.name || "",
                  });
                }}
                className="w-full px-3 py-2 border border-bugster-dark rounded bg-bugster-bg/50 text-sm focus:ring-2 focus:ring-bugster-blue focus:bg-white outline-none transition-all"
              >
                <option value="">Select a channel</option>
                {channels.map((ch) => (
                  <option key={ch.id} value={ch.id}>
                    {ch.is_private ? "🔒 " : "#"}{ch.name}
                  </option>
                ))}
              </select>
            ) : selectedChannel ? (
              <p className="text-sm font-medium text-bugster-dark">
                #{selectedChannel.name}
              </p>
            ) : config.channel_name ? (
              <p className="text-sm font-medium text-bugster-dark">
                #{config.channel_name}
              </p>
            ) : (
              <p className="text-sm text-gray-400">No channels available</p>
            )}
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-bugster-dark/10">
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
        {toast && (
          <span className="text-sm font-medium text-green-600 bg-green-50 px-2 py-1 rounded border border-green-200">
            {toast}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <div className="flex items-center gap-2">
          <img src="https://upload.wikimedia.org/wikipedia/commons/d/d5/Slack_icon_2019.svg" alt="Slack" className="w-5 h-5" />
          <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Slack</h3>
        </div>
        <p className="text-sm text-gray-500 mt-1">
          Send issue notifications to a Slack channel.
        </p>
      </div>
      <div className="bg-[#FFF] border border-bugster-dark rounded p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Add to Slack
          </button>
          {toast && (
            <span className="text-sm font-medium text-red-600 bg-red-50 px-2 py-1 rounded border border-red-200">
              {toast}
            </span>
          )}
        </div>
        <p className="text-xs text-gray-400">
          You will be redirected to Slack to authorize access.
        </p>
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
      <div className="flex items-center gap-2">
        <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
        <h3 className="font-semibold font-mono text-bugster-dark uppercase tracking-wider text-sm">Create New Project</h3>
      </div>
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
            <PostHogIntegrationOAuth project={project} />
          </div>

          <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
            <LinearIntegrationOAuth projectId={project.id} />
          </div>

          <div className="border border-bugster-dark rounded p-6 bg-[#FFF] shadow-sm">
            <SlackIntegrationOAuth projectId={project.id} />
          </div>
        </div>
      )}
    </div>
  );
}
