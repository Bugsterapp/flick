"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { integrations as intApi } from "@/lib/api";
import { Loader2, CheckCircle2, AlertCircle } from "lucide-react";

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
        setTimeout(() => {
          router.push("/dashboard/settings?posthog=connected");
        }, 1500);
      } catch (err: any) {
        setStatus("error");
        setErrorMessage(err.message || "Failed to complete PostHog authorization");
      }
    }

    handleCallback();
  }, [searchParams, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-bugster-bg px-4">
      <div className="w-full max-w-sm text-center">
        {status === "loading" && (
          <div className="space-y-4">
            <Loader2 className="h-10 w-10 animate-spin text-bugster-blue mx-auto" />
            <p className="text-sm font-medium text-bugster-dark">
              Connecting to PostHog...
            </p>
          </div>
        )}

        {status === "success" && (
          <div className="space-y-4">
            <CheckCircle2 className="h-10 w-10 text-green-600 mx-auto" />
            <p className="text-sm font-medium text-bugster-dark">
              PostHog connected successfully! Redirecting...
            </p>
          </div>
        )}

        {status === "error" && (
          <div className="space-y-4">
            <AlertCircle className="h-10 w-10 text-red-500 mx-auto" />
            <p className="text-sm font-medium text-red-600">{errorMessage}</p>
            <button
              onClick={() => router.push("/dashboard/settings")}
              className="px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 border border-transparent shadow-[2px_2px_0px_0px_#1A1A1A] transition-all"
            >
              Back to Settings
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default function PostHogOAuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-bugster-bg px-4">
          <Loader2 className="h-10 w-10 animate-spin text-bugster-blue" />
        </div>
      }
    >
      <PostHogOAuthCallback />
    </Suspense>
  );
}
