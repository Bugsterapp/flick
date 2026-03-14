"use client";

import { SectionWrapper } from "./ui/section-wrapper";
import { FadeIn } from "./ui/fade-in";

type FeatureSectionProps = {
  id?: string;
  eyebrow: string;
  title: string;
  description: string;
  align?: "left" | "center";
  accent?: boolean;
};

export function FeatureSection({
  id,
  eyebrow,
  title,
  description,
  align = "center",
  accent = false,
}: FeatureSectionProps) {
  return (
    <SectionWrapper
      id={id}
      className={accent ? "bg-vanilla-100" : ""}
    >
      <div
        className={`mx-auto ${
          align === "center" ? "max-w-2xl text-center" : "max-w-3xl"
        }`}
      >
        <FadeIn>
          <p className="text-xs font-medium uppercase tracking-[0.2em] text-gray-400">
            {eyebrow}
          </p>
        </FadeIn>

        <FadeIn delay={0.1}>
          <h2 className="mt-3 text-3xl font-bold leading-tight tracking-tight text-dark-900 md:text-4xl">
            {title}
          </h2>
        </FadeIn>

        <FadeIn delay={0.2}>
          <p className="mt-5 text-lg leading-relaxed text-dark-600">
            {description}
          </p>
        </FadeIn>
      </div>
    </SectionWrapper>
  );
}
