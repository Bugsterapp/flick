"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { type Article, authorImages } from "@/data/articles";

interface BlogPostProps {
  post: Article & { content?: string };
  relatedPosts: Article[];
}

function getReadingTime(text: string) {
  return Math.max(1, Math.ceil(text.split(" ").length / 200));
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export default function BlogPost({ post, relatedPosts }: BlogPostProps) {
  const [htmlContent, setHtmlContent] = useState("");
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    async function load() {
      if (post.contentFile) {
        try {
          const res = await fetch(`/content/${post.contentFile}`);
          setHtmlContent(await res.text());
        } catch {
          setHtmlContent(post.content || "");
        }
      } else {
        setHtmlContent(post.content || "");
      }
      setLoading(false);
    }
    load();
  }, [post.contentFile, post.content]);

  function share(platform: string) {
    const url = encodeURIComponent(window.location.href);
    const title = encodeURIComponent(post.title);
    const summary = encodeURIComponent(post.description);
    let href = "";
    switch (platform) {
      case "twitter":
        href = `https://twitter.com/intent/tweet?url=${url}&text=${title}`;
        break;
      case "linkedin":
        href = `https://www.linkedin.com/shareArticle?mini=true&url=${url}&title=${title}&summary=${summary}`;
        break;
      case "copy":
        navigator.clipboard.writeText(window.location.href);
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
        return;
    }
    if (href) window.open(href, "_blank", "width=600,height=400");
  }

  return (
    <div className="min-h-screen">
      <div className="mx-auto max-w-[1200px] px-6 py-12">
        <div className="max-w-3xl mx-auto">
          <Link
            href="/blog"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-dark-600 hover:text-sky-500 transition-colors mb-8"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
            Back to Blog
          </Link>

          <div className="border-t border-dark-900/10 pt-8 mb-8">
            <span className="inline-block px-3 py-1 rounded-full text-xs font-mono font-semibold bg-sky-500 text-white mb-4">
              {post.category}
            </span>

            <h1 className="font-mono text-3xl md:text-4xl lg:text-[44px] font-bold tracking-tight text-dark-900 leading-[1.15] mb-5">
              {post.title}
            </h1>

            <p className="text-lg md:text-xl font-medium text-dark-600 leading-relaxed mb-8">
              {post.description}
            </p>

            <div className="border-t border-dark-900/10 pt-6 mb-6">
              <div className="flex items-center justify-between flex-wrap gap-4">
                <div className="flex items-center gap-3">
                  <div className="flex -space-x-2">
                    {post.authors.map((author) => {
                      const img = authorImages[author];
                      return img ? (
                        <Image
                          key={author}
                          src={img}
                          alt={author}
                          width={36}
                          height={36}
                          className="w-9 h-9 rounded-full object-cover border-2 border-vanilla-100"
                        />
                      ) : (
                        <div
                          key={author}
                          className="w-9 h-9 bg-sky-500/10 rounded-full flex items-center justify-center border-2 border-vanilla-100"
                        >
                          <span className="text-sm font-mono font-bold text-sky-500">
                            {author.charAt(0)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-dark-900">
                      {post.authors.join(", ")}
                    </div>
                    <div className="text-xs font-medium text-dark-600">
                      {formatDate(post.date)} &middot;{" "}
                      {getReadingTime(post.content || post.description)} min
                      read
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    onClick={() => share("copy")}
                    className={`p-2 rounded-full transition-colors cursor-pointer ${
                      copied
                        ? "text-green-600 bg-green-50"
                        : "text-dark-600 hover:text-sky-500 hover:bg-sky-500/5"
                    }`}
                    title={copied ? "Copied!" : "Copy link"}
                  >
                    {copied ? (
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                      </svg>
                    ) : (
                      <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.367 2.684 3 3 0 00-5.367-2.684z" />
                      </svg>
                    )}
                  </button>
                  <button
                    onClick={() => share("linkedin")}
                    className="p-2 text-dark-600 hover:text-sky-500 hover:bg-sky-500/5 rounded-full transition-colors cursor-pointer"
                    title="Share on LinkedIn"
                  >
                    <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                      <path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z" />
                    </svg>
                  </button>
                  <button
                    onClick={() => share("twitter")}
                    className="p-2 text-dark-600 hover:text-sky-500 hover:bg-sky-500/5 rounded-full transition-colors cursor-pointer"
                    title="Share on X"
                  >
                    <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
                      <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
                    </svg>
                  </button>
                </div>
              </div>
            </div>

            <div className="border-t border-dark-900/10" />
          </div>

          <div className="mt-10">
            {loading ? (
              <div className="space-y-6 animate-pulse">
                <div className="space-y-4">
                  <div className="h-4 bg-dark-900/10 rounded w-full" />
                  <div className="h-4 bg-dark-900/10 rounded w-5/6" />
                  <div className="h-4 bg-dark-900/10 rounded w-4/6" />
                </div>
                <div className="h-8 bg-dark-900/10 rounded w-3/4 my-8" />
                <div className="space-y-4">
                  <div className="h-4 bg-dark-900/10 rounded w-full" />
                  <div className="h-4 bg-dark-900/10 rounded w-5/6" />
                  <div className="h-4 bg-dark-900/10 rounded w-4/6" />
                </div>
              </div>
            ) : (
              <div
                className="prose prose-lg max-w-none
                  prose-headings:font-mono prose-headings:tracking-tight prose-headings:text-dark-900
                  prose-p:text-dark-600 prose-p:font-medium prose-p:leading-relaxed
                  prose-a:text-sky-500 prose-a:no-underline hover:prose-a:underline
                  prose-strong:text-dark-900
                  prose-code:text-sky-500 prose-code:bg-sky-500/5 prose-code:px-1.5 prose-code:py-0.5 prose-code:rounded prose-code:text-sm
                  prose-pre:bg-dark-900 prose-pre:text-vanilla-100 prose-pre:rounded-flick
                  prose-table:border-collapse
                  prose-th:bg-vanilla-200 prose-th:text-dark-900 prose-th:font-mono prose-th:text-sm
                  prose-td:border-dark-900/10
                  prose-hr:border-dark-900/10
                  prose-li:text-dark-600 prose-li:font-medium
                  prose-blockquote:border-sky-500 prose-blockquote:text-dark-600"
                dangerouslySetInnerHTML={{ __html: htmlContent }}
              />
            )}
          </div>
        </div>

        {relatedPosts.length > 0 && (
          <div className="mt-20 border-t border-dark-900/10 pt-12">
            <h3 className="font-mono text-2xl font-bold text-dark-900 mb-8 tracking-tight">
              Related articles
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
              {relatedPosts.map((rp) => (
                <Link key={rp.slug} href={`/blog/${rp.slug}`}>
                  <article className="h-full border border-dark-900/10 bg-vanilla-100 rounded-flick-lg overflow-hidden hover:shadow-md transition-shadow duration-200 flex flex-col">
                    <div className="relative h-[160px] w-full overflow-hidden bg-vanilla-200">
                      <Image
                        src={rp.image}
                        alt={rp.title}
                        fill
                        className="object-cover"
                      />
                    </div>
                    <div className="flex-1 flex flex-col p-5 border-t border-dark-900/10 relative">
                      <span className="absolute -top-3 left-5 px-3 py-0.5 rounded-full text-xs font-mono font-semibold bg-sky-500 text-white">
                        {rp.category}
                      </span>
                      <div className="flex items-center text-xs text-dark-600 mb-2 mt-2 gap-2 font-medium">
                        {authorImages[rp.authors[0]] ? (
                          <Image
                            src={authorImages[rp.authors[0]]}
                            alt={rp.authors[0]}
                            width={18}
                            height={18}
                            className="w-[18px] h-[18px] rounded-full object-cover"
                          />
                        ) : (
                          <div className="w-[18px] h-[18px] bg-sky-500/10 rounded-full flex items-center justify-center">
                            <span className="text-[8px] font-mono font-bold text-sky-500">
                              {rp.authors[0].charAt(0)}
                            </span>
                          </div>
                        )}
                        <span>{rp.authors[0]}</span>
                        <span>&middot;</span>
                        <span>{formatDate(rp.date)}</span>
                      </div>
                      <h4 className="font-mono text-base font-semibold text-dark-900 line-clamp-2 tracking-tight">
                        {rp.title}
                      </h4>
                    </div>
                  </article>
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
