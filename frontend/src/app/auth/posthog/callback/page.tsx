"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { integrations as intApi } from "@/lib/api";
import { Loader2, AlertCircle } from "lucide-react";

function PostHogOAuthCallback() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [status, setStatus] = useState<"loading" | "success" | "error">("loading");
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    async function handleCallback() {
      const code = searchParams.get("code");
      const state = searchParams.get("state");
      const errorParam = searchParams.get("error");

      if (errorParam) {
        setStatus("error");
        setErrorMessage(searchParams.get("error_description") || "Authorization was denied");
        return;
      }

      if (!code || !state) {
        setStatus("error");
        setErrorMessage("Missing authorization code or state parameter");
        return;
      }

      const savedState = sessionStorage.getItem("posthog_oauth_state");
      if (!savedState || savedState !== state) {
        setStatus("error");
        setErrorMessage("Invalid state parameter — possible CSRF attack");
        return;
      }

      const codeVerifier = sessionStorage.getItem("posthog_oauth_code_verifier");
      if (!codeVerifier) {
        setStatus("error");
        setErrorMessage("Missing PKCE code verifier — please try connecting again");
        return;
      }

      const projectId = state.split(":")[0];
      if (!projectId) {
        setStatus("error");
        setErrorMessage("Could not determine project from state");
        return;
      }

      try {
        await intApi.posthogOAuthCallback(projectId, code, codeVerifier);
        sessionStorage.removeItem("posthog_oauth_state");
        sessionStorage.removeItem("posthog_oauth_code_verifier");
        setStatus("success");
        router.push("/dashboard/integrations?posthog=connected");
      } catch (err: any) {
        setStatus("error");
        setErrorMessage(err.message || "Failed to complete PostHog authorization");
      }
    }

    handleCallback();
  }, [searchParams, router]);

  if (status === "error") {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-vanilla-100">
        <div className="text-center max-w-sm mx-auto space-y-4">
          <AlertCircle className="h-8 w-8 text-red-500 mx-auto" />
          <p className="text-sm font-medium text-red-600">{errorMessage}</p>
          <button
            onClick={() => router.push("/dashboard/integrations")}
            className="px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-black transition-colors active:scale-[0.97]"
          >
            Back to Integrations
          </button>
        </div>
      </div>
    );
  }

  return <LoadingScreen />;
}

function LoadingScreen() {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-vanilla-100">
      <div className="flex flex-col items-center gap-3">
        <Loader2 className="h-5 w-5 text-dark-600/40 animate-spin" />
        <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">
          Connecting...
        </span>
      </div>
    </div>
  );
}

export default function PostHogOAuthCallbackPage() {
  return (
    <Suspense fallback={<LoadingScreen />}>
      <PostHogOAuthCallback />
    </Suspense>
  );
}
