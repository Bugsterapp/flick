"use client";

import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn, StaggerContainer, StaggerItem } from "./ui/fade-in";
import { Plus, X } from "lucide-react";

const faqs = [
  {
    question: "How does it work?",
    answer:
      "Connect your session replay tool. Flick watches your replays with AI, finds bugs and UX issues, and sends reports to Slack or Linear.",
  },
  {
    question: "What does it find?",
    answer:
      "Bugs and UX issues that are hard to catch manually. Silent errors, broken flows, rage clicks, unresponsive elements, and friction points across your product.",
  },
  {
    question: "Do I need to install anything?",
    answer:
      "No. Connect your session replay tool and you're done. No SDK, no code changes.",
  },
  {
    question: "Can I notify affected users?",
    answer:
      "Yes. When you confirm a bug, Flick can notify affected users that your team is working on it, and again when the fix is shipped.",
  },
  {
    question: "What does it cost?",
    answer:
      "First 500 sessions free to try. After that, $0.02 per session.",
  },
  {
    question: "How is this different from error tracking?",
    answer:
      "Error tracking catches thrown errors. Flick watches real user sessions and catches everything else: broken flows, UX friction, and issues that don't trigger an alert but still hurt the experience.",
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
        className="flex w-full items-center justify-between py-5 text-left transition-colors hover:text-sky-500 cursor-pointer group"
      >
        <span className="font-mono text-base font-semibold text-dark-900 group-hover:text-sky-500 pr-4 transition-colors">
          {question}
        </span>
        <span className="flex-shrink-0 text-dark-600 group-hover:text-sky-500 transition-colors">
          {isOpen ? <X className="h-5 w-5" /> : <Plus className="h-5 w-5" />}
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
            <p className="pb-6 text-base font-medium leading-relaxed text-dark-600">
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
          <FadeIn blur>
            <h2 className="font-mono text-2xl font-semibold tracking-tight text-dark-900">
              Questions & answers
            </h2>
            <p className="mt-4 text-sm font-medium text-dark-600">
              Everything you need to know about the product and billing.
            </p>
          </FadeIn>
        </div>

        <div className="md:w-2/3">
          <StaggerContainer staggerDelay={0.05}>
            {faqs.map((faq, index) => (
              <StaggerItem key={index} blur>
                <FaqItem
                  question={faq.question}
                  answer={faq.answer}
                  isOpen={openIndex === index}
                  onToggle={() =>
                    setOpenIndex(openIndex === index ? null : index)
                  }
                />
              </StaggerItem>
            ))}
          </StaggerContainer>
        </div>
      </div>
    </SectionWrapper>
  );
}
