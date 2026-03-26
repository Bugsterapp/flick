import { Header } from "@/components/landing/header";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";

export const metadata = {
  title: "Terms of Service | Bugster",
  description: "Terms of Service for Bugster (Bugster)",
  alternates: { canonical: "https://heyflick.dev/terms-of-service" },
};

export default function TermsOfServicePage() {
  return (
    <>
      <NoiseOverlay />
      <Header />
      <main className="flex flex-col min-h-screen pt-32 pb-24 px-6 md:px-10">
        <div className="mx-auto w-full max-w-3xl bg-white rounded-[24px] border border-dark-900/10 p-8 md:p-12 shadow-sm relative z-10 font-sans">
          <h1 className="font-mono text-3xl md:text-4xl font-bold tracking-tight text-dark-900 mb-2">
            Terms of Service
          </h1>
          <p className="text-dark-600 mb-8 font-mono text-sm uppercase tracking-wider">
            Effective Date: January 5, 2025
          </p>

          <div className="space-y-6 text-dark-600 leading-relaxed">
            <p>
              By using Bugster, you agree to the following terms:
            </p>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">1. Service Description</h2>
              <p>Bugster provides AI-powered end-to-end testing tools for web applications.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">2. Eligibility</h2>
              <p>You must be 18+ and legally able to enter into this agreement.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">3. Account Responsibilities</h2>
              <ul className="list-disc pl-5 space-y-2">
                <li>Keep your login credentials secure.</li>
                <li>You are responsible for all activities under your account.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">4. Acceptable Use</h2>
              <p>Do not use Bugster for illegal activities or to harm others.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">5. Intellectual Property</h2>
              <p>All content, code, and features are owned by Bugster.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">6. Disclaimer</h2>
              <p>Bugster is provided "as is" without warranties.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">7. Limitation of Liability</h2>
              <p>We are not liable for damages resulting from your use of the service.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">8. Termination</h2>
              <p>We may suspend or terminate accounts for violations of these terms.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">9. Governing Law</h2>
              <p>These terms are governed by the laws of the State of Delaware.</p>
            </section>

            <section className="pt-8 border-t border-dark-900/10 mt-10">
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3">Contact</h2>
              <p>For questions, contact us at <a href="mailto:notifications@bugster.dev" className="text-sky-500 hover:text-sky-600 hover:underline">notifications@bugster.dev</a>.</p>
            </section>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
