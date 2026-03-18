"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/landing/ui/button";

import { motion } from "framer-motion";

export default function SignupPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setNotice("");
    if (password.length < 6) {
      setError("Password must be at least 6 characters");
      return;
    }
    setLoading(true);
    try {
      const supabase = getSupabaseBrowserClient();
      const { data, error: signupError } = await supabase.auth.signUp({
        email,
        password,
      });
      if (signupError) {
        throw signupError;
      }

      if (!data.session) {
        setNotice(
          "Account created. Check your email to confirm your address, then sign in."
        );
        return;
      }

      router.push("/dashboard");
    } catch (err: any) {
      setError(err.message || "Signup failed");
      setLoading(false);
    }
  }

  return (
    <div className="w-full">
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
            <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">Creating Account...</span>
          </div>
        </div>
      )}

      <div className="mb-6 bg-sky-500/10 border border-sky-500/20 rounded-[14px] px-4 py-3 text-center">
        <p className="font-mono text-xs font-bold text-sky-500 uppercase tracking-wider">Private Beta</p>
        <p className="font-sans text-sm text-dark-600 mt-1">We&apos;re currently in private beta.</p>
      </div>

      <div className="mb-8">
        <h1 className="font-mono text-2xl font-bold tracking-tight text-dark-900 uppercase mb-2">
          Sign Up
        </h1>
        <p className="text-dark-600 font-sans text-sm">
          Start catching silent bugs today. First 500 sessions free.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 mb-6 opacity-50 pointer-events-none">
        {error && (
          <div className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded-flick">
            {error}
          </div>
        )}
        {notice && (
          <div className="text-sm text-green-700 bg-green-50 px-3 py-2 rounded-flick">
            {notice}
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
            minLength={6}
            placeholder="At least 6 characters"
            className="w-full bg-white border-[1.5px] border-dark-900/20 px-4 py-3 font-sans text-dark-900 focus:outline-none focus:border-sky-500 transition-colors rounded-[14px]"
          />
        </div>

        <Button disableScramble={false} type="submit" disabled={loading} className="w-full !py-3.5 !mt-6" size="large" variant="accent">
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Creating account...
            </>
          ) : (
            "CREATE ACCOUNT"
          )}
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-dark-600 font-sans">
        Already have an account?{" "}
        <Link href="/auth/login" className="text-dark-900 hover:text-sky-500 underline underline-offset-4 transition-colors">
          Sign in
        </Link>
      </p>
    </div>
  );
}
