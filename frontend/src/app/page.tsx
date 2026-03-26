import { Header } from "@/components/landing/header";
import { Hero } from "@/components/landing/hero";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Features } from "@/components/landing/features";
import { Integrations } from "@/components/landing/integrations";
import { Pricing } from "@/components/landing/pricing";
import { FAQ } from "@/components/landing/faq";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";

const organizationSchema = {
  "@context": "https://schema.org",
  "@type": "Organization",
  name: "Bugster",
  url: "https://heyflick.dev",
  logo: "https://heyflick.dev/Bugster-Logo.svg",
  description:
    "AI-powered bug detection from PostHog session replays. Automatically finds rage clicks, broken flows, and UX issues.",
  foundingDate: "2025",
  sameAs: [
    "https://x.com/bugsterdev",
    "https://www.linkedin.com/company/bugsterdev",
    "https://www.instagram.com/bugster.dev/",
  ],
};

const softwareAppSchema = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "Bugster",
  applicationCategory: "DeveloperApplication",
  operatingSystem: "Web-based",
  description:
    "Automatically watches PostHog session replays and finds bugs users hit — rage clicks, broken flows, silent errors, and UX friction.",
  offers: {
    "@type": "Offer",
    price: "0",
    priceCurrency: "USD",
    description: "First 500 sessions free. Plans start at $100/month.",
  },
  featureList: [
    "AI session replay analysis",
    "Automatic bug detection",
    "Slack and Linear integration",
    "PostHog native integration",
    "Silent error detection",
    "Rage click detection",
  ],
};

const faqSchema = {
  "@context": "https://schema.org",
  "@type": "FAQPage",
  mainEntity: [
    {
      "@type": "Question",
      name: "How does Bugster work?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "Connect your PostHog account. Bugster analyzes your session replays with AI, finds bugs and UX issues, and sends reports to Slack or Linear — without anyone watching a single replay.",
      },
    },
    {
      "@type": "Question",
      name: "What does Bugster find?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "Bugs and UX issues that are hard to catch manually. Silent errors, broken flows, rage clicks, unresponsive elements, and friction points across your product.",
      },
    },
    {
      "@type": "Question",
      name: "Do I need to install anything?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "No SDK, no code changes, no migration. Just connect your PostHog API key and Slack. Every pilot company in our beta connected during a single call.",
      },
    },
    {
      "@type": "Question",
      name: "Can I notify affected users?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "Yes. When you confirm a bug, Bugster can notify affected users that your team is working on it, and again when the fix is shipped.",
      },
    },
    {
      "@type": "Question",
      name: "What does Bugster cost?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "First 500 sessions free to try. After that, $0.02 per session.",
      },
    },
    {
      "@type": "Question",
      name: "How is Bugster different from error tracking?",
      acceptedAnswer: {
        "@type": "Answer",
        text: "Tools like Sentry catch thrown errors. Bugster watches actual user sessions and catches everything else: broken flows, UX friction, and silent bugs that don't trigger an error but still hurt the experience.",
      },
    },
  ],
};

export default function Home() {
  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(organizationSchema) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(softwareAppSchema) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(faqSchema) }}
      />
      <NoiseOverlay />
      <Header />
      <main className="flex flex-col min-h-screen">
        <div className="relative">
          <Hero />
        </div>
        <Features />
        <HowItWorks />
        <Integrations />
        <Pricing />
        <FAQ />
      </main>
      <Footer />
    </>
  );
}
