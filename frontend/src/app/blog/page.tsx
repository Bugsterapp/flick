import type { Metadata } from "next";
import fs from "fs";
import path from "path";
import { Header } from "@/components/landing/header";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";
import BlogList from "@/components/blog/BlogList";
import { articles } from "@/data/articles";

const siteUrl = "https://bugster.dev";

export const metadata: Metadata = {
  title: "Blog | Bugster — AI Bug Detection from Session Replays",
  description:
    "Insights on AI-powered bug detection, session replay analysis, and automated QA. Learn how teams catch silent bugs without watching a single replay.",
  alternates: { canonical: `${siteUrl}/blog` },
  robots: { index: true, follow: true },
  openGraph: {
    title: "Blog | Bugster",
    description:
      "Insights on AI-powered bug detection, session replay analysis, and automated QA.",
    type: "website",
    url: `${siteUrl}/blog`,
    siteName: "Bugster",
    images: [
      {
        url: `${siteUrl}/meta-description.png`,
        width: 1200,
        height: 630,
        alt: "Bugster Blog",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "Blog | Bugster",
    description:
      "Insights on AI-powered bug detection, session replay analysis, and automated QA.",
    images: [`${siteUrl}/meta-description.png`],
  },
};

function getWordCount(html: string) {
  return html.replace(/<[^>]*>/g, " ").split(/\s+/).filter(Boolean).length;
}

export default function BlogPage() {
  const sorted = [...articles]
    .map((article) => {
      let wordCount = 0;
      try {
        const filePath = path.join(process.cwd(), "public", "content", article.contentFile);
        wordCount = getWordCount(fs.readFileSync(filePath, "utf-8"));
      } catch { /* fallback below */ }
      return {
        ...article,
        readingTime: Math.max(1, Math.ceil(wordCount / 200)),
      };
    })
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());

  return (
    <>
      <NoiseOverlay />
      <Header />
      <main className="pt-24 md:pt-32">
        <BlogList posts={sorted} />
      </main>
      <Footer />
    </>
  );
}
