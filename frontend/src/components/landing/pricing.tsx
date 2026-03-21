"use client";

import { useState } from "react";
import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn } from "./ui/fade-in";
import { Button } from "./ui/button";
import { Check } from "lucide-react";

export function Pricing() {
  const [sessions, setSessions] = useState(50000);
  const costPerSession = 0.02;
  const MIN_SESSIONS = 5000;
  const MAX_SESSIONS = 100000;
  
  const calculateCost = (totalSessions: number) => {
    if (totalSessions <= 5000) return 100;
    return 100 + Math.round((totalSessions - 5000) * costPerSession);
  };

  const monthlyCost = calculateCost(sessions);

  // Helper to format numbers with commas
  const formatNumber = (num: number) => {
    return new Intl.NumberFormat('en-US').format(num);
  };

  return (
    <SectionWrapper id="pricing" className="bg-vanilla-200 border-y border-dark-900/10 relative">
      <FadeIn blur className="text-center mb-16">
        <h2 className="font-mono text-3xl font-semibold tracking-tight text-dark-900 md:text-4xl">
          Simple pricing
        </h2>
        <p className="mt-4 text-dark-600">
          One plan. All features included. No tiers, no seat licenses. Pick the session volume that fits your product.
        </p>
      </FadeIn>

      <FadeIn blur delay={0.15}>
        <div className="mx-auto max-w-2xl">
          <div className="mb-12">
            <div className="flex justify-center mb-8">
              <div className="inline-flex rounded-[14px] border-[1px] border-[#050505] p-[2px] bg-dark-900">
                <p className="text-sm font-bold font-mono tracking-tight text-vanilla-100 px-4 py-1 uppercase">
                  How many sessions do you need per month?
                </p>
              </div>
            </div>
            
            <div className="relative pt-6 pb-2">
              {/* Custom tooltip above slider */}
              <div 
                className="absolute top-0 -translate-x-1/2 -translate-y-[120%] flex flex-col items-center"
                style={{ left: `${Math.max(0, Math.min(100, (sessions / MAX_SESSIONS) * 100))}%` }}
              >
                <div className="bg-dark-900 text-vanilla-100 border-[1.5px] border-[#050505] font-mono font-bold text-[13px] px-3 py-1 rounded-[8px] whitespace-nowrap">
                  {formatNumber(sessions)}
                </div>
              </div>

              {/* Range Input */}
              <input
                type="range"
                min="0"
                max={MAX_SESSIONS}
                step="1000"
                value={sessions}
                onChange={(e) => setSessions(Math.max(MIN_SESSIONS, Number(e.target.value)))}
                className="w-full h-3 bg-dark-900/10 rounded-full appearance-none cursor-pointer focus:outline-none accent-sky-500"
                style={{
                  background: `linear-gradient(to right, #058BFF 0%, #058BFF ${(sessions / MAX_SESSIONS) * 100}%, rgba(56, 56, 56, 0.1) ${(sessions / MAX_SESSIONS) * 100}%, rgba(56, 56, 56, 0.1) 100%)`
                }}
              />
              <style jsx>{`
                input[type=range]::-webkit-slider-thumb {
                  appearance: none;
                  width: 24px;
                  height: 24px;
                  border-radius: 6px;
                  background: #050505;
                  border: 4px solid #FAFAFA;
                  cursor: pointer;
                  box-shadow: 0 0 0 1.5px #050505;
                }
                input[type=range]::-moz-range-thumb {
                  width: 24px;
                  height: 24px;
                  border-radius: 6px;
                  background: #050505;
                  border: 4px solid #FAFAFA;
                  cursor: pointer;
                  box-shadow: 0 0 0 1.5px #050505;
                }
              `}</style>

              <div className="flex justify-between mt-5 text-xs font-mono text-dark-600">
                <span>0</span>
                <span>100k</span>
              </div>
            </div>
          </div>

          <div className="rounded-[20px] border border-dark-900/10 bg-vanilla-100 p-8 sm:p-10 shadow-xl shadow-black/[0.05]">
            <div className="flex items-baseline gap-2 mb-2">
              <span className="font-mono text-6xl font-bold tracking-tighter text-dark-900">
                ${formatNumber(monthlyCost)}
              </span>
              <span className="text-lg font-medium text-dark-600">/mo</span>
            </div>
            
            <p className="text-sm font-medium text-dark-600 mb-8 pb-8 border-b border-dark-900/10">
              For {formatNumber(sessions)} sessions per month
              {sessions > 5000 ? " · $0.02 per extra session" : " · Base plan"}
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm font-medium text-dark-900 mb-8">
              <div className="flex items-center gap-3">
                <Check className="h-4 w-4 text-sky-500" strokeWidth={3} />
                <span>No tiers</span>
              </div>
              <div className="flex items-center gap-3">
                <Check className="h-4 w-4 text-sky-500" strokeWidth={3} />
                <span>No seat licenses</span>
              </div>
              <div className="flex items-center gap-3">
                <Check className="h-4 w-4 text-sky-500" strokeWidth={3} />
                <span>All features from day one</span>
              </div>
            </div>

            <Button href="/auth/signup" className="w-full" size="large" variant="accent">
              Start free trial
            </Button>
            
            <div className="mt-6 flex flex-col sm:flex-row items-center justify-center gap-6 text-sm font-medium text-dark-600">
              <div className="flex items-center gap-2">
                <svg className="h-4 w-4 text-sky-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
                </svg>
                First 500 sessions for free
              </div>
              <div className="flex items-center gap-2">
                <svg className="h-4 w-4 text-sky-500" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z" />
                </svg>
                No credit card required
              </div>
            </div>
          </div>

          <div className="mt-8 text-center text-sm font-medium text-dark-600">
            Need more than 100k sessions? <a href="mailto:facundo@bugster.dev" className="text-dark-900 underline underline-offset-4 hover:text-sky-500 transition-colors">Contact us</a>
          </div>
        </div>
      </FadeIn>
    </SectionWrapper>
  );
}
