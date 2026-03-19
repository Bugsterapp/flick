"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/landing/ui/button";

import { motion } from "framer-motion";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    supabase.auth.getSession().then(({ data }) => {
      if (data.session) {
        router.replace("/dashboard");
      }
    });
  }, [router]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const supabase = getSupabaseBrowserClient();
      const { error: loginError } = await supabase.auth.signInWithPassword({
        email,
        password,
      });
      if (loginError) {
        throw loginError;
      }
      router.push("/dashboard");
    } catch (err: any) {
      setError(err.message || "Login failed");
      setLoading(false);
    }
  }

  return (
    <div className="w-full max-w-[400px]">
      {loading && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-vanilla-100">
          <div className="flex flex-col items-center justify-center h-full gap-4">
            <div className="relative w-16 h-16 flex items-center justify-center -rotate-45 mb-2">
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
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.1, 0.4, 0.5, 1], ease: "linear" }}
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
                animate={{ opacity: [0, 0, 1, 1, 0] }}
                transition={{ duration: 2, repeat: Infinity, times: [0, 0.5, 0.6, 0.9, 1], ease: "linear" }}
              />
            </div>
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Signing in</span>
          </div>
        </div>
      )}

      <div className="mb-8">
        <h1 className="font-mono text-2xl font-bold tracking-tight text-dark-900 uppercase mb-2">
          Login
        </h1>
        <p className="text-dark-600 font-sans text-sm">
          Welcome back to Bugster!
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 mb-6">
        {error && (
          <div className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded-flick">
            {error}
          </div>
        )}

        <div className="space-y-1">
          <label htmlFor="email" className="block font-sans text-xs font-medium text-dark-600 ml-1">
            Email address *
          </label>
          <input
            type="email"
            id="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            className="w-full bg-white border-[1.5px] border-dark-900/20 px-4 py-3 font-sans text-dark-900 focus:outline-none focus:border-sky-500 transition-colors rounded-[14px]"
          />
        </div>

        <div className="space-y-1">
          <label htmlFor="password" className="block font-sans text-xs font-medium text-dark-600 ml-1">
            Password
          </label>
          <input
            type="password"
            id="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className="w-full bg-white border-[1.5px] border-dark-900/20 px-4 py-3 font-sans text-dark-900 focus:outline-none focus:border-sky-500 transition-colors rounded-[14px]"
          />
        </div>

        <Button disableScramble={false} type="submit" disabled={loading} className="w-full !py-3.5 !mt-6" size="large" variant="accent">
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Authenticating...
            </>
          ) : (
            "CONTINUE"
          )}
        </Button>
      </form>

      <div className="mt-8 bg-vanilla-200 border border-dark-900/10 rounded-[14px] p-4">
        <p className="font-sans text-sm text-dark-900 font-medium leading-relaxed">
          "The response was mind blowing. What used to take us hours reproducing a bug now takes one second."
        </p>
        <p className="font-sans text-xs text-dark-600 mt-2">
          - Engineering Manager using <span className="font-bold text-dark-900">Bugster</span>
        </p>
      </div>

      <p className="mt-8 text-center text-sm text-dark-600 font-sans">
        Don't have an account?{" "}
        <Link href="/auth/signup" className="text-dark-900 hover:text-sky-500 underline underline-offset-4 transition-colors">
          Sign up
        </Link>
      </p>
    </div>
  );
}
