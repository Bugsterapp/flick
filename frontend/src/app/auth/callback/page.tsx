"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { Loader2 } from "lucide-react";

export default function AuthCallbackPage() {
  const router = useRouter();

  useEffect(() => {
    const supabase = getSupabaseBrowserClient();

    const { data: { subscription } } = supabase.auth.onAuthStateChange((event) => {
      if (event === "SIGNED_IN") {
        router.replace("/dashboard");
      }
    });

    supabase.auth.getSession().then(({ data }) => {
      if (data.session) {
        router.replace("/dashboard");
      }
    });

    return () => subscription.unsubscribe();
  }, [router]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-vanilla-100">
      <div className="flex flex-col items-center gap-3">
        <Loader2 className="h-5 w-5 text-dark-600/40 animate-spin" />
        <span className="font-mono text-[11px] font-medium tracking-widest uppercase text-dark-600/50">
          Signing in...
        </span>
      </div>
    </div>
  );
}
