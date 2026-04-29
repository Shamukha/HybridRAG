import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: [
    "./pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: "#6C63FF",
          50: "#F0EFFF",
          100: "#E0DFFE",
          200: "#C2BFFD",
          300: "#A39FFC",
          400: "#857FFA",
          500: "#6C63FF",
          600: "#5B5FEF",
          700: "#4A4ADE",
          800: "#3A3BC0",
          900: "#2B2C9E",
        },
        accent: {
          purple: "#7A7DFF",
          green: "#22C55E",
          red: "#EF4444",
          yellow: "#FACC15",
          teal: "#14B8A6",
        },
        surface: {
          DEFAULT: "#F5F6FA",
          card: "#FFFFFF",
          card2: "#F8F9FC",
        },
        text: {
          primary: "#1F2937",
          secondary: "#6B7280",
          muted: "#9CA3AF",
        },
      },
      backgroundImage: {
        "gradient-app": "linear-gradient(135deg, #5B5FEF 0%, #6C63FF 50%, #7A7DFF 100%)",
        "gradient-primary": "linear-gradient(135deg, #6C63FF, #7A7DFF)",
        "gradient-soft": "linear-gradient(135deg, #667eea 0%, #764ba2 100%)",
        "gradient-card": "linear-gradient(145deg, #ffffff, #f0f0f7)",
      },
      boxShadow: {
        soft: "0 8px 20px rgba(0,0,0,0.05)",
        card: "0 4px 24px rgba(108, 99, 255, 0.08)",
        "card-hover": "0 8px 40px rgba(108, 99, 255, 0.16)",
        neu: "6px 6px 16px #d1d1e0, -6px -6px 16px #ffffff",
        "neu-inset": "inset 4px 4px 10px #d1d1e0, inset -4px -4px 10px #ffffff",
        glow: "0 0 30px rgba(108, 99, 255, 0.3)",
      },
      borderRadius: {
        xl: "16px",
        "2xl": "20px",
        "3xl": "24px",
      },
      animation: {
        "fade-in": "fadeIn 0.3s ease-in-out",
        "slide-up": "slideUp 0.3s ease-out",
        "pulse-soft": "pulseSoft 2s ease-in-out infinite",
        typing: "typing 1.4s steps(3) infinite",
      },
      keyframes: {
        fadeIn: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        slideUp: {
          "0%": { opacity: "0", transform: "translateY(20px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        pulseSoft: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.6" },
        },
        typing: {
          "0%": { content: "''" },
          "33%": { content: "'.'" },
          "66%": { content: "'..'" },
          "100%": { content: "'...'" },
        },
      },
      backdropBlur: {
        xs: "2px",
      },
    },
  },
  plugins: [],
};

export default config;
