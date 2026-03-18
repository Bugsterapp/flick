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
      .select("id,name,posthog_host,posthog_project_id,review_required,created_at")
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
      .select("id,name,posthog_host,posthog_project_id,review_required,created_at")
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

  update: (id: string, data: { review_required?: boolean }) =>
    requestBackend<any>(`/api/projects/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (id: string) => requestBackend<any>(`/api/projects/${id}`, { method: "DELETE" }),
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
    const supabase = getSupabaseBrowserClient();
    const limit = Number(params?.limit || 25);
    const offset = Number(params?.offset || 0);

    let query = supabase
      .from("issue_groups")
      .select("*", { count: "exact" })
      .eq("project_id", projectId)
      .order("last_seen", { ascending: false })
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
    if (params?.source) {
      query = query.eq("source", params.source);
    }
    if (params?.user) {
      query = query.filter("affected_users", "cs", JSON.stringify([params.user]));
    }
    if (params?.feedback) {
      if (params.feedback === "none") {
        query = query.is("feedback", null);
      } else {
        query = query.eq("feedback", params.feedback);
      }
    }

    const { data, error, count } = await query;
    if (error) {
      mapSupabaseError(error);
    }
    return { data: data || [], count: count ?? 0 };
  },

  get: async (projectId: string, groupId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issue_groups")
      .select("*")
      .eq("project_id", projectId)
      .eq("id", groupId)
      .single();
    if (error) {
      mapSupabaseError(error);
    }
    return data;
  },

  occurrences: async (projectId: string, groupId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issues")
      .select("*")
      .eq("project_id", projectId)
      .eq("group_id", groupId)
      .order("created_at", { ascending: false })
      .limit(50);
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  stats: async (projectId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("issue_groups")
      .select("severity,status,source")
      .eq("project_id", projectId);
    if (error) {
      mapSupabaseError(error);
    }

    const bySeverity: Record<string, number> = {};
    const byStatus: Record<string, number> = {};
    const bySource: Record<string, number> = {};
    for (const group of data || []) {
      bySeverity[group.severity] = (bySeverity[group.severity] || 0) + 1;
      byStatus[group.status] = (byStatus[group.status] || 0) + 1;
      if (group.source) {
        bySource[group.source] = (bySource[group.source] || 0) + 1;
      }
    }

    return { by_severity: bySeverity, by_status: byStatus, by_source: bySource };
  },

  update: (projectId: string, groupId: string, data: any) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/${groupId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (projectId: string, groupId: string) =>
    requestBackend<any>(`/api/projects/${projectId}/issue-groups/${groupId}`, {
      method: "DELETE",
    }),

  affectedUsers: async (projectId: string): Promise<string[]> => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase.rpc("get_affected_users", {
      p_project_id: projectId,
    });
    if (error) mapSupabaseError(error);
    return (data || []).map((r: any) => r.user_label);
  },
};

export const analysis = {
  config: (projectId: string) =>
    requestBackend<{ max_session_count: number }>(
      `/api/projects/${projectId}/analysis/config`,
    ),

  start: (projectId: string, sessionCount?: number, forceReprocess?: boolean, sessionIds?: string[], detectionMode?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/analysis/start`, {
      method: "POST",
      body: JSON.stringify({
        session_count: sessionCount ?? 10,
        force_reprocess: forceReprocess || false,
        ...(sessionIds && sessionIds.length > 0 ? { session_ids: sessionIds } : {}),
        detection_mode: "unified",
      }),
    }),

  runs: async (projectId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("analysis_runs")
      .select("*")
      .eq("project_id", projectId)
      .order("started_at", { ascending: false })
      .limit(10);
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  getRun: async (projectId: string, runId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("analysis_runs")
      .select("*")
      .eq("project_id", projectId)
      .eq("id", runId)
      .single();
    if (error) {
      mapSupabaseError(error);
    }
    return data;
  },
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
  overview: (projectId: string, params?: { run_id?: string; days?: number }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set("run_id", params.run_id);
    if (params?.days) qs.set("days", String(params.days));
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any>(`/api/projects/${projectId}/metrics/overview${suffix}`);
  },

  detectors: (projectId: string, params?: { run_id?: string; days?: number }) => {
    const qs = new URLSearchParams();
    if (params?.run_id) qs.set("run_id", params.run_id);
    if (params?.days) qs.set("days", String(params.days));
    const suffix = qs.toString() ? `?${qs}` : "";
    return requestBackend<any>(`/api/projects/${projectId}/metrics/detectors${suffix}`);
  },
};

export const pendingIssues = {
  list: (projectId: string, reviewStatus?: string) =>
    requestBackend<any[]>(
      `/api/projects/${projectId}/pending-issues/?review_status=${reviewStatus ?? "pending"}`,
    ),

  get: (projectId: string, id: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}`),

  approve: (projectId: string, id: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}/approve`, {
      method: "POST",
    }),

  reject: (projectId: string, id: string, reason?: string) =>
    requestBackend<any>(`/api/projects/${projectId}/pending-issues/${id}/reject`, {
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
};

export const auditLogs = {
  list: async (projectId: string, params?: Record<string, string>) => {
    const supabase = getSupabaseBrowserClient();
    const limit = Number(params?.limit || 50);
    const offset = Number(params?.offset || 0);

    let query = supabase
      .from("session_processing_logs")
      .select("*")
      .eq("project_id", projectId)
      .order("processed_at", { ascending: false })
      .range(offset, offset + limit - 1);

    if (params?.status) {
      query = query.eq("status", params.status);
    }
    if (params?.run_id) {
      query = query.eq("run_id", params.run_id);
    }
    if (params?.session_id) {
      query = query.ilike("session_id", `%${params.session_id}%`);
    }

    const { data, error } = await query;
    if (error) {
      mapSupabaseError(error);
    }
    return data || [];
  },

  stats: async (projectId: string) => {
    const supabase = getSupabaseBrowserClient();
    const { data, error } = await supabase
      .from("session_processing_logs")
      .select("status")
      .eq("project_id", projectId);
    if (error) {
      mapSupabaseError(error);
    }

    const counts: Record<string, number> = {
      total: 0,
      success: 0,
      failed: 0,
      skipped: 0,
      skipped_duplicate: 0,
    };
    for (const log of data || []) {
      counts.total++;
      counts[log.status] = (counts[log.status] || 0) + 1;
    }
    return counts;
  },
};
