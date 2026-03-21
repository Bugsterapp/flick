"use client";

import { SectionWrapper } from "./ui/section-wrapper";

const steps = [
  {
    number: "01",
    title: "Connect PostHog",
    description: "Connect your PostHog API key. 3 permissions, 2 minutes. That's it.",
  },
  {
    number: "02",
    title: "AI watches sessions",
    description: "Bugster analyzes every session replay \u2014 silent errors, broken flows, UX friction.",
  },
  {
    number: "03",
    title: "Issues land in Slack",
    description: "Bug reports land in Slack and Linear with steps to reproduce and a link to the exact moment.",
  },
];

export function HowItWorks() {
  return (
    <SectionWrapper id="how-it-works" className="border-y border-dark-900/10 relative overflow-hidden bg-vanilla-200">
      <div className="mx-auto max-w-[1200px]">
        <div className="mb-16 md:mb-24 flex flex-col items-center text-center">
          <p className="font-mono text-xs font-bold uppercase tracking-widest text-sky-500 mb-3">
            Setup
          </p>
          <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
            Set up in minutes
          </h2>
        </div>

        <div className="relative">
          {/* Connector Line (Desktop) */}
          <div className="hidden md:block absolute top-6 left-24 right-24 h-px bg-dark-900/10">
            <div className="absolute top-0 left-0 h-full w-full bg-dark-900" />
          </div>

          <div className="grid gap-12 md:gap-6 md:grid-cols-3 relative z-10">
            {steps.map((step) => (
              <div key={step.number} className="flex flex-col items-center text-center">
                <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md bg-vanilla-100 border border-dark-900/10 shadow-sm">
                  <span className="font-mono text-sm font-bold text-dark-900">
                    {step.number}
                  </span>
                </div>
                <h3 className="font-mono text-xl font-semibold text-dark-900 mb-2">
                  {step.title}
                </h3>
                <p className="text-dark-600 leading-relaxed font-medium px-4">
                  {step.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </SectionWrapper>
  );
}
