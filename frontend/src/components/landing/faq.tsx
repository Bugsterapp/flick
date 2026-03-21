"use client";

import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { SectionWrapper } from "./ui/section-wrapper";
import { Plus, X } from "lucide-react";

const faqs = [
  {
    question: "How does it work?",
    answer:
      "Connect your PostHog account. Bugster analyzes your session replays with AI, finds bugs and UX issues, and sends reports to Slack or Linear \u2014 without anyone watching a single replay.",
  },
  {
    question: "What does it find?",
    answer:
      "Bugs and UX issues that are hard to catch manually. Silent errors, broken flows, rage clicks, unresponsive elements, and friction points across your product.",
  },
  {
    question: "Do I need to install anything?",
    answer:
      "No SDK, no code changes, no migration. Just connect your PostHog API key (3 permissions) and Slack. Every pilot company in our beta connected in under 15 minutes.",
  },
  {
    question: "Can I notify affected users?",
    answer:
      "Yes. When you confirm a bug, Bugster can notify affected users that your team is working on it, and again when the fix is shipped.",
  },
  {
    question: "What does it cost?",
    answer:
      "First 500 sessions free to try. After that, $0.02 per session.",
  },
  {
    question: "How is this different from error tracking?",
    answer:
      "Tools like Sentry catch thrown errors. Bugster watches actual user sessions and catches everything else: broken flows, UX friction, and silent bugs that don\u2019t trigger an error but still hurt the experience.",
  },
];

function FaqItem({
  question,
  answer,
  isOpen,
  onToggle,
}: {
  question: string;
  answer: string;
  isOpen: boolean;
  onToggle: () => void;
}) {
  return (
    <div className="border-b border-dark-900/10 last:border-0">
      <button
        onClick={onToggle}
        className="flex w-full items-center justify-between py-4 md:py-5 text-left transition-colors hover:text-sky-500 cursor-pointer group"
      >
        <span className="font-mono text-sm md:text-base font-semibold text-dark-900 group-hover:text-sky-500 pr-4 transition-colors">
          {question}
        </span>
        <span className="flex-shrink-0 text-dark-600 group-hover:text-sky-500 transition-colors">
          {isOpen ? <X className="h-4 w-4 md:h-5 md:w-5" /> : <Plus className="h-4 w-4 md:h-5 md:w-5" />}
        </span>
      </button>

      <AnimatePresence initial={false}>
        {isOpen && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: [0.25, 0.1, 0.25, 1] }}
            className="overflow-hidden"
          >
            <p className="pb-4 md:pb-6 text-sm md:text-base font-medium leading-relaxed text-dark-600">
              {answer}
            </p>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function FAQ() {
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  return (
    <SectionWrapper id="faq" className="relative">
      <div className="mx-auto max-w-[800px] flex flex-col md:flex-row gap-12 md:gap-20">
        <div className="md:w-1/3">
          <h2 className="font-mono text-xl md:text-2xl font-semibold tracking-tight text-dark-900">
            Questions & answers
          </h2>
          <p className="mt-4 text-xs md:text-sm font-medium text-dark-600">
            Everything you need to know about the product and billing.
          </p>
        </div>

        <div className="md:w-2/3">
          {faqs.map((faq, index) => (
            <FaqItem
              key={index}
              question={faq.question}
              answer={faq.answer}
              isOpen={openIndex === index}
              onToggle={() =>
                setOpenIndex(openIndex === index ? null : index)
              }
            />
          ))}
        </div>
      </div>
    </SectionWrapper>
  );
}
