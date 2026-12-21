/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "#F8FAFC",
        card: "#FFFFFF",
        ink: "#0F172A",
        muted: "#64748B",
        border: "#E2E8F0",
        accent: "#6366F1",
        accentHover: "#4F46E5",
      },
      boxShadow: {
        soft: "0 1px 3px rgba(15,23,42,0.04), 0 1px 2px rgba(15,23,42,0.06)",
        card: "0 4px 12px rgba(15,23,42,0.06)",
      },
    },
  },
  plugins: [],
};
