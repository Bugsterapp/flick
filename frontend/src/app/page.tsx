import { Header } from "@/components/landing/header";
import { Hero } from "@/components/landing/hero";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Features } from "@/components/landing/features";
import { Integrations } from "@/components/landing/integrations";
import { Pricing } from "@/components/landing/pricing";
import { FAQ } from "@/components/landing/faq";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";

export default function Home() {
  return (
    <>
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
