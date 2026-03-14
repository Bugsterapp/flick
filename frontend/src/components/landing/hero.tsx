"use client";

import { Button } from "./ui/button";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";

const integrations = ["PostHog", "Slack", "Linear"];

export function Hero() {
  return (
    <section className="relative overflow-hidden px-6 pt-32 md:pt-40 flex flex-col items-center pb-12">
      {/* Background Character Watermark and Horizon Line */}
      <div className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
        {/* The horizon line to ground the cut-off character */}
        <div className="absolute top-[85%] md:top-[90%] left-0 right-0 h-[1px] bg-dark-900/10 w-full" />
        
        <img 
          src="/Character_2_shadow (1).svg" 
          alt="" 
          className="absolute bottom-[15%] md:bottom-[10%] left-[-100px] md:left-[-150px] w-[600px] md:w-[1000px] h-auto object-contain mix-blend-multiply"
          aria-hidden="true"
        />
      </div>

      <div className="mx-auto max-w-[1200px] text-center flex flex-col items-center relative z-10 w-full">
        <StaggerContainer className="flex flex-col items-center" staggerDelay={0.1}>
          <StaggerItem>
            <h1 className="font-mono mx-auto max-w-4xl text-5xl font-bold leading-[1.1] tracking-tighter text-dark-900 sm:text-6xl md:text-7xl">
              Every bug your users hit.<br />
              Found automatically.
            </h1>
          </StaggerItem>

          <StaggerItem>
            <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-dark-600 md:text-xl font-medium">
              Automatically analyzes session replays to detect bugs, UX friction,
              and broken flows. Reports land in Slack and Linear ready to fix.
            </p>
          </StaggerItem>

          <StaggerItem>
            <div className="mt-10 flex flex-col items-center gap-8">
              <Button href="/auth/signup" size="large" variant="accent" className="min-w-[200px]">
                Try for free
              </Button>
              <div className="flex items-center gap-3 text-[13px] font-bold uppercase tracking-widest text-dark-400 font-mono">
                <span>Connects with</span>
                <div className="h-px w-8 bg-dark-900/20" />
                <div className="flex items-center gap-4">
                  <img src="/posthog_logo.svg" alt="PostHog" className="h-5 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} />
                  <img src="/slack_logo.png" alt="Slack" className="h-5 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} />
                  <img src="/linearlogo.svg" alt="Linear" className="h-5 opacity-80 mix-blend-multiply" style={{ filter: "brightness(0)" }} />
                </div>
              </div>
            </div>
          </StaggerItem>
        </StaggerContainer>

        {/* Abstract Product Preview */}
        <FadeIn blur delay={0.4} className="mt-20 w-full max-w-5xl translate-y-12">
          <div className="relative rounded-[24px] border border-dark-900 bg-vanilla-100 shadow-xl overflow-hidden p-2">
            <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-sky-500/20 to-transparent" />
            <div className="rounded-[16px] border border-dark-900/10 bg-white p-2">
              {/* Fake UI Header */}
              <div className="flex items-center gap-2 border-b border-dark-900/10 pb-3 mb-3 px-2">
                <div className="flex gap-1.5">
                  <div className="h-3 w-3 rounded-full bg-dark-900/20" />
                  <div className="h-3 w-3 rounded-full bg-dark-900/20" />
                  <div className="h-3 w-3 rounded-full bg-dark-900/20" />
                </div>
                <div className="ml-4 h-4 w-48 rounded-sm bg-vanilla-200" />
              </div>
              {/* Fake UI Body */}
              <div className="flex gap-4 p-2 h-[300px] md:h-[400px]">
                {/* Sidebar */}
                <div className="hidden md:flex flex-col gap-3 w-48 shrink-0 border-r border-dark-900/10 pr-4">
                  <div className="h-6 w-full rounded-sm bg-sky-100" />
                  <div className="h-6 w-3/4 rounded-sm bg-vanilla-200" />
                  <div className="h-6 w-5/6 rounded-sm bg-vanilla-200" />
                  <div className="h-6 w-2/3 rounded-sm bg-vanilla-200" />
                </div>
                {/* Main Content */}
                <div className="flex-1 flex flex-col gap-4">
                  <div className="flex items-center justify-between">
                    <div className="h-6 w-1/3 rounded-sm bg-vanilla-200" />
                    <div className="h-6 w-24 rounded-sm bg-vanilla-200" />
                  </div>
                  {/* List items */}
                  {[1, 2, 3, 4].map((i) => (
                    <div key={i} className="flex items-center gap-4 rounded-md border border-dark-900/10 p-3 flex-1 bg-vanilla-100">
                      <div className="h-10 w-10 rounded-md bg-sky-50 border border-dark-900/10 flex items-center justify-center shrink-0">
                        <div className="h-4 w-4 rounded-sm bg-sky-300" />
                      </div>
                      <div className="flex-1 flex flex-col gap-2">
                        <div className="h-4 w-1/2 rounded-sm bg-dark-900/20" />
                        <div className="h-3 w-1/3 rounded-sm bg-vanilla-300" />
                      </div>
                      <div className="h-6 w-16 rounded-full bg-vanilla-300" />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </FadeIn>
      </div>
    </section>
  );
}
