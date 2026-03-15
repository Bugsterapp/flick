import type { Metadata } from "next";
import { Figtree } from "next/font/google";
import { GeistMono } from "geist/font/mono";
import "./globals.css";
import Providers from "./providers";

const figtree = Figtree({
  subsets: ["latin"],
  variable: "--font-figtree",
});

export const metadata: Metadata = {
  title: "flick — PostHog Session Replay Analysis",
  description: "AI-powered UX issue detection from PostHog session replays",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <head>
        <meta name="slack-app-id" content="A0AM14VV109" />
      </head>
      <body className={`${figtree.variable} ${GeistMono.variable} font-sans antialiased bg-bugster-bg text-gray-900`}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
