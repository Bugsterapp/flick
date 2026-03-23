"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { integrations as intApi } from "@/lib/api";
import { Loader2, CheckCircle2, ExternalLink, HelpCircle, X, ChevronDown, Lock, Search, RefreshCw, Tag, Info } from "lucide-react";

// ---------------------------------------------------------------------------
// PostHog — API-key based connection (set at project creation)
// ---------------------------------------------------------------------------

function PostHogSetupModal({ onClose }: { onClose: () => void }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 relative"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-dark-600/50 hover:text-dark-900 transition-colors"
        >
          <X className="h-4 w-4" />
        </button>

        <h3 className="font-semibold text-dark-900 text-base mb-1">How to connect PostHog</h3>
        <p className="text-xs text-dark-600/70 mb-5">Follow these steps to get your Personal API Key and Project ID.</p>

        <ol className="space-y-4">
          <li className="flex gap-3">
            <span className="flex-shrink-0 w-5 h-5 rounded-full bg-dark-900 text-white text-[10px] font-bold flex items-center justify-center mt-0.5">1</span>
            <div>
              <p className="text-sm font-medium text-dark-900">Create a Personal API Key</p>
              <p className="text-xs text-dark-600/70 mt-0.5">Go to PostHog → Settings → Personal API Keys and create a new key.</p>
            </div>
          </li>
          <li className="flex gap-3">
            <span className="flex-shrink-0 w-5 h-5 rounded-full bg-dark-900 text-white text-[10px] font-bold flex items-center justify-center mt-0.5">2</span>
            <div>
              <p className="text-sm font-medium text-dark-900">Enable required scopes</p>
              <p className="text-xs text-dark-600/70 mt-0.5">Under <em>Organization &amp; project access</em>, select your project and enable these <strong>Read</strong> scopes:</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {["error tracking", "person", "query", "session recording"].map((s) => (
                  <span key={s} className="inline-flex items-center gap-1 px-2 py-1 bg-vanilla-100 border border-dark-900/5 rounded-lg text-[11px] font-mono text-dark-700">
                    <CheckCircle2 className="h-3 w-3 text-green-500" />
                    {s}
                  </span>
                ))}
              </div>
            </div>
          </li>
          <li className="flex gap-3">
            <span className="flex-shrink-0 w-5 h-5 rounded-full bg-dark-900 text-white text-[10px] font-bold flex items-center justify-center mt-0.5">3</span>
            <div>
              <p className="text-sm font-medium text-dark-900">Find your Host URL &amp; Project ID</p>
              <p className="text-xs text-dark-600/70 mt-0.5">Both are in your PostHog project URL:</p>
              <code className="mt-1 block text-[11px] bg-vanilla-100 px-2 py-1 rounded-lg border border-dark-900/5 text-dark-700">
                https://us.posthog.com/project/<strong>123456</strong>
              </code>
              <p className="text-[11px] text-dark-600/60 mt-1">Host = <code>us.posthog.com</code> &nbsp;·&nbsp; Project ID = <code>123456</code></p>
            </div>
          </li>
        </ol>
      </div>
    </div>
  );
}

function SessionTaggingSuccessModal({ onClose }: { onClose: () => void }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl shadow-xl w-full max-w-md p-6 relative"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-dark-600/50 hover:text-dark-900 transition-colors"
        >
          <X className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-xl bg-green-50 flex items-center justify-center border border-green-200">
            <CheckCircle2 className="h-5 w-5 text-green-600" />
          </div>
          <h3 className="font-semibold text-dark-900 text-base">Session tagging enabled!</h3>
        </div>

        <p className="text-sm text-dark-600 mb-4">
          Bugster will now tag every analyzed session with a <code className="px-1.5 py-0.5 bg-vanilla-100 rounded text-dark-900 font-mono text-xs border border-dark-900/5">bugster_processed</code> event.
        </p>

        <div className="bg-vanilla-100/50 border border-dark-900/5 rounded-xl p-4 mb-5">
          <p className="text-xs font-medium text-dark-900 mb-2">To filter processed sessions in PostHog:</p>
          <ol className="space-y-1.5 text-xs text-dark-600">
            <li className="flex gap-2">
              <span className="font-mono text-dark-900 font-bold">1.</span>
              Go to <strong>Session Replays</strong>
            </li>
            <li className="flex gap-2">
              <span className="font-mono text-dark-900 font-bold">2.</span>
              Click <strong>Add filter</strong> → <strong>Event</strong>
            </li>
            <li className="flex gap-2">
              <span className="font-mono text-dark-900 font-bold">3.</span>
              Select <code className="px-1 py-0.5 bg-white rounded font-mono text-[11px] border border-dark-900/5">bugster_processed</code>
            </li>
          </ol>
        </div>

        <button
          onClick={onClose}
          className="w-full px-4 py-2.5 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
        >
          Got it
        </button>
      </div>
    </div>
  );
}

export function PostHogIntegrationOAuth({ project }: { project: any }) {
  const [showModal, setShowModal] = useState(false);
  const isConnected = !!project?.posthog_project_id;

  if (isConnected) {
    return <PostHogConnectedCard project={project} />;
  }

  return (
    <>
      {showModal && <PostHogSetupModal onClose={() => setShowModal(false)} />}
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog</h3>
              <p className="text-xs text-dark-600 mt-0.5">Not connected — PostHog is configured at project creation.</p>
            </div>
          </div>
          <button
            onClick={() => setShowModal(true)}
            className="flex items-center gap-1.5 text-xs text-dark-600/60 hover:text-dark-900 transition-colors"
          >
            <HelpCircle className="h-3.5 w-3.5" />
            How to connect
          </button>
        </div>
      </div>
    </>
  );
}

function PostHogConnectedCard({ project }: { project: any }) {
  const queryClient = useQueryClient();
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [showSuccessModal, setShowSuccessModal] = useState(false);
  const [toast, setToast] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations", project.id],
    queryFn: () => intApi.list(project.id),
    enabled: !!project.id,
  });

  const posthogIntegration = integrations?.find((i: any) => i.type === "posthog");
  const hasProjectApiKey = posthogIntegration?.config?.has_posthog_project_api_key;

  const saveKey = useMutation({
    mutationFn: (key: string) =>
      intApi.save(project.id, "posthog", { posthog_project_api_key: key }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations", project.id] });
      setApiKeyInput("");
      setShowSuccessModal(true);
    },
    onError: (err: any) => {
      setToast(`Error: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  const removeKey = useMutation({
    mutationFn: () =>
      intApi.save(project.id, "posthog", { posthog_project_api_key: "" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations", project.id] });
      setToast("Session tagging disabled.");
      setTimeout(() => setToast(""), 4000);
    },
    onError: (err: any) => {
      setToast(`Failed to disable: ${err.message}`);
      setTimeout(() => setToast(""), 4000);
    },
  });

  function handleSave() {
    const key = apiKeyInput.trim();
    if (!key) return;
    if (!key.startsWith("phc_")) {
      setToast("The project API key should start with phc_");
      setTimeout(() => setToast(""), 4000);
      return;
    }
    saveKey.mutate(key);
  }

  return (
    <>
      {showSuccessModal && (
        <SessionTaggingSuccessModal onClose={() => setShowSuccessModal(false)} />
      )}
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://posthog.com/brand/posthog-logomark.svg" alt="PostHog" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">PostHog</h3>
              <p className="text-xs text-dark-600 mt-0.5">Session replay analysis</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Connected
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4 text-sm bg-vanilla-100/50 p-4 rounded-xl border border-dark-900/5">
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Project ID</span>
            <span className="font-mono text-dark-900 font-medium">{project.posthog_project_id}</span>
          </div>
          <div>
            <span className="text-dark-600/70 font-mono text-xs uppercase tracking-wider block mb-1">Host</span>
            <span className="font-mono text-dark-900 font-medium">{project.posthog_host}</span>
          </div>
        </div>

        {/* Tag Processed Sessions add-on */}
        <div className="mt-5 pt-5 border-t border-dark-900/10">
          <div className="flex items-center gap-2 mb-2">
            <Tag className="h-4 w-4 text-dark-900" />
            <h4 className="text-sm font-semibold text-dark-900">Tag Processed Sessions</h4>
            {hasProjectApiKey && (
              <span className="ml-auto flex items-center gap-1 px-2 py-0.5 bg-green-50 border border-green-200 rounded-md text-[11px] font-medium text-green-700">
                <CheckCircle2 className="h-3 w-3" />
                Enabled
              </span>
            )}
          </div>
          <p className="text-xs text-dark-600/70 mb-4">
            Automatically tag sessions analyzed by Bugster so your team can filter them in PostHog.
          </p>

          {hasProjectApiKey ? (
            <div className="flex items-center justify-between bg-vanilla-100/50 p-3 rounded-xl border border-dark-900/5">
              <div>
                <p className="text-xs text-dark-600">
                  Sessions will be tagged with the <code className="px-1 py-0.5 bg-white rounded font-mono text-[11px] border border-dark-900/5">bugster_processed</code> event.
                </p>
              </div>
              <button
                onClick={() => removeKey.mutate()}
                disabled={removeKey.isPending}
                className="ml-4 px-3 py-1.5 text-xs font-mono font-medium border border-dark-900/10 text-dark-600 bg-white hover:bg-vanilla-100 hover:text-red-500 rounded-lg transition-all duration-200 ease-out active:scale-[0.97] flex-shrink-0"
              >
                {removeKey.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  "Disable"
                )}
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-mono font-medium text-dark-900 uppercase tracking-wider mb-1.5">
                  Project API Key
                </label>
                <input
                  type="text"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder="phc_..."
                  className="w-full px-3 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm font-mono placeholder:text-dark-600/40 outline-none focus:ring-2 focus:ring-sky-500 focus:bg-white transition-all"
                />
                <div className="flex items-start gap-1.5 mt-1.5">
                  <Info className="h-3 w-3 text-dark-600/40 mt-0.5 flex-shrink-0" />
                  <p className="text-[11px] text-dark-600/50">
                    This is your public project API key (starts with <code className="font-mono">phc_</code>). It's the same key you use in your app's PostHog snippet — safe to share.
                  </p>
                </div>
              </div>
              <button
                onClick={handleSave}
                disabled={saveKey.isPending || !apiKeyInput.trim()}
                className="px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black disabled:opacity-50 flex items-center gap-2 transition-all duration-200 ease-out shadow-sm active:scale-[0.97]"
              >
                {saveKey.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : null}
                Enable tagging
              </button>
            </div>
          )}
        </div>

        {toast && (
          <div className={`mt-4 text-sm font-medium px-3 py-2 rounded-xl border ${
            toast.startsWith("Error") || toast.startsWith("Failed")
              ? "text-red-600 bg-red-50 border-red-200"
              : "text-green-600 bg-green-50 border-green-200"
          }`}>
            {toast}
          </div>
        )}
      </div>
    </>
  );
}

// ---------------------------------------------------------------------------
// Linear — OAuth
// ---------------------------------------------------------------------------

export function LinearIntegrationOAuth({ projectId: _ }: { projectId: string }) {
  return (
    <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm opacity-60">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
            <img src="/linear-icon.png" alt="Linear" className="w-5 h-5 grayscale" />
          </div>
          <div>
            <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Linear</h3>
            <p className="text-xs text-dark-600 mt-0.5">Create issues directly from detected UX problems.</p>
          </div>
        </div>
        <span className="px-3 py-1.5 text-xs font-mono font-medium border border-dark-900/10 text-dark-600/60 rounded-lg bg-vanilla-100">
          Coming soon
        </span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Slack — OAuth
// ---------------------------------------------------------------------------

type Channel = { id: string; name: string; is_private: boolean };

function ChannelDropdown({
  channels,
  value,
  onChange,
  onRefresh,
  isRefreshing,
  autoOpenSignal = 0,
}: {
  channels: Channel[];
  value: string;
  onChange: (ch: Channel) => void;
  onRefresh?: () => void;
  isRefreshing?: boolean;
  /** Increment after Slack OAuth to open the picker for channel selection. */
  autoOpenSignal?: number;
}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const [optimisticId, setOptimisticId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const activeId = optimisticId ?? value;
  const selected = channels.find((c) => c.id === activeId);
  const filtered = filter
    ? channels.filter((c) => c.name.toLowerCase().includes(filter.toLowerCase()))
    : channels;

  useEffect(() => {
    if (optimisticId && optimisticId === value) {
      setOptimisticId(null);
      setSaving(false);
    }
  }, [value, optimisticId]);

  useEffect(() => {
    if (!open) return;
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
        setFilter("");
      }
    }
    function handleEscape(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        setFilter("");
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open]);

  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);

  useEffect(() => {
    if (autoOpenSignal > 0) setOpen(true);
  }, [autoOpenSignal]);

  return (
    <div ref={containerRef} className="relative max-w-sm">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2.5 border border-dark-900/10 rounded-xl bg-vanilla-100 text-sm font-medium hover:bg-vanilla-200 focus:ring-2 focus:ring-sky-500 focus:bg-white outline-none transition-all"
      >
        <span className="flex items-center gap-1.5 truncate text-dark-900">
          {selected ? (
            <>
              {selected.is_private ? (
                <Lock className="h-3.5 w-3.5 text-dark-600/60 flex-shrink-0" />
              ) : (
                <span className="text-dark-600/60 flex-shrink-0">#</span>
              )}
              {selected.name}
            </>
          ) : (
            <span className="text-dark-600/50">Select a channel</span>
          )}
        </span>
        {saving ? (
          <Loader2 className="h-3.5 w-3.5 text-dark-600/40 flex-shrink-0 animate-spin" />
        ) : (
          <ChevronDown className={`h-4 w-4 text-dark-600 flex-shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
        )}
      </button>

      {open && (
        <div className="absolute z-50 mt-1.5 w-full bg-white border border-dark-900/10 rounded-xl shadow-lg overflow-hidden">
          {channels.length > 5 && (
            <div className="p-2 border-b border-dark-900/5">
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-dark-600/40" />
                <input
                  ref={inputRef}
                  type="text"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                  placeholder="Search channels..."
                  className="w-full pl-8 pr-3 py-2 text-sm bg-vanilla-100 border border-dark-900/5 rounded-lg outline-none focus:ring-1 focus:ring-sky-500 placeholder:text-dark-600/40"
                />
              </div>
            </div>
          )}
          <div className="max-h-56 overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-center text-sm text-dark-600/50">No channels found</div>
            ) : (
              filtered.map((ch) => (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => {
                    setOptimisticId(ch.id);
                    setSaving(true);
                    onChange(ch);
                    setOpen(false);
                    setFilter("");
                  }}
                  className={`w-full flex items-center gap-2 px-3 py-2 text-sm text-left hover:bg-vanilla-100 transition-colors ${
                    ch.id === activeId ? "bg-sky-50 text-sky-700 font-medium" : "text-dark-900"
                  }`}
                >
                  {ch.is_private ? (
                    <Lock className="h-3.5 w-3.5 text-dark-600/50 flex-shrink-0" />
                  ) : (
                    <span className="text-dark-600/50 flex-shrink-0 w-3.5 text-center">#</span>
                  )}
                  <span className="truncate">{ch.name}</span>
                  {ch.id === activeId && (
                    <CheckCircle2 className="h-3.5 w-3.5 text-sky-500 ml-auto flex-shrink-0" />
                  )}
                </button>
              ))
            )}
          </div>
          {onRefresh && (
            <div className="border-t border-dark-900/5 px-3 py-2">
              <button
                type="button"
                onClick={onRefresh}
                disabled={isRefreshing}
                className="w-full flex items-center justify-center gap-1.5 py-1.5 text-[11px] font-medium text-dark-600/60 hover:text-dark-900 transition-colors disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${isRefreshing ? "animate-spin" : ""}`} />
                {isRefreshing ? "Refreshing..." : "Refresh channels"}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function SlackIntegrationOAuth({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [redirecting, setRedirecting] = useState(false);
  const [toast, setToast] = useState("");
  const [channelPickerSignal, setChannelPickerSignal] = useState(0);
  const slackConnectOpenPickerRef = useRef(false);

  const { data: integrations, isLoading, isError } = useQuery({
    queryKey: ["integrations", projectId],
    queryFn: () => intApi.list(projectId),
    enabled: !!projectId,
  });

  const justConnected = searchParams.get("slack") === "connected";
  const existing = integrations?.find((i: any) => i.type === "slack");
  const config = existing?.config || {};
  const channels: { id: string; name: string; is_private: boolean }[] = config.channels || [];

  useEffect(() => {
    if (searchParams.get("slack") === "connected") {
      slackConnectOpenPickerRef.current = true;
      setToast("Slack connected — pick a channel below.");
      const timer = setTimeout(() => setToast(""), 5000);
      return () => clearTimeout(timer);
    }
  }, [searchParams]);

  useEffect(() => {
    if (!existing) {
      slackConnectOpenPickerRef.current = false;
    }
  }, [existing]);

  useEffect(() => {
    if (!slackConnectOpenPickerRef.current) return;
    if (!existing) return;
    if (channels.length === 0) {
      slackConnectOpenPickerRef.current = false;
      router.replace("/dashboard/integrations", { scroll: false });
      return;
    }
    slackConnectOpenPickerRef.current = false;
    setChannelPickerSignal((n) => n + 1);
    router.replace("/dashboard/integrations", { scroll: false });
  }, [existing, channels.length, router]);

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

  const refreshChannels = useMutation({
    mutationFn: () => intApi.refreshSlackChannels(projectId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["integrations", projectId] });
    },
  });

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
              <ChannelDropdown
                channels={channels}
                value={config.channel_id || ""}
                autoOpenSignal={channelPickerSignal}
                onChange={(ch) => {
                  updateConfig.mutate({
                    channel_id: ch.id,
                    channel_name: ch.name,
                  });
                }}
                onRefresh={() => refreshChannels.mutate()}
                isRefreshing={refreshChannels.isPending}
              />
            ) : selectedChannel ? (
              <div className="px-4 py-2.5 bg-vanilla-100 rounded-xl border border-dark-900/5 max-w-sm">
                <p className="text-sm font-medium text-dark-900">#{selectedChannel.name}</p>
              </div>
            ) : config.channel_name ? (
              <div className="px-4 py-2.5 bg-vanilla-100 rounded-xl border border-dark-900/5 max-w-sm">
                <p className="text-sm font-medium text-dark-900">#{config.channel_name}</p>
              </div>
            ) : (
              <p className="text-sm text-dark-600/50">No channels available</p>
            )}
            <p className="text-[11px] text-dark-600/50 mt-2">
              For private channels, type <code className="px-1 py-0.5 bg-vanilla-100 rounded text-dark-600 font-mono text-[10px]">/invite @Flick</code> in the channel first, then hit Refresh.
            </p>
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
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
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
        </div>

        {toast && (
          <div className="mt-4 text-sm font-medium text-green-600 bg-green-50 px-3 py-2 rounded-xl border border-green-200">
            {toast}
          </div>
        )}
      </div>
    );
  }

  if (justConnected && !isError && (isLoading || !integrations)) {
    return (
      <div className="bg-white border border-dark-900/10 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-vanilla-100 flex items-center justify-center border border-dark-900/5">
              <img src="https://upload.wikimedia.org/wikipedia/commons/d/d5/Slack_icon_2019.svg" alt="Slack" className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold font-mono text-dark-900 uppercase tracking-wider text-sm">Slack</h3>
              <p className="text-xs text-dark-600 mt-0.5">Team notifications</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 px-3 py-1.5 bg-green-50 border border-green-200 rounded-lg text-xs font-medium text-green-700">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Connecting...
          </div>
        </div>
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
