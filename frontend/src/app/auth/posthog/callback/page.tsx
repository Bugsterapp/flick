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
          router.push("/dashboard/integrations?posthog=connected");
        }, 1500);
      } catch (err: any) {
        setStatus("error");
        setErrorMessage(err.message || "Failed to complete PostHog authorization");
      }
    }

    handleCallback();
  }, [searchParams, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-vanilla-200 px-4">
      <div className="w-full max-w-sm text-center">
        {status === "loading" && (
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-[30deg] mb-2">
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 50% 0 0)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: -2,
                  x: 2
                }}
                animate={{ opacity: [0, 1, 1, 0, 0] }}
                transition={{ duration: 1.5, repeat: Infinity, times: [0, 0.1, 0.7, 0.8, 1], ease: "linear" }}
              />
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 0 0 50%)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: 10,
                  x: -10
                }}
                animate={{ opacity: [0, 0, 1, 0, 0] }}
                transition={{ duration: 1.5, repeat: Infinity, times: [0, 0.3, 0.4, 0.8, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Connecting to PostHog...</span>
          </div>
        )}

        {status === "success" && (
          <div className="space-y-4">
            <CheckCircle2 className="h-10 w-10 text-green-600 mx-auto" />
            <p className="text-sm font-medium text-dark-900">
              PostHog connected successfully! Redirecting...
            </p>
          </div>
        )}

        {status === "error" && (
          <div className="space-y-4">
            <AlertCircle className="h-10 w-10 text-red-500 mx-auto" />
            <p className="text-sm font-medium text-red-600">{errorMessage}</p>
            <button
              onClick={() => router.push("/dashboard/integrations")}
              className="px-5 py-2.5 bg-sky-500 text-white text-sm font-semibold rounded hover:bg-blue-700 border border-transparent shadow-sm transition-all"
            >
              Back to Settings
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

import { motion } from "framer-motion";

export default function PostHogOAuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-vanilla-100 px-4">
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-[30deg] mb-2">
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 50% 0 0)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: -2,
                  x: 2
                }}
                animate={{ opacity: [0, 1, 1, 0, 0] }}
                transition={{ duration: 1.5, repeat: Infinity, times: [0, 0.1, 0.7, 0.8, 1], ease: "linear" }}
              />
              <motion.img 
                src="/chamaleon-footprint.svg" 
                className="absolute w-16 h-auto object-contain"
                style={{ 
                  clipPath: "inset(0 0 0 50%)",
                  filter: "drop-shadow(0 2px 4px rgba(5,139,255,0.15))",
                  y: 10,
                  x: -10
                }}
                animate={{ opacity: [0, 0, 1, 0, 0] }}
                transition={{ duration: 1.5, repeat: Infinity, times: [0, 0.3, 0.4, 0.8, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Connecting to PostHog...</span>
          </div>
        </div>
      }
    >
      <PostHogOAuthCallback />
    </Suspense>
  );
}
