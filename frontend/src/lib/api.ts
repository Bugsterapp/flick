const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token =
    typeof window !== "undefined" ? localStorage.getItem("token") : null;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (res.status === 401) {
    if (typeof window !== "undefined") {
      localStorage.removeItem("token");
      window.location.href = "/auth/login";
    }
    throw new ApiError("Unauthorized", 401);
  }

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(body.detail || res.statusText, res.status);
  }

  return res.json();
}

// Auth
export const auth = {
  signup: (email: string, password: string) =>
    request<{ access_token: string }>("/api/auth/signup", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<{ id: string; email: string }>("/api/auth/me"),
};

// Projects
export const projects = {
  list: () => request<any[]>("/api/projects/"),
  get: (id: string) => request<any>(`/api/projects/${id}`),
  create: (data: { name: string; posthog_api_key: string; posthog_host: string; posthog_project_id: string }) =>
    request<any>("/api/projects/", { method: "POST", body: JSON.stringify(data) }),
  delete: (id: string) =>
    request<any>(`/api/projects/${id}`, { method: "DELETE" }),
};

// Issues
export const issues = {
  list: (projectId: string, params?: Record<string, string>) => {
    const qs = params ? "?" + new URLSearchParams(params).toString() : "";
    return request<any[]>(`/api/projects/${projectId}/issues/${qs}`);
  },
  get: (projectId: string, issueId: string) =>
    request<any>(`/api/projects/${projectId}/issues/${issueId}`),
  update: (projectId: string, issueId: string, data: any) =>
    request<any>(`/api/projects/${projectId}/issues/${issueId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  stats: (projectId: string) =>
    request<any>(`/api/projects/${projectId}/issues/stats`),
};

// Analysis
export const analysis = {
  start: (projectId: string, sessionCount?: number) =>
    request<any>(`/api/projects/${projectId}/analysis/start`, {
      method: "POST",
      body: JSON.stringify({ session_count: sessionCount || 25 }),
    }),
  runs: (projectId: string) =>
    request<any[]>(`/api/projects/${projectId}/analysis/runs`),
  getRun: (projectId: string, runId: string) =>
    request<any>(`/api/projects/${projectId}/analysis/runs/${runId}`),
};

// Integrations
export const integrations = {
  list: (projectId: string) =>
    request<any[]>(`/api/projects/${projectId}/integrations/`),
  save: (projectId: string, type: string, config: any) =>
    request<any>(`/api/projects/${projectId}/integrations/${type}`, {
      method: "PUT",
      body: JSON.stringify({ config }),
    }),
  delete: (projectId: string, type: string) =>
    request<any>(`/api/projects/${projectId}/integrations/${type}`, {
      method: "DELETE",
    }),
  sendToLinear: (projectId: string, issueId: string) =>
    request<any>(`/api/projects/${projectId}/integrations/linear/send`, {
      method: "POST",
      body: JSON.stringify({ issue_id: issueId }),
    }),
  sendToSlack: (projectId: string, issueId: string) =>
    request<any>(`/api/projects/${projectId}/integrations/slack/send`, {
      method: "POST",
      body: JSON.stringify({ issue_id: issueId }),
    }),
};
