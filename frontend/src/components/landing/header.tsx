"use client";

import { motion } from "framer-motion";
import { Button } from "./ui/button";

export function Header() {
  return (
    <motion.header
      className="absolute top-0 left-0 right-0 z-50 pt-6"
      initial={{ y: -20, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.5, ease: "easeOut" }}
    >
      <div className="mx-auto flex max-w-[1400px] items-center justify-between px-6 lg:px-10">
        {/* Logo */}
        <a href="/" className="flex items-center gap-2 group">
          <img src="/flick-logo.svg" alt="Flick Logo" className="h-16 w-auto transition-transform group-hover:scale-105" />
        </a>

        {/* Center Nav */}
        <nav className="hidden lg:flex justify-center items-center gap-8 text-[16px] text-dark-600 font-medium font-sans" role="navigation">
          <a href="#how-it-works" className="hover:text-dark-900 transition-colors">How it works</a>
          <a href="#features" className="hover:text-dark-900 transition-colors">Features</a>
          <a href="#pricing" className="hover:text-dark-900 transition-colors">Pricing</a>
          <a href="#faq" className="hover:text-dark-900 transition-colors">FAQ</a>
        </nav>

        {/* Right CTA */}
        <div className="flex items-center justify-end shrink-0">
          <Button href="/auth/signup" size="small" variant="accent">
            Try for free
          </Button>
        </div>
      </div>
    </motion.header>
  );
}
