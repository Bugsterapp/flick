"use client";

import { useEffect, useState } from "react";
import { Button } from "./ui/button";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export function Header() {
  const [isLoggedIn, setIsLoggedIn] = useState<boolean | null>(null);

  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    supabase.auth.getSession().then(({ data }) => {
      setIsLoggedIn(!!data.session);
    });
  }, []);

  return (
    <header className="absolute top-0 left-0 right-0 z-50 pt-6">
      <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 lg:px-10">
        {/* Logo */}
        <a href="/" className="flex items-center gap-2 group w-24 md:w-auto">
          <img src="/Bugster-Logo.svg" alt="Bugster logo" className="h-7 md:h-10 w-auto transition-transform group-hover:scale-105" />
        </a>

        {/* Center Nav */}
        <nav className="hidden lg:flex justify-center items-center gap-8 text-lg text-dark-600 font-medium font-sans" role="navigation">
          <a href="/#how-it-works" className="hover:text-dark-900 transition-colors">How it works</a>
          <a href="/#features" className="hover:text-dark-900 transition-colors">Features</a>
          <a href="/#pricing" className="hover:text-dark-900 transition-colors">Pricing</a>
          <a href="/blog" className="hover:text-dark-900 transition-colors">Blog</a>
        </nav>

        {/* Right CTA */}
        <div className="flex items-center justify-end shrink-0 gap-4">
          {isLoggedIn ? (
            <Button href="/dashboard" size="large" variant="accent" className="hidden md:inline-flex">
              Dashboard
            </Button>
          ) : (
            <>
              <Button href="/auth/login" size="large" variant="outline" className="hidden md:inline-flex">
                Log in
              </Button>
              <Button href="/auth/signup" size="large" variant="accent" className="hidden md:inline-flex">
                Try for free
              </Button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
