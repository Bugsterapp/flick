"use client";

import { Button } from "./ui/button";

export function Header() {
  return (
    <header className="absolute top-0 left-0 right-0 z-50 pt-6">
      <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 lg:px-10">
        {/* Logo */}
        <a href="/" className="flex items-center gap-2 group w-24 md:w-auto">
          <img src="/flick-logo.svg" alt="Flick Logo" className="h-8 md:h-16 w-auto transition-transform group-hover:scale-105" />
        </a>

        {/* Center Nav */}
        <nav className="hidden lg:flex justify-center items-center gap-8 text-[16px] text-dark-600 font-medium font-sans" role="navigation">
          <a href="#how-it-works" className="hover:text-dark-900 transition-colors">How it works</a>
          <a href="#features" className="hover:text-dark-900 transition-colors">Features</a>
          <a href="#pricing" className="hover:text-dark-900 transition-colors">Pricing</a>
          <a href="#faq" className="hover:text-dark-900 transition-colors">FAQ</a>
        </nav>

        {/* Right CTA / Mobile Menu */}
        <div className="flex items-center justify-end shrink-0 gap-4">
          <Button href="/auth/login" size="large" variant="outline" className="hidden md:inline-flex">
            Log in
          </Button>
          <Button href="/auth/signup" size="large" variant="accent" className="hidden md:inline-flex">
            Try for free
          </Button>
        </div>
      </div>
    </header>
  );
}
