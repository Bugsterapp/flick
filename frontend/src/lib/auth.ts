"use client";

import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const TOKEN_REFRESH_BUFFER_SECONDS = 60;

export async function isAuthenticated(): Promise<boolean> {
  const supabase = getSupabaseBrowserClient();
  const { data, error } = await supabase.auth.getSession();
  if (error) {
    return false;
  }
  return !!data.session;
}

export async function getAccessToken(): Promise<string | null> {
  const supabase = getSupabaseBrowserClient();
  const { data, error } = await supabase.auth.getSession();
  if (error || !data.session) return null;

  const expiresAt = data.session.expires_at;
  const now = Math.floor(Date.now() / 1000);

  if (expiresAt && expiresAt - now < TOKEN_REFRESH_BUFFER_SECONDS) {
    const { data: refreshed, error: refreshError } =
      await supabase.auth.refreshSession();
    if (refreshError || !refreshed.session) return null;
    return refreshed.session.access_token;
  }

  return data.session.access_token;
}

export async function signOut(): Promise<void> {
  const supabase = getSupabaseBrowserClient();
  await supabase.auth.signOut();
  if (typeof window !== "undefined") {
    localStorage.removeItem("cachedProjects");
    localStorage.removeItem("currentProjectId");
  }
}
