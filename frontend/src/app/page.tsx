"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { isAuthenticated } from "@/lib/auth";
import Link from "next/link";
import { Activity, Eye, Zap, ArrowRight } from "lucide-react";

export default function Home() {
  const router = useRouter();

  useEffect(() => {
    let active = true;
    (async () => {
      const authenticated = await isAuthenticated();
      if (active && authenticated) {
        router.replace("/dashboard");
      }
    })();
    return () => {
      active = false;
    };
  }, [router]);

  return (
    <div className="min-h-screen flex flex-col">
      {/* Nav */}
      <nav className="border-b bg-white px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-2 font-bold text-lg">
          <Activity className="h-5 w-5 text-brand-600" />
          UX Monitor
        </div>
        <div className="flex gap-3">
          <Link
            href="/auth/login"
            className="px-4 py-2 text-sm font-medium text-gray-700 hover:text-gray-900"
          >
            Log in
          </Link>
          <Link
            href="/auth/signup"
            className="px-4 py-2 text-sm font-medium bg-brand-600 text-white rounded-lg hover:bg-brand-700"
          >
            Sign up
          </Link>
        </div>
      </nav>

      {/* Hero */}
      <main className="flex-1 flex items-center justify-center px-6">
        <div className="max-w-2xl text-center">
          <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
            Find UX issues in your
            <span className="text-brand-600"> session replays</span>
          </h1>
          <p className="mt-4 text-lg text-gray-600">
            Connect your PostHog account, and let AI analyze your session
            recordings to automatically detect rage clicks, dead clicks, broken
            flows, and more.
          </p>
          <div className="mt-8 flex justify-center gap-4">
            <Link
              href="/auth/signup"
              className="inline-flex items-center gap-2 px-6 py-3 bg-brand-600 text-white font-medium rounded-lg hover:bg-brand-700"
            >
              Get started <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
          <div className="mt-12 grid grid-cols-3 gap-6 text-left">
            {[
              {
                icon: Eye,
                title: "Session Replay Analysis",
                desc: "Process PostHog recordings with AI to find UX problems",
              },
              {
                icon: Zap,
                title: "Automatic Detection",
                desc: "Rage clicks, dead clicks, errors, slow pages, and more",
              },
              {
                icon: Activity,
                title: "Actionable Issues",
                desc: "Get severity, affected elements, user journey, and technical details",
              },
            ].map((f) => (
              <div key={f.title} className="p-4 rounded-lg border bg-white">
                <f.icon className="h-5 w-5 text-brand-600 mb-2" />
                <h3 className="font-semibold text-sm">{f.title}</h3>
                <p className="text-xs text-gray-500 mt-1">{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </main>
    </div>
  );
}
