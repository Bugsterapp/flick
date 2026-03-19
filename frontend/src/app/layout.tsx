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
  title: "Bugster by Bugster — Every bug your users hit. Found automatically.",
  description: "AI-powered UX issue detection from PostHog session replays",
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
