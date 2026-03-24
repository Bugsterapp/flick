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
      .select("id,name,posthog_host,posthog_project_id,review_required,analysis_filters,posthog_status,posthog_status_message,created_at")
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
      .select("id,name,posthog_host,posthog_project_id,review_required,analysis_filters,posthog_status,posthog_status_message,created_at")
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

  update: (id: string, data: { review_required?: boolean; analysis_filters?: { person_distinct_id?: string; visited_url?: string; min_duration_seconds?: number; has_console_errors?: boolean } | null }) =>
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

export const issues = {
  list: async (projectId: string, params?: Record<string, string>) => {
    const supabase = getSupabaseBrowserClient();
    const limit = Number(params?.limit || 50);
    const offset = Number(params?.offset || 0);

    let query = supabase
      .from("issues")
      .select("*")
      .eq("project_id", projectId)
      .order("created_at", { ascending: false })
      .range(offset, offset + limit - 1);

    if (params?.severity) {
      query = query.eq("severity", params.severity);
    }
    if (params?.type) {
      query = query.eq("type", params.type);
    }
    if (params?.status) {
      query = query.eq("status", params.status);
    }
    if (params?.session_id) {
      query = query.eq("session_id", params.session_id);
    }
    if (params?.source) {
      query = query.eq("source", params.source);
    }

    const { data, error } = await query;
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  get: async (projectId: string, issueId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issues")
      .select("*")
      .eq("project_id", projectId)
      .eq("id", issueId)
      .single();
    if (error) {
      mapSupabaseError(error);
    }
    return data;
  },

  update: async (projectId: string, issueId: string, data: any) => {
    const supabase = getSupabaseBrowserClient();
    const { data: updated, error } = await supabase
      .from("issues")
      .update(data)
      .eq("project_id", projectId)
      .eq("id", issueId)
      .select("*")
      .single();
    if (error) {
      mapSupabaseError(error);
    }
    return updated;
  },

  delete: async (projectId: string, issueId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { error } = await supabase
      .from("issues")
      .delete()
      .eq("project_id", projectId)
      .eq("id", issueId);
    if (error) {
      mapSupabaseError(error);
    }
  },

  stats: async (projectId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issues")
      .select("severity,status,source")
      .eq("project_id", projectId);
    if (error) {
      mapSupabaseError(error);
    }

    const bySeverity: Record<string, number> = {};
    const byStatus: Record<string, number> = {};
    const bySource: Record<string, number> = {};
    for (const issue of data || []) {
      bySeverity[issue.severity] = (bySeverity[issue.severity] || 0) + 1;
      byStatus[issue.status] = (byStatus[issue.status] || 0) + 1;
      if (issue.source) {
        bySource[issue.source] = (bySource[issue.source] || 0) + 1;
      }
    }

    return { by_severity: bySeverity, by_status: byStatus, by_source: bySource };
  },

  listBySession: async (projectId: string, sessionId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issues")
      .select("*")
      .eq("project_id", projectId)
      .eq("session_id", sessionId)
      .order("created_at", { ascending: false });
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  getRelated: async (projectId: string, issueId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data: issue, error: issueError } = await supabase
      .from("issues")
      .select("fingerprint")
      .eq("project_id", projectId)
      .eq("id", issueId)
      .single();
    if (issueError) {
      mapSupabaseError(issueError);
    }
    if (!issue?.fingerprint) {
      return [];
    }
    const { data, error } = await supabase
      .from("issues")
      .select("*")
      .eq("project_id", projectId)
      .eq("fingerprint", issue.fingerprint)
      .neq("id", issueId)
      .order("created_at", { ascending: false })
      .limit(50);
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  enableReplayEmbed: async (projectId: string, issueId: string) =>
    requestBackend<any>(
      `/api/projects/${projectId}/issues/${issueId}/enable-replay-embed`,
      { method: "POST" },
    ),
};

export const issueGroups = {
  list: async (projectId: string, params?: Record<string, string>) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", params.limit);
    if (params?.offset) qs.set("offset", params.offset);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.type) qs.set("type", params.type);
    if (params?.status) qs.set("status", params.status);
    if (params?.source) qs.set("source", params.source);
    if (params?.feedback) qs.set("feedback", params.feedback);
    if (params?.user) qs.set("affected_user", params.user);
    if (params?.view) qs.set("view", params.view);
    if (params?.sort_by) qs.set("sort_by", params.sort_by);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<{ data: any[]; count: number }>(
      `/api/projects/${projectId}/issue-groups/${suffix}`,
    );
  },

  get: (projectId: string, groupId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/${groupId}`),

  occurrences: (projectId: string, groupId: string) =>
    requestBackend<any[]>(
      `/api/projects/${projectId}/issue-groups/${groupId}/occurrences`,
    ),

  occurrenceDetail: (projectId: string, groupId: string, occurrenceId: string) =>
    requestBackend<any>(
      `/api/projects/${projectId}/issue-groups/${groupId}/occurrences/${occurrenceId}`,
    ),

  stats: (projectId: string) =>
    requestBackend<{ by_severity: Record<string, number>; by_status: Record<string, number>; by_source: Record<string, number> }>(
      `/api/projects/${projectId}/issue-groups/stats`,
    ),

  update: (projectId: string, groupId: string, data: any) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/${groupId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (projectId: string, groupId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/${groupId}`, {
      method: "DELETE",
    }),

  affectedUsers: (projectId: string): Promise<string[]> =>
    requestBackend<string[]>(
      `/api/projects/${projectId}/issue-groups/affected-users`,
    ),

  merge: (projectId: string, groupIds: string[]) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/merge`, {
      method: "POST",
      body: JSON.stringify({ group_ids: groupIds }),
    }),

  split: (projectId: string, groupId: string, issueIds: string[], title?: string) =>
    requestBackend<{ original_group: any; new_group: any }>(
      `/api/projects/${projectId}/issue-groups/${groupId}/split`,
      {
        method: "POST",
        body: JSON.stringify({ issue_ids: issueIds, title }),
      },
    ),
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

export const pendingIssues = {
  list: (projectId: string, reviewStatus?: string) =>
    requestBackend<any[]>(
      `/api/projects/${projectId}/pending-issues/?review_status=${reviewStatus ?? "pending"}`,
    ),

  /** Grouped by fingerprint (same shape as issue board). */
  grouped: (projectId: string, reviewStatus?: string) =>
    requestBackend<any[]>(
      `/api/projects/${projectId}/pending-issues/grouped?review_status=${reviewStatus ?? "pending"}`,
    ),

  get: (projectId: string, id: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}`),

  /** All sessions in the same fingerprint + review_status as this pending row. */
  bundle: (projectId: string, id: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/bundle/${id}`),

  approve: (projectId: string, id: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}/approve`, {
      method: "POST",
    }),

  approveBundle: (projectId: string, id: string, body: { pending_issue_ids: string[] }) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/bundle/${id}/approve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  reject: (projectId: string, id: string, reason?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason: reason || null }),
    }),

  rejectBundle: (projectId: string, id: string, reason?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/bundle/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason: reason || null }),
    }),

  approveAll: (projectId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/approve-all`, {
      method: "POST",
    }),

  stats: (projectId: string) =>
    requestBackend<{ pending: number; approved: number; rejected: number }>(
      `/api/projects/${projectId}/pending-issues/stats`,
    ),

  enableReplayEmbed: (projectId: string, id: string) =>
    requestBackend<any>(
      `/api/projects/${projectId}/pending-issues/${id}/enable-replay-embed`,
      { method: "POST" },
    ),

  bulkAction: (projectId: string, body: { canonical_pending_ids: string[]; action: string; reason?: string }) =>
    requestBackend<{ ok: boolean; affected_count: number }>(
      `/api/projects/${projectId}/pending-issues/bulk-action`,
      { method: "POST", body: JSON.stringify(body) },
    ),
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

export const insights = {
  getReport: (projectId: string, params?: { period?: string; date?: string }) => {
    const qs = new URLSearchParams();
    if (params?.period) qs.set("period", params.period);
    if (params?.date) qs.set("date", params.date);
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any>(`/api/projects/${projectId}/insights/report${suffix}`);
  },

  getSessions: (projectId: string, params?: {
    drop_off_page?: string;
    sentiment?: string;
    session_ids?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.drop_off_page) qs.set("drop_off_page", params.drop_off_page);
    if (params?.sentiment) qs.set("sentiment", params.sentiment);
    if (params?.session_ids) qs.set("session_ids", params.session_ids);
    if (params?.date_from) qs.set("date_from", params.date_from);
    if (params?.date_to) qs.set("date_to", params.date_to);
    if (params?.limit) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any[]>(`/api/projects/${projectId}/insights/sessions${suffix}`);
  },

  generate: (projectId: string, params?: { period?: string; date?: string }) => {
    const qs = new URLSearchParams();
    if (params?.period) qs.set("period", params.period);
    if (params?.date) qs.set("date", params.date);
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any>(`/api/projects/${projectId}/insights/generate${suffix}`, {
      method: "POST",
    });
  },

  stats: (projectId: string) =>
    requestBackend<{ total_summaries: number; earliest_date: string | null; latest_date: string | null }>(
      `/api/projects/${projectId}/insights/stats`,
    ),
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

export const auditLogs = {
  list: async (projectId: string, params?: Record<string, string>) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set("limit", params.limit);
    if (params?.offset) qs.set("offset", params.offset);
    if (params?.status) qs.set("status", params.status);
    if (params?.run_id) qs.set("run_id", params.run_id);
    if (params?.session_id) qs.set("session_id", params.session_id);
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any[]>(
      `/api/projects/${projectId}/audit-logs/${suffix}`,
    );
  },

  stats: (projectId: string) =>
    requestBackend<{ total: number; success: number; failed: number; skipped: number; skipped_duplicate: number }>(
      `/api/projects/${projectId}/audit-logs/stats`,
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
    },
  ) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/start`, {
      method: "POST",
      body: JSON.stringify({
        session_count: sessionCount ?? 25,
        force_reprocess: forceReprocess || false,
        ...(sessionIds && sessionIds.length > 0 ? { session_ids: sessionIds } : {}),
        ...(filters && Object.values(filters).some((v) => v != null && v !== "" && v !== false)
          ? { filters }
          : {}),
      }),
    }),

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

  patterns: (projectId: string) =>
    requestBackend<any[]>(`/api/projects/${projectId}/event-analysis/patterns`),

  getPattern: (projectId: string, reportId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/event-analysis/patterns/${reportId}`),
};
