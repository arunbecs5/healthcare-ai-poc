/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#111827",
        tide: "#039855",
        tideDark: "#027A48",
        mist: "#ECFDF3",
        paper: "#F8F9FC",
        line: "#E5E7EB",
        clay: "#D92D20",
        amberink: "#B54708",
      },
      fontFamily: {
        sans: ["Manrope", "Inter", "Segoe UI", "sans-serif"],
        display: ["Manrope", "Inter", "Segoe UI", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(16, 24, 40, 0.06), 0 1px 3px rgba(16, 24, 40, 0.10)",
      },
    },
  },
  plugins: [],
};
