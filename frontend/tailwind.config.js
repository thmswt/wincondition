/** @type {import('tailwindcss').Config} */
// Palette + fonts lifted from frontend_mockup/ArenaMind.dc.html so the port
// matches the design example. Keep these the single source of theme truth.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        arena: {
          bg: "#110d0a",
          panel: "#1a1510",
          panel2: "#150f0b",
          raised: "#241c14",
          black: "#0b0907",
          border: "#3a2e1c",
          border2: "#5a4528",
          rowline: "#221a11",
          gold: "#d9b15a",
          text: "#ece2cf",
          dim: "#d8cbb0",
          muted: "#ad9670",
          faint: "#7a6647",
          good: "#6fae4f",
          bad: "#c0392b",
          warn: "#d8b24a",
          // Dedicated B-tier badge color (Comps.tsx) — kept distinct from
          // `gold` (S-tier) and `warn` (unrelated "medium severity" usage
          // elsewhere, e.g. Mistakes.tsx/Dashboard.tsx), since `gold` and
          // `warn` are near-identical hex values and were rendering S/B
          // tier badges the same color.
          tierB: "#5b9bd5",
        },
      },
      fontFamily: {
        sans: ["Spectral", "system-ui", "sans-serif"],
        display: ["Cinzel", "serif"],
      },
    },
  },
  plugins: [],
};
