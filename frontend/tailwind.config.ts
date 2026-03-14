import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-figtree)"],
        mono: ["var(--font-geist-mono)"],
      },
      colors: {
        brand: {
          50: "#eff6ff",
          100: "#dbeafe",
          500: "#3b82f6",
          600: "#2563eb",
          700: "#1d4ed8",
        },
        bugster: {
          blue: "#186AFA", // approximate from guidelines
          bg: "#F5F3EF",   // warm beige background
          yellow: "#F6FFB0",
          purple: "#B28CFF",
          pink: "#FFB8D2",
          red: "#FF6666",
          dark: "#1A1A1A", // used for borders/text
        }
      },
    },
  },
  plugins: [],
};
export default config;
