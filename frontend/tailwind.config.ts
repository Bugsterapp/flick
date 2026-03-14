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
          blue: "#186AFA",
          bg: "#F5F3EF",
          yellow: "#F6FFB0",
          purple: "#B28CFF",
          pink: "#FFB8D2",
          red: "#FF6666",
          dark: "#1A1A1A",
        },
        vanilla: {
          100: "#FAFAFA",
          200: "#F6F2EE",
          300: "#E5DED5",
          500: "#F0E5DA",
        },
        dark: {
          600: "#58534F",
          900: "#383838",
        },
        surface: {
          100: "#F3F3F3",
          300: "#DAD8D7",
          400: "#939291",
        },
        sky: {
          100: "#CEEBFF",
          300: "#97D4FF",
          500: "#058BFF",
        },
      },
      borderRadius: {
        "flick": "14px",
        "flick-lg": "20px",
      },
    },
  },
  plugins: [],
};
export default config;
