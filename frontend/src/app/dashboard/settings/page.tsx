"use client";

import { useProject } from "@/lib/project-context";
import { useDashboardAuth } from "@/lib/dashboard-auth-context";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { projects as projectsApi, integrations as intApi } from "@/lib/api";
import { useState, useEffect } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  Loader2,
  CheckCircle2,
  ExternalLink,
  Trash2,
  AlertTriangle,
  Blocks,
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
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog Connection</h3>
              <p className="text-xs text-dark-600 mt-0.5">Session replay analysis</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Connected
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-dark-900/10 text-dark-600 bg-white hover:bg-vanilla-100 hover:text-red-500 rounded-lg transition-all duration-200 ease-out active:scale-[0.97]"
            >
              Disconnect
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm bg-vanilla-100/50 p-4 rounded-xl border border-dark-900/5">
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Project ID</span>
            <span className="font-mono text-dark-900 font-medium">{existing.config.posthog_project_id || project.posthog_project_id}</span>
          </div>
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Host</span>
            <span className="font-mono text-dark-900 font-medium">{existing.config.posthog_host || project.posthog_host}</span>
          </div>
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Auth Type</span>
            <span className="font-mono text-dark-900 font-medium">OAuth (auto-refresh)</span>
          </div>
        </div>

        {toast && (
          <div className="mt-4 text-sm font-medium text-green-600 bg-green-50 px-3 py-2 rounded-xl border border-green-200">
            {toast}
          </div>
        )}
      </div>
    );
  }

  if (project.posthog_project_id) {
    return (
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog Connection</h3>
              <p className="text-xs text-dark-600 mt-0.5">Session replay analysis</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Connected (API Key)
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm bg-vanilla-100/50 p-4 rounded-xl border border-dark-900/5 mb-4">
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Project ID</span>
            <span className="font-mono text-dark-900 font-medium">{project.posthog_project_id}</span>
          </div>
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Host</span>
            <span className="font-mono text-dark-900 font-medium">{project.posthog_host}</span>
          </div>
        </div>

        <div className="flex items-center justify-between pt-4 border-t border-dark-900/10">
          <div>
            <p className="text-sm font-medium text-dark-900">Upgrade to OAuth</p>
            <p className="text-xs text-dark-600/70 mt-0.5">Automatically refresh tokens without manual API key rotation.</p>
          </div>
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-4 py-2 bg-white text-dark-900 border border-dark-900/10 text-sm font-semibold rounded-xl hover:bg-vanilla-100 disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Connect with OAuth
          </button>
        </div>

        {toast && (
          <div className="mt-4 text-sm font-medium text-red-600 bg-red-50 px-3 py-2 rounded-xl border border-red-200">
            {toast}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
            <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog Connection</h3>
            <p className="text-xs text-dark-600 mt-0.5">Connect your PostHog account to analyze session replays.</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Connect with PostHog
          </button>
        </div>
      </div>
      {toast && (
        <div className="mt-4 text-sm font-medium text-red-600 bg-red-50 px-3 py-2 rounded-xl border border-red-200">
          {toast}
        </div>
      )}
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
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="/linear-icon.png" alt="Linear" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Linear</h3>
              <p className="text-xs text-dark-600 mt-0.5">Issue tracking integration</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Connected
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-dark-900/10 text-dark-600 bg-white hover:bg-vanilla-100 hover:text-red-500 rounded-lg transition-all duration-200 ease-out active:scale-[0.97]"
            >
              Disconnect
            </button>
          </div>
        </div>

        <div className="pt-4 border-t border-dark-900/10">
          <label className="block text-xs font-mono font-medium text-dark-900 uppercase tracking-wider mb-2">
            Default Team
          </label>
          {teams.length > 1 ? (
            <div className="relative">
              <select
                value={config.team_id || ""}
                onChange={(e) => selectTeam.mutate(e.target.value)}
                className="w-full max-w-sm appearance-none px-3 pr-8 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all font-medium"
              >
                <option value="">Select a team</option>
                {teams.map((team) => (
                  <option key={team.id} value={team.id}>
                    {team.name} ({team.key})
                  </option>
                ))}
              </select>
              <div className="pointer-events-none absolute inset-y-0 right-0 max-w-sm flex items-center px-3 text-dark-600">
                <svg className="h-4 w-4 fill-current" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><path d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z"/></svg>
              </div>
            </div>
          ) : selectedTeam ? (
            <div className="px-4 py-2.5 bg-vanilla-100 rounded-xl border border-dark-900/5 max-w-sm">
              <p className="text-sm font-medium text-dark-900">
                {selectedTeam.name} ({selectedTeam.key})
              </p>
            </div>
          ) : (
            <p className="text-sm text-dark-600/50">No teams available.</p>
          )}
        </div>

        {toast && (
          <div className="mt-4 text-sm font-medium text-green-600 bg-green-50 px-3 py-2 rounded-xl border border-green-200">
            {toast}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
            <img src="/linear-icon.png" alt="Linear" className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Linear</h3>
            <p className="text-xs text-dark-600 mt-0.5">Create issues directly from detected UX problems.</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Integrate with Linear
          </button>
        </div>
      </div>
      {toast && (
        <div className="mt-4 text-sm font-medium text-red-600 bg-red-50 px-3 py-2 rounded-xl border border-red-200">
          {toast}
        </div>
      )}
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
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://upload.wikimedia.org/wikipedia/commons/d/d5/Slack_icon_2019.svg" alt="Slack" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Slack</h3>
              <p className="text-xs text-dark-600 mt-0.5">Team notifications</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Connected to {config.team_name || "Slack"}
            </div>
            <button
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
              className="px-3 py-1.5 text-xs font-mono font-medium border border-dark-900/10 text-dark-600 bg-white hover:bg-vanilla-100 hover:text-red-500 rounded-lg transition-all duration-200 ease-out active:scale-[0.97]"
            >
              Disconnect
            </button>
          </div>
        </div>

        <div className="space-y-5 pt-4 border-t border-dark-900/10">
          <div>
            <label className="block text-xs font-mono font-medium text-dark-900 uppercase tracking-wider mb-2">
              Notification Channel
            </label>
            {channels.length > 0 ? (
              <div className="relative">
                <select
                  value={config.channel_id || ""}
                  onChange={(e) => {
                    const ch = channels.find((c) => c.id === e.target.value);
                    updateConfig.mutate({
                      channel_id: e.target.value,
                      channel_name: ch?.name || "",
                    });
                  }}
                  className="w-full max-w-sm appearance-none px-3 pr-8 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all font-medium"
                >
                  <option value="">Select a channel</option>
                  {channels.map((ch) => (
                    <option key={ch.id} value={ch.id}>
                      {ch.is_private ? "🔒 " : "#"}{ch.name}
                    </option>
                  ))}
                </select>
                <div className="pointer-events-none absolute inset-y-0 right-0 max-w-sm flex items-center px-3 text-dark-600">
                  <svg className="h-4 w-4 fill-current" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><path d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z"/></svg>
                </div>
              </div>
            ) : selectedChannel ? (
              <div className="px-4 py-2.5 bg-vanilla-100 rounded-xl border border-dark-900/5 max-w-sm">
                <p className="text-sm font-medium text-dark-900">
                  #{selectedChannel.name}
                </p>
              </div>
            ) : config.channel_name ? (
              <div className="px-4 py-2.5 bg-vanilla-100 rounded-xl border border-dark-900/5 max-w-sm">
                <p className="text-sm font-medium text-dark-900">
                  #{config.channel_name}
                </p>
              </div>
            ) : (
              <p className="text-sm text-dark-600/50">No channels available</p>
            )}
          </div>

          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-dark-900">Auto-notify on analysis</p>
              <p className="text-xs text-dark-600/70 mt-0.5">
                Automatically send Slack alerts when new issues are found
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={isAutoNotify}
              onClick={() => updateConfig.mutate({ auto_notify: !isAutoNotify })}
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-dark-900/10/10 transition-colors ${
                isAutoNotify ? "bg-sky-500" : "bg-vanilla-200"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full border border-dark-900/10 bg-white shadow-sm transition-transform ${
                  isAutoNotify ? "translate-x-[18px]" : "translate-x-0"
                }`}
              />
            </button>
          </div>

          {isAutoNotify && (
            <div>
              <p className="text-xs font-mono font-medium text-dark-900 uppercase tracking-wider mb-3">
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
                      className={`px-3 py-1.5 text-[11px] font-mono font-medium rounded-full border transition-colors ${
                        active ? "bg-sky-500 text-white border-sky-600 shadow-sm" : "bg-white text-dark-600 border-dark-900/10 hover:bg-vanilla-100 hover:text-dark-900"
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
          <div className="mt-4 text-sm font-medium text-green-600 bg-green-50 px-3 py-2 rounded-xl border border-green-200">
            {toast}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
            <img src="https://upload.wikimedia.org/wikipedia/commons/d/d5/Slack_icon_2019.svg" alt="Slack" className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Slack</h3>
            <p className="text-xs text-dark-600 mt-0.5">Send issue notifications to a Slack channel.</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={handleConnect}
            disabled={redirecting}
            className="px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
          >
            {redirecting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ExternalLink className="h-4 w-4" />
            )}
            Add to Slack
          </button>
        </div>
      </div>
      {toast && (
        <div className="mt-4 text-sm font-medium text-red-600 bg-red-50 px-3 py-2 rounded-xl border border-red-200">
          {toast}
        </div>
      )}
    </div>
  );
}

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
