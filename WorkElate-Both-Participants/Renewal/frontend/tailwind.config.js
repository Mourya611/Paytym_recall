/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F7F8FA",
        sidebar: "#111827",
        ink: "#111827",
        muted: "#6B7280",
        accent: "#2563EB",
        success: "#16A34A",
        warning: "#D97706",
        critical: "#DC2626",
        border: "#E5E7EB",
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
      },
    },
  },
  plugins: [],
};
