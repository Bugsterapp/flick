"use client";

import { useState } from "react";
import Link from "next/link";
import Image from "next/image";
import type { Article } from "@/data/articles";

interface BlogListProps {
  posts: Article[];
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

const ALL_CATEGORIES = "All";

export default function BlogList({ posts }: BlogListProps) {
  const [activeFilter, setActiveFilter] = useState(ALL_CATEGORIES);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const perPage = 6;

  const categories = [
    ALL_CATEGORIES,
    ...Array.from(new Set(posts.map((p) => p.category))),
  ];

  const filtered = posts.filter((post) => {
    const matchCategory =
      activeFilter === ALL_CATEGORIES || post.category === activeFilter;
    const q = search.toLowerCase();
    const matchSearch =
      !q ||
      post.title.toLowerCase().includes(q) ||
      post.description.toLowerCase().includes(q) ||
      post.tags?.some((t) => t.toLowerCase().includes(q));
    return matchCategory && matchSearch;
  });

  const totalPages = Math.ceil(filtered.length / perPage);
  const paginated = filtered.slice((page - 1) * perPage, page * perPage);

  function setFilter(f: string) {
    setActiveFilter(f);
    setPage(1);
  }

  function setQuery(q: string) {
    setSearch(q);
    setPage(1);
  }

  return (
    <div className="min-h-screen">
      <div className="mx-auto max-w-[1200px] px-6 py-12">
        <h1 className="font-mono text-4xl font-bold tracking-tight text-dark-900 md:text-5xl mb-8">
          Blog
        </h1>

        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 mb-10">
          <div className="flex flex-wrap gap-2">
            {categories.map((cat) => (
              <button
                key={cat}
                onClick={() => setFilter(cat)}
                className={`px-4 py-1.5 rounded-full text-sm font-medium font-mono transition-colors border cursor-pointer ${
                  activeFilter === cat
                    ? "bg-sky-500 text-white border-sky-500"
                    : "bg-vanilla-100 text-dark-900 border-dark-900/10 hover:bg-sky-500/10 hover:border-sky-500/30"
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          <div className="relative">
            <input
              type="text"
              placeholder="Search articles..."
              value={search}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full lg:w-[320px] h-10 py-2 px-4 pr-10 border border-dark-900/10 rounded-flick bg-vanilla-100 text-sm font-medium text-dark-900 placeholder:text-dark-600/50 focus:outline-none focus:ring-2 focus:ring-sky-500/30 focus:border-sky-500/50"
            />
            <svg
              className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-dark-600/40"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
              />
            </svg>
          </div>
        </div>

        {paginated.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 mb-10">
            {paginated.map((post, idx) => (
              <Link
                key={post.slug}
                href={`/blog/${post.slug}`}
                className={
                  idx === 0 && page === 1 ? "md:col-span-2" : ""
                }
              >
                <article className="h-full border border-dark-900/10 bg-vanilla-100 rounded-flick-lg overflow-hidden hover:shadow-md transition-shadow duration-200 flex flex-col">
                  <div className="relative h-[180px] w-full overflow-hidden bg-vanilla-200">
                    <Image
                      src={post.image}
                      alt={post.title}
                      fill
                      className="object-cover"
                    />
                  </div>
                  <div className="flex-1 flex flex-col p-6 pt-5 border-t border-dark-900/10 relative">
                    <span className="absolute -top-3.5 left-6 px-3 py-1 rounded-full text-xs font-mono font-semibold bg-sky-500 text-white border border-sky-500">
                      {post.category}
                    </span>
                    <div className="flex items-center text-xs text-dark-600 mb-3 mt-2 gap-1 font-medium">
                      <span>{formatDate(post.date)}</span>
                      <span className="mx-1">&middot;</span>
                      <span>{post.authors[0]}</span>
                      <span className="mx-1">&middot;</span>
                      <span>
                        {getReadingTime(post.description)} min read
                      </span>
                    </div>
                    <h3 className="font-mono text-lg font-semibold text-dark-900 mb-2 line-clamp-2 tracking-tight">
                      {post.title}
                    </h3>
                    <p className="text-sm font-medium text-dark-600 line-clamp-2">
                      {post.description}
                    </p>
                  </div>
                </article>
              </Link>
            ))}
          </div>
        ) : (
          <div className="flex flex-col items-center justify-center py-20 text-center">
            <h3 className="font-mono text-2xl font-semibold text-dark-900 mb-2">
              No articles found
            </h3>
            <p className="text-dark-600 font-medium">
              Try a different search term or category.
            </p>
          </div>
        )}

        {totalPages > 1 && (
          <div className="flex justify-center items-center gap-2">
            <button
              onClick={() => setPage(Math.max(page - 1, 1))}
              disabled={page === 1}
              className="px-3 py-2 text-sm font-mono font-medium text-dark-900 disabled:opacity-30 cursor-pointer"
            >
              &larr; Previous
            </button>
            {Array.from({ length: totalPages }, (_, i) => i + 1).map(
              (p) => (
                <button
                  key={p}
                  onClick={() => setPage(p)}
                  className={`px-3 py-1.5 text-sm font-mono font-medium rounded-flick cursor-pointer ${
                    page === p
                      ? "bg-sky-500 text-white"
                      : "text-dark-900 hover:bg-sky-500/10"
                  }`}
                >
                  {p}
                </button>
              )
            )}
            <button
              onClick={() => setPage(Math.min(page + 1, totalPages))}
              disabled={page === totalPages}
              className="px-3 py-2 text-sm font-mono font-medium text-dark-900 disabled:opacity-30 cursor-pointer"
            >
              Next &rarr;
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
