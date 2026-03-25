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
  title: "Bugster - Every replay watched. Every bug caught.",
  description:
    "Bugster automatically watches your PostHog session replays and finds the bugs your users hit — so you don't have to watch a single one.",
  openGraph: {
    title: "Bugster - Every replay watched. Every bug caught.",
    description:
      "AI-powered bug detection from PostHog session replays. Find rage clicks, broken flows, and UX issues automatically.",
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
    title: "Bugster - Every replay watched. Every bug caught.",
    description:
      "AI-powered bug detection from PostHog session replays. Find rage clicks, broken flows, and UX issues automatically.",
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
