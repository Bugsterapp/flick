import { Header } from "@/components/landing/header";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";

export const metadata = {
  title: "Privacy Policy | Bugster",
  description: "Privacy Policy for Bugster (Bugster)",
  alternates: { canonical: "https://heyflick.dev/privacy-policy" },
};

export default function PrivacyPolicyPage() {
  return (
    <>
      <NoiseOverlay />
      <Header />
      <main className="flex flex-col min-h-screen pt-32 pb-24 px-6 md:px-10">
        <div className="mx-auto w-full max-w-3xl bg-white rounded-[24px] border border-dark-900/10 p-8 md:p-12 shadow-sm relative z-10 font-sans">
          <h1 className="font-mono text-3xl md:text-4xl font-bold tracking-tight text-dark-900 mb-2">
            Privacy Policy
          </h1>
          <p className="text-dark-600 mb-8 font-mono text-sm uppercase tracking-wider">
            Effective Date: 11.08.2025
          </p>

          <div className="space-y-6 text-dark-600 leading-relaxed">
            <p>
              Bugster ("we", "our", "us") provides automated software testing services. This Privacy Policy explains how we handle information when you sign in via Google OAuth.
            </p>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">1. Information We Collect</h2>
              <ul className="list-disc pl-5 space-y-2">
                <li>Google Account basic profile info (name, email, avatar) to identify you.</li>
                <li>We do not access your emails, files, or other private Google data.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">2. How We Use Your Information</h2>
              <ul className="list-disc pl-5 space-y-2">
                <li>To create and manage your Bugster account.</li>
                <li>To provide authentication and security for our services.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">3. Data Sharing & Disclosure</h2>
              <ul className="list-disc pl-5 space-y-2">
                <li>We do not sell or rent your information.</li>
                <li>We may share data with service providers strictly for app functionality.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">4. Data Retention & Deletion</h2>
              <ul className="list-disc pl-5 space-y-2">
                <li>We keep your account data while your account is active.</li>
                <li>You can request deletion by contacting: <a href="mailto:support@bugster.dev" className="text-sky-500 hover:text-sky-600 hover:underline">support@bugster.dev</a>.</li>
              </ul>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">5. Security</h2>
              <p>We use industry-standard encryption and access controls.</p>
            </section>

            <section>
              <h2 className="font-sans text-xl font-bold text-dark-900 mb-3 mt-8">6. Changes</h2>
              <p>Updates will be posted on this page.</p>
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
