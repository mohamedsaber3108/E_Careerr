import type { Config } from "tailwindcss";
import plugin from "tailwindcss/plugin";

/**
 * USAM Tailwind preset (CAR-SHC-01, CAR-FE-04, kit motion tokens).
 * Used from tailwind.config.ts with `presets: [usamPreset]`.
 * Existing colour tokens stay in tailwind.config.ts; this adds the ones
 * that only existed as CSS variables.
 */
const stack = {
  latin: ['"Inter"', '"Cairo"', "ui-sans-serif", "system-ui", "sans-serif"],
  arabic: ['"Cairo"', '"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
};

export const usamPreset: Partial<Config> = {
  theme: {
    extend: {
      fontFamily: {
        // --usam-font flips to Cairo-first on Arabic pages (see plugin below).
        sans: ["var(--usam-font)"],
        display: ["var(--usam-font)"],
        poppins: ["var(--usam-font)"], // old class name kept, now Inter/Cairo
        serif: ["Georgia", "serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        // Existed as CSS variables in index.css but had no Tailwind name.
        "brand-green": {
          DEFAULT: "hsl(var(--brand-green))",
          hover: "hsl(var(--brand-green-hover))",
          soft: "hsl(var(--brand-green-soft))",
          foreground: "hsl(var(--brand-green-foreground))",
        },
      },
      // Kit motion tokens (src/styles/motion-tokens.css).
      transitionDuration: {
        hover: "var(--usam-motion-duration-hover)",
        dialog: "var(--usam-motion-duration-dialog)",
      },
      transitionTimingFunction: {
        drawer: "var(--usam-motion-easing-drawer)",
      },
    },
  },
  plugins: [
    plugin(({ addBase }) => {
      addBase({
        ":root": { "--usam-font": stack.latin.join(", ") },
        ':root[lang^="ar"], :root[dir="rtl"]': { "--usam-font": stack.arabic.join(", ") },
        body: { fontFamily: "var(--usam-font)" },
      });
    }),
  ],
};
