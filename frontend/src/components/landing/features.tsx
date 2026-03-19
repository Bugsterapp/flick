"use client";

import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";
import { SpotlightCard } from "./ui/spotlight-card";
import { Eye, ShieldAlert, FileText, Users } from "lucide-react";

export function Features() {
  return (
    <SectionWrapper id="features" className="relative z-10">
      <div className="mx-auto max-w-2xl text-center mb-16">
        <FadeIn blur>
          <p className="font-mono text-xs font-bold uppercase tracking-widest text-sky-500 mb-3">
            Platform Capabilities
          </p>
          <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
            Everything you need to ship perfect software
          </h2>
        </FadeIn>
      </div>

      <StaggerContainer className="grid grid-cols-1 md:grid-cols-3 gap-4" staggerDelay={0.1}>
        {/* Large Feature 1 (Spans 2 columns) */}
        <StaggerItem blur className="md:col-span-2">
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <Eye className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              AI watches every session
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Bugster connects to your session replays and analyzes every user session. 
              The AI understands what users are trying to do and flags when something goes wrong.
            </p>
          </SpotlightCard>
        </StaggerItem>

        {/* Small Feature 2 */}
        <StaggerItem blur>
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <ShieldAlert className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Catch silent issues
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Silent errors no one logged. Forms that submit but don't save. 
              Flows that break quietly.
            </p>
          </SpotlightCard>
        </StaggerItem>

        {/* Small Feature 3 */}
        <StaggerItem blur>
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <FileText className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Detailed reports
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              Every issue comes with full context: steps to reproduce, session link, and severity.
            </p>
          </SpotlightCard>
        </StaggerItem>

        {/* Large Feature 4 (Spans 2 columns) */}
        <StaggerItem blur className="md:col-span-2">
          <SpotlightCard className="h-full flex flex-col p-8 sm:p-10">
            <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md border border-dark-900/10 text-dark-900 shadow-sm">
              <Users className="h-6 w-6" />
            </div>
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-3 tracking-tight">
              Know exactly who was affected
            </h3>
            <p className="text-dark-600 leading-relaxed font-medium">
              For every bug, see the list of users who hit it. Understand the real blast radius. 
              Notify affected users that you're working on it, and again when it's fixed.
            </p>
          </SpotlightCard>
        </StaggerItem>
      </StaggerContainer>
    </SectionWrapper>
  );
}
