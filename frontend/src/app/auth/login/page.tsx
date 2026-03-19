"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/landing/ui/button";

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" xmlns="http://www.w3.org/2000/svg">
      <path d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 01-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z" fill="#4285F4"/>
      <path d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 009 18z" fill="#34A853"/>
      <path d="M3.964 10.71A5.41 5.41 0 013.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 000 9c0 1.452.348 2.827.957 4.042l3.007-2.332z" fill="#FBBC05"/>
      <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 00.957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z" fill="#EA4335"/>
    </svg>
  );
}

function friendlyError(msg: string): string {
  if (msg.includes("Invalid login credentials")) {
    return "Incorrect email or password. If you signed up with Google, use the Google button below.";
  }
  return msg;
}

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
      if (loginError) throw loginError;
      router.push("/dashboard");
    } catch (err: any) {
      setError(friendlyError(err.message || "Login failed"));
      setLoading(false);
    }
  }

  async function handleGoogleSignIn() {
    setError("");
    const supabase = getSupabaseBrowserClient();
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: window.location.origin + "/auth/callback",
      },
    });
    if (error) {
      setError(error.message);
    }
  }

  return (
    <div className="w-full max-w-[400px]">
      {loading && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-vanilla-100">
          <div className="flex flex-col items-center gap-3">
            <Loader2 className="h-5 w-5 text-dark-600/40 animate-spin" />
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

      <button
        onClick={handleGoogleSignIn}
        disabled={loading}
        type="button"
        className="w-full flex items-center justify-center gap-3 px-4 py-3 bg-white border-[1.5px] border-dark-900/20 rounded-[14px] text-sm font-medium text-dark-900 hover:bg-vanilla-100 transition-colors active:scale-[0.97] disabled:opacity-50"
      >
        <GoogleIcon />
        Continue with Google
      </button>

      <div className="relative my-6">
        <div className="absolute inset-0 flex items-center">
          <div className="w-full border-t border-dark-900/10" />
        </div>
        <div className="relative flex justify-center text-xs">
          <span className="bg-white px-3 text-dark-600/50 font-mono uppercase tracking-wider">or</span>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 mb-6">
        {error && (
          <div className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded-[14px]">
            {error}
          </div>
        )}

        <div className="space-y-1">
          <label htmlFor="email" className="block font-sans text-xs font-medium text-dark-600 ml-1">
            Email address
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

        <Button type="submit" disabled={loading} className="w-full !py-3.5 !mt-6" size="large" variant="accent">
          {loading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Signing in...
            </>
          ) : (
            "CONTINUE"
          )}
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-dark-600 font-sans">
        Don&apos;t have an account?{" "}
        <Link href="/auth/signup" className="text-dark-900 hover:text-sky-500 underline underline-offset-4 transition-colors">
          Sign up
        </Link>
      </p>
    </div>
  );
}
