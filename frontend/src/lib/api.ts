import { getAccessToken, signOut } from "@/lib/auth";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function mapSupabaseError(err: unknown): never {
  const message = err instanceof Error ? err.message : "Request failed";
  throw new ApiError(message, 400);
}

async function requestBackend<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  if (!token) {
    throw new ApiError("Unauthorized", 401);
  }

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
    Authorization: `Bearer ${token}`,
  };

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) {
    await signOut();
    if (typeof window !== "undefined") {
      window.location.href = "/auth/login";
    }
    throw new ApiError("Unauthorized", 401);
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    const message = typeof detail === "object" && detail?.message ? detail.message : (detail || res.statusText);
    const err = new ApiError(message, res.status);
    (err as any).detail = detail;
    throw err;
  }

  if (res.status === 204) {
    return undefined as unknown as T;
  }

  return res.json();
}

export const me = {
  get: () => requestBackend<{ id: string; email: string | null; is_admin: boolean }>("/api/me"),
};

export const projects = {
  list: async () => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("projects")
      .select("id,name,posthog_host,posthog_project_id,analysis_filters,posthog_status,posthog_status_message,created_at")
      .is("deleted_at", null)
      .order("created_at", { ascending: false });
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  listAll: () => requestBackend<any[]>("/api/projects/"),

  get: async (id: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("projects")
      .select("id,name,posthog_host,posthog_project_id,analysis_filters,posthog_status,posthog_status_message,created_at")
      .eq("id", id)
      .single();
    if (error) {
      mapSupabaseError(error);
    }
    return data;
  },

  create: (data: {
    name: string;
    posthog_api_key: string;
    posthog_host: string;
    posthog_project_id: string;
  }) => requestBackend<any>("/api/projects/", { method: "POST", body: JSON.stringify(data) }),

  update: (id: string, data: { analysis_filters?: { person_distinct_id?: string; visited_url?: string; min_duration_seconds?: number; has_console_errors?: boolean; person_property_filters?: { key: string; value: string }[] } | null }) =>
    requestBackend<any>(`/api/projects/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (id: string, confirmName: string) =>
    requestBackend<any>(`/api/projects/${id}`, {
      method: "DELETE",
      body: JSON.stringify({ confirm_name: confirmName }),
    }),

  getPostHogEventDefinitions: (projectId: string, search?: string, limit?: number) => {
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (limit) params.set("limit", String(limit));
    const qs = params.toString();
    return requestBackend<{
      events: Array<{
        name: string;
        description: string | null;
        last_seen_at: string | null;
        tags: string[];
      }>;
    }>(`/api/projects/${projectId}/posthog/event-definitions${qs ? `?${qs}` : ""}`);
  },

  clearPostHogError: (id: string | undefined) =>
    id
      ? requestBackend<{ ok: boolean }>(`/api/projects/${id}/posthog/clear-error`, { method: "POST" })
      : Promise.reject(new Error("No project selected")),
};

export const projectMembers = {
  list: (projectId: string) =>
    requestBackend<Array<{ email: string; user_id: string | null; is_pending: boolean; created_at: string }>>(
      `/api/projects/${projectId}/members`,
    ),

  add: (projectId: string, email: string) =>
    requestBackend<{ email: string; user_id: string | null; is_pending: boolean; created_at: string }>(
      `/api/projects/${projectId}/members`,
      {
        method: "POST",
        body: JSON.stringify({ email }),
      },
    ),

  remove: (projectId: string, email: string) =>
    requestBackend<void>(`/api/projects/${projectId}/members/${encodeURIComponent(email)}`, {
      method: "DELETE",
    }),
};

export const analysis = {
  config: (projectId: string) =>
    requestBackend<{ max_session_count: number }>(
      `/api/projects/${projectId}/analysis/config`,
    ),

  start: (
    projectId: string,
    sessionCount?: number,
    forceReprocess?: boolean,
    sessionIds?: string[],
    detectionMode?: string,
    filters?: {
      person_distinct_id?: string;
      visited_url?: string;
      min_duration_seconds?: number;
      has_console_errors?: boolean;
    },
  ) =>
    requestBackend<any>(`/api/projects/${projectId}/analysis/start`, {
      method: "POST",
      body: JSON.stringify({
        session_count: sessionCount ?? 10,
        force_reprocess: forceReprocess || false,
        ...(sessionIds && sessionIds.length > 0 ? { session_ids: sessionIds } : {}),
        detection_mode: detectionMode ?? "unified",
        ...(filters && Object.values(filters).some((v) => v != null && v !== "" && v !== false)
          ? { filters }
          : {}),
      }),
    }),

  startEventInvestigation: (
    projectId: string,
    eventName: string,
    investigationContext?: string,
    sessionCount?: number,
  ) =>
    requestBackend<any>(`/api/projects/${projectId}/analysis/start`, {
      method: "POST",
      body: JSON.stringify({
        session_count: sessionCount ?? 10,
        custom_event: eventName,
        ...(investigationContext ? { investigation_context: investigationContext } : {}),
      }),
    }),

  runs: (projectId: string) =>
    requestBackend<any[]>(`/api/projects/${projectId}/analysis/runs`),

  getRun: (projectId: string, runId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/analysis/runs/${runId}`),
};

export const integrations = {
  list: (projectId: string) => requestBackend<any[]>(`/api/projects/${projectId}/integrations/`),

  save: (projectId: string, type: string, config: any) =>
    requestBackend<any>(`/api/projects/${projectId}/integrations/${type}`, {
      method: "PUT",
      body: JSON.stringify({ config }),
    }),

  delete: (projectId: string, type: string) =>
    requestBackend<any>(`/api/projects/${projectId}/integrations/${type}`, {
      method: "DELETE",
    }),

  getLinearOAuthUrl: (projectId: string) =>
    requestBackend<{ authorize_url: string; state: string }>(
      `/api/projects/${projectId}/integrations/linear/oauth/authorize`,
    ),

  linearOAuthCallback: (projectId: string, code: string) =>
    requestBackend<{ ok: boolean; teams: any[]; team_id: string }>(
      `/api/projects/${projectId}/integrations/linear/oauth/callback`,
      { method: "POST", body: JSON.stringify({ code }) },
    ),

  sendToLinear: (projectId: string, issueId: string, groupId?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/integrations/linear/send`, {
      method: "POST",
      body: JSON.stringify({ issue_id: issueId, group_id: groupId }),
    }),

  sendToSlack: (projectId: string, issueId: string, groupId?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/integrations/slack/send`, {
      method: "POST",
      body: JSON.stringify({ issue_id: issueId, group_id: groupId }),
    }),

  getSlackOAuthUrl: (projectId: string) =>
    requestBackend<{ authorize_url: string; state: string }>(
      `/api/projects/${projectId}/integrations/slack/oauth/authorize`,
    ),

  slackOAuthCallback: (projectId: string, code: string) =>
    requestBackend<{ ok: boolean; team_name: string; channel_id: string; channel_name: string; channels: any[] }>(
      `/api/projects/${projectId}/integrations/slack/oauth/callback`,
      { method: "POST", body: JSON.stringify({ code }) },
    ),

  refreshSlackChannels: (projectId: string) =>
    requestBackend<{ ok: boolean; channels: any[] }>(
      `/api/projects/${projectId}/integrations/slack/refresh-channels`,
      { method: "POST" },
    ),

  getPostHogOAuthUrl: (projectId: string) =>
    requestBackend<{ authorize_url: string; state: string; code_verifier: string }>(
      `/api/projects/${projectId}/integrations/posthog/oauth/authorize`,
    ),

  posthogOAuthCallback: (projectId: string, code: string, codeVerifier: string) =>
    requestBackend<{ ok: boolean; posthog_project_id: string; posthog_host: string }>(
      `/api/projects/${projectId}/integrations/posthog/oauth/callback`,
      { method: "POST", body: JSON.stringify({ code, code_verifier: codeVerifier }) },
    ),
};

export const projectContext = {
  get: (projectId: string) =>
    requestBackend<{
      project_id: string;
      product_description: string | null;
      updated_at: string;
      created_at: string;
    }>(`/api/projects/${projectId}/context/`),

  update: (projectId: string, data: { product_description?: string }) =>
    requestBackend<any>(`/api/projects/${projectId}/context/`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  listRules: (projectId: string) =>
    requestBackend<{
      id: string;
      rule_type: string;
      signal: string;
      url_pattern: string | null;
      element_pattern: string | null;
      source_feedback: string;
      source_group_id: string | null;
      feedback_note: string | null;
      match_count: number;
      active: boolean;
      created_at: string;
    }[]>(`/api/projects/${projectId}/context/feedback-rules`),

  updateRule: (projectId: string, ruleId: string, data: { active?: boolean }) =>
    requestBackend<any>(`/api/projects/${projectId}/context/feedback-rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  deleteRule: (projectId: string, ruleId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/context/feedback-rules/${ruleId}`, {
      method: "DELETE",
    }),
};

export const metrics = {
  dashboard: (projectId: string, params?: { days?: number; date?: string }) => {
    const qs = new URLSearchParams();
    if (params?.date) qs.set("date", params.date);
    else if (params?.days) qs.set("days", String(params.days));
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<{
      sessions_processed: number;
      issues_per_session: number;
      avg_processing_time_minutes: number | null;
      categories: Array<{
        category: string;
        label: string;
        count: number;
        percentage: number;
      }>;
    }>(`/api/projects/${projectId}/metrics/dashboard${suffix}`);
  },
};

export const videoApi = {
  start: (projectId: string, sessionId: string) =>
    requestBackend<{
      status: string;
      message: string;
      session_id: string;
      video_url: string | null;
      error: string | null;
    }>(`/api/projects/${projectId}/sessions/${sessionId}/video`, {
      method: "POST",
    }),

  status: (projectId: string, sessionId: string) =>
    requestBackend<{
      status: string;
      message: string;
      session_id: string;
      video_url: string | null;
      error: string | null;
    }>(`/api/projects/${projectId}/sessions/${sessionId}/video/status`),

  downloadUrl: (projectId: string, sessionId: string) =>
    `${API_BASE}/api/projects/${projectId}/sessions/${sessionId}/video/download`,

  v2ClipDownloadUrl: (projectId: string, sessionId: string, clipIndex: number) =>
    `${API_BASE}/api/projects/${projectId}/sessions/${sessionId}/video/v2-clip/download?clip_index=${clipIndex}`,

  parseV2ClipIndex: (gcsPath: string): number | null => {
    const match = gcsPath.match(/clip_(\d+)\.\w+$/);
    return match ? parseInt(match[1], 10) : null;
  },

  /** Convert a gs:// URI to a GCS console URL for direct browser access. */
  gcsConsoleUrl: (gcsUri: string): string | null => {
    const match = gcsUri.match(/^gs:\/\/([^/]+)\/(.+)$/);
    if (!match) return null;
    return `https://console.cloud.google.com/storage/browser/_details/${match[1]}/${match[2]}`;
  },
};

export interface SessionRuleData {
  id: string;
  project_id: string;
  name: string;
  posthog_event_name: string;
  property_filters: Record<string, string | string[]>;
  verification_prompt: string;
  window_before_ms: number;
  window_after_ms: number;
  output_categories: string[] | null;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export const sessionRules = {
  list: (projectId: string) =>
    requestBackend<SessionRuleData[]>(`/api/projects/${projectId}/session-rules/`),

  create: (projectId: string, data: {
    name: string;
    posthog_event_name: string;
    property_filters?: Record<string, string | string[]>;
    verification_prompt: string;
    window_before_ms?: number;
    window_after_ms?: number;
    output_categories?: string[] | null;
  }) =>
    requestBackend<SessionRuleData>(`/api/projects/${projectId}/session-rules/`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  get: (projectId: string, ruleId: string) =>
    requestBackend<SessionRuleData>(`/api/projects/${projectId}/session-rules/${ruleId}`),

  update: (projectId: string, ruleId: string, data: {
    name?: string;
    posthog_event_name?: string;
    property_filters?: Record<string, string | string[]>;
    verification_prompt?: string;
    window_before_ms?: number;
    window_after_ms?: number;
    output_categories?: string[] | null;
    active?: boolean;
  }) =>
    requestBackend<SessionRuleData>(`/api/projects/${projectId}/session-rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (projectId: string, ruleId: string) =>
    requestBackend<void>(`/api/projects/${projectId}/session-rules/${ruleId}`, {
      method: "DELETE",
    }),

  trigger: (projectId: string, ruleId: string, sessionCount: number) =>
    requestBackend<{ run_id: string; status: string; sessions_total: number }>(
      `/api/projects/${projectId}/session-rules/${ruleId}/trigger`,
      {
        method: "POST",
        body: JSON.stringify({ session_count: sessionCount }),
      },
    ),
};

export const eventAnalysis = {
  start: (
    projectId: string,
    sessionCount?: number,
    forceReprocess?: boolean,
    sessionIds?: string[],
    filters?: {
      person_distinct_id?: string;
      visited_url?: string;
      min_duration_seconds?: number;
      has_console_errors?: boolean;
      person_property_filters?: { key: string; value: string }[];
    },
    executionMode?: string,
    reextractOnly?: boolean,
  ) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/start`, {
      method: "POST",
      body: JSON.stringify({
        session_count: sessionCount ?? 25,
        force_reprocess: forceReprocess || false,
        execution_mode: executionMode ?? "event_summary",
        reextract_only: reextractOnly || false,
        ...(sessionIds && sessionIds.length > 0 ? { session_ids: sessionIds } : {}),
        ...(filters && Object.values(filters).some((v) => v != null && v !== "" && v !== false)
          ? { filters }
          : {}),
      }),
    }),

  batchReviews: (projectId: string) =>
    requestBackend<any[]>(`/api/projects/${projectId}/event-analysis/batch-reviews`),

  runs: (projectId: string) =>
    requestBackend<any[]>(`/api/projects/${projectId}/event-analysis/runs`),

  getRun: (projectId: string, runId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/runs/${runId}`),

  summaries: (projectId: string, limit?: number) => {
    const qs = limit ? `?limit=${limit}` : "";
    return requestBackend<any[]>(`/api/projects/${projectId}/event-analysis/summaries${qs}`);
  },

  getSummary: (projectId: string, sessionId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/summaries/${sessionId}`),

  enableReplayEmbed: (projectId: string, sessionId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/summaries/${sessionId}/enable-replay-embed`, {
      method: "POST",
    }),

  fetchSessionContext: (projectId: string, sessionId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/summaries/${sessionId}/fetch-context`, {
      method: "POST",
    }),

  patterns: (projectId: string, executionMode?: string, period?: string) => {
    const params = new URLSearchParams();
    if (executionMode && executionMode !== "all") params.set("execution_mode", executionMode);
    if (period && period !== "all") params.set("period", period);
    const qs = params.toString();
    return requestBackend<any[]>(`/api/projects/${projectId}/event-analysis/patterns${qs ? `?${qs}` : ""}`);
  },

  getPattern: (projectId: string, reportId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/patterns/${reportId}`),

  getFilteredPattern: (
    projectId: string,
    reportId: string,
    filters: {
      posthogEvent?: string;
      visitedUrl?: string;
      personDistinctId?: string;
      hasConsoleErrors?: boolean;
      minDurationSeconds?: number;
      personPropertyFilters?: { key: string; value: string }[];
      period?: string;
    },
  ) => {
    const params = new URLSearchParams();
    if (filters.posthogEvent) params.set("posthog_event", filters.posthogEvent);
    if (filters.visitedUrl) params.set("visited_url", filters.visitedUrl);
    if (filters.personDistinctId) params.set("person_distinct_id", filters.personDistinctId);
    // Backend only supports has_console_errors=true (filter for sessions WITH errors);
    // omitting the param returns all sessions regardless of console errors.
    if (filters.hasConsoleErrors) params.set("has_console_errors", "true");
    if (filters.minDurationSeconds) params.set("min_duration_seconds", String(filters.minDurationSeconds));
    if (filters.personPropertyFilters && filters.personPropertyFilters.length > 0)
      params.set("person_property_filters", JSON.stringify(filters.personPropertyFilters));
    if (filters.period) params.set("period", filters.period);
    const qs = params.toString();
    return requestBackend<any>(`/api/projects/${projectId}/event-analysis/filtered-patterns/${reportId}${qs ? `?${qs}` : ""}`);
  },

  stats: (projectId: string, period?: string) => {
    const qs = period ? `?period=${period}` : "";
    return requestBackend<{
      sessions_analyzed: number;
      sessions_with_friction: number;
      friction_rate_pct: number;
      delta_vs_previous_pct: number | null;
      total_distinct_users: number;
      users_with_friction: number;
      posthog_total_sessions: number | null;
      posthog_count_fetched_at: string | null;
    }>(`/api/projects/${projectId}/event-analysis/stats${qs}`);
  },

  deleteExample: (projectId: string, reportId: string, patternId: string, sessionId: string) =>
    requestBackend<void>(`/api/projects/${projectId}/event-analysis/patterns/${reportId}/examples`, {
      method: "DELETE",
      body: JSON.stringify({ pattern_id: patternId, session_id: sessionId }),
    }),
};
