"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, useEffect } from "react";
import * as Sentry from "@sentry/nextjs";
import posthog from "posthog-js";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

function AnalyticsUserSync() {
  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.user) {
        Sentry.setUser({
          id: session.user.id,
          email: session.user.email ?? undefined,
        });
        posthog.identify(session.user.id, {
          email: session.user.email ?? undefined,
        });
      } else {
        Sentry.setUser(null);
        posthog.reset();
      }
    });
    return () => subscription.unsubscribe();
  }, []);
  return null;
}

function SessionRefreshOnWake() {
  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        supabase.auth.refreshSession();
      }
    };
    document.addEventListener("visibilitychange", handleVisibility);
    return () => document.removeEventListener("visibilitychange", handleVisibility);
  }, []);
  return null;
}

export default function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: 1, staleTime: 60_000, refetchOnWindowFocus: false },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <AnalyticsUserSync />
      <SessionRefreshOnWake />
      {children}
    </QueryClientProvider>
  );
}
