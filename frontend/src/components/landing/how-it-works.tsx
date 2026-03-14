"use client";

import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";
import { motion } from "framer-motion";

const steps = [
  {
    number: "01",
    title: "Connect PostHog",
    description: "Link your PostHog account and Flick starts analyzing replays.",
  },
  {
    number: "02",
    title: "AI watches sessions",
    description: "Flick detects bugs, silent errors, and UX issues as they happen.",
  },
  {
    number: "03",
    title: "Issues land in Slack",
    description: "Detailed bug reports with reproduction steps and session links.",
  },
];

export function HowItWorks() {
  return (
    <SectionWrapper id="how-it-works" className="border-y border-dark-900/10 relative overflow-hidden bg-vanilla-200">
      <div className="mx-auto max-w-[1200px]">
        <div className="mb-16 md:mb-24 flex flex-col items-center text-center">
          <FadeIn blur>
            <p className="font-mono text-xs font-bold uppercase tracking-widest text-sky-500 mb-3">
              Setup
            </p>
            <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
              Set up in 1 minute
            </h2>
          </FadeIn>
        </div>

        <div className="relative">
          {/* Connector Line (Desktop) */}
          <div className="hidden md:block absolute top-6 left-24 right-24 h-px bg-dark-900/10">
            <motion.div 
              className="absolute top-0 left-0 h-full bg-dark-900"
              initial={{ width: "0%" }}
              whileInView={{ width: "100%" }}
              viewport={{ once: true, margin: "-100px" }}
              transition={{ duration: 1.5, ease: "easeInOut", delay: 0.2 }}
            />
          </div>

          <StaggerContainer className="grid gap-12 md:gap-6 md:grid-cols-3 relative z-10" staggerDelay={0.2}>
            {steps.map((step, idx) => (
              <StaggerItem key={step.number} blur className="flex flex-col items-center text-center">
                <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-md bg-vanilla-100 border border-dark-900/10 shadow-sm relative">
                  {/* Glowing dot for active state */}
                  <motion.div
                    className="absolute inset-0 rounded-md bg-sky-500/20"
                    initial={{ scale: 0.8, opacity: 0 }}
                    whileInView={{ scale: 1.5, opacity: 0 }}
                    viewport={{ once: true }}
                    transition={{
                      duration: 1,
                      delay: 0.5 + idx * 0.2,
                      repeat: Infinity,
                      repeatType: "loop",
                      repeatDelay: 2
                    }}
                  />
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
              </StaggerItem>
            ))}
          </StaggerContainer>
        </div>
      </div>
    </SectionWrapper>
  );
}
