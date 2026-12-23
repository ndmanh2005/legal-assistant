import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { navy: "#102b46", paper: "#f7f9fb", accent: "#167c80" },
    },
  },
  plugins: [],
} satisfies Config;
