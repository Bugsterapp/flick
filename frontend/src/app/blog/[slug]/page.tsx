import { notFound } from "next/navigation";
import type { Metadata } from "next";
import fs from "fs";
import path from "path";
import { Header } from "@/components/landing/header";
import { Footer } from "@/components/landing/footer";
import { NoiseOverlay } from "@/components/landing/ui/noise-overlay";
import BlogPost from "@/components/blog/BlogPost";
import { articles, type Article } from "@/data/articles";

const siteUrl = "https://bugster.dev";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const post = articles.find((p) => p.slug === slug);

  if (!post) {
    return { title: "Post Not Found" };
  }

  const ogDesc =
    post.description.length > 200
      ? post.description.substring(0, 197) + "..."
      : post.description;

  const suffix = " | Bugster Blog";
  const pageTitle =
    post.title.length + suffix.length <= 65
      ? `${post.title}${suffix}`
      : post.title;

  return {
    title: pageTitle,
    description: post.description,
    alternates: { canonical: `${siteUrl}/blog/${slug}` },
    robots: { index: true, follow: true },
    openGraph: {
      title: post.title,
      description: ogDesc,
      type: "article",
      publishedTime: post.date,
      authors: post.authors,
      images: [
        {
          url: `${siteUrl}${post.image}`,
          width: 1200,
          height: 630,
          alt: post.title,
        },
      ],
      url: `${siteUrl}/blog/${slug}`,
      siteName: "Bugster",
    },
    twitter: {
      card: "summary_large_image",
      title: post.title,
      description: ogDesc,
      images: [`${siteUrl}${post.image}`],
    },
  };
}

export async function generateStaticParams() {
  return articles.map((post) => ({ slug: post.slug }));
}

export default async function BlogSlugPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const post = articles.find((p) => p.slug === slug);

  if (!post) {
    notFound();
  }

  let content = "";
  if (post.contentFile) {
    try {
      const filePath = path.join(
        process.cwd(),
        "public",
        "content",
        post.contentFile
      );
      content = fs.readFileSync(filePath, "utf-8");
    } catch {
      content = "<p>Content not available.</p>";
    }
  }

  const wordCount = content.replace(/<[^>]*>/g, " ").split(/\s+/).filter(Boolean).length;

  const postWithContent: Article & { content: string } = {
    ...post,
    content,
    readingTime: Math.max(1, Math.ceil(wordCount / 200)),
  };

  let relatedPosts: Article[];
  if (post.relatedSlugs?.length) {
    relatedPosts = post.relatedSlugs
      .map((s) => articles.find((a) => a.slug === s))
      .filter((a): a is Article => !!a)
      .slice(0, 3);
  } else {
    relatedPosts = articles
      .filter((a) => a.slug !== slug)
      .slice(0, 3);
  }

  return (
    <>
      <NoiseOverlay />
      <Header />
      <main className="pt-24 md:pt-32">
        <BlogPost post={postWithContent} relatedPosts={relatedPosts} />
      </main>
      <Footer />
    </>
  );
}
