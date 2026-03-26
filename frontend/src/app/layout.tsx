import type { Metadata } from "next";
import { Figtree } from "next/font/google";
import { GeistMono } from "geist/font/mono";
import "./globals.css";
import Providers from "./providers";

const figtree = Figtree({
  subsets: ["latin"],
  variable: "--font-figtree",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL("https://heyflick.dev"),
  title: "Session Replay Bug Detection | Bugster - AI-Powered Bug Finder",
  description:
    "Find session replay bugs automatically with Bugster. AI watches 100% of your PostHog replays to detect rage clicks, broken flows, and UX issues — so you don't have to watch a single one.",
  robots: { index: true, follow: true },
  alternates: { canonical: "https://heyflick.dev" },
  openGraph: {
    title: "Session Replay Bug Detection | Bugster - AI-Powered Bug Finder",
    description:
      "Find session replay bugs automatically with Bugster. AI watches 100% of your PostHog replays to detect rage clicks, broken flows, and UX issues.",
    images: [
      {
        url: "/meta-description.png",
        width: 1200,
        height: 630,
        alt: "Bugster - Every replay watched. Every bug caught.",
      },
    ],
    siteName: "Bugster",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "Session Replay Bug Detection | Bugster",
    description:
      "Find session replay bugs automatically with Bugster. AI watches 100% of your PostHog replays to detect rage clicks, broken flows, and UX issues.",
    images: [
      {
        url: "/meta-description.png",
        alt: "Bugster AI-powered bug detection from PostHog session replays",
      },
    ],
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className={`${figtree.variable} ${GeistMono.variable} font-sans antialiased bg-vanilla-200 text-dark-900`}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
