"use client";

import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";
import { SpotlightCard } from "./ui/spotlight-card";
import { Eye, Bell, FileText, Zap } from "lucide-react";

export function Features() {
  return (
    <SectionWrapper id="features" className="relative z-10">
      <div className="mx-auto max-w-2xl text-center mb-16">
        <FadeIn blur>
          <p className="font-mono text-xs font-bold uppercase tracking-widest text-sky-500 mb-3">
            Why Bugster
          </p>
          <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
            Stop watching replays. Start catching bugs.
          </h2>
        </FadeIn>
      </div>

      <StaggerContainer className="grid grid-cols-1 md:grid-cols-3 gap-4" staggerDelay={0.1}>
        <StaggerItem blur className="md:col-span-2">
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <Eye className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Watch 100% of sessions, not 5%
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Your team pays for PostHog replays but barely reviews them.
              Bugster watches every session so bugs hiding in the other 95%
              stop silently churning your users.
            </p>
          </SpotlightCard>
        </StaggerItem>

        <StaggerItem blur>
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <Bell className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Find bugs before your users report them
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Stop waiting for support tickets. Get alerted in Slack minutes
              after something breaks, not days later.
            </p>
          </SpotlightCard>
        </StaggerItem>

        <StaggerItem blur>
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <FileText className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Full-context bug reports
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Every issue comes with reproduction steps, console and network
              data, affected user counts, and a direct link to the exact
              moment in the replay.
            </p>
          </SpotlightCard>
        </StaggerItem>

        <StaggerItem blur className="md:col-span-2">
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <Zap className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Setup in minutes, bugs from day one
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              No SDK, no instrumentation, no migration. Connect PostHog
              and Slack, and your first 500 sessions are analyzed immediately.
            </p>
          </SpotlightCard>
        </StaggerItem>
      </StaggerContainer>
    </SectionWrapper>
  );
}
