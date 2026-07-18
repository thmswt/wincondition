/** @type {import('tailwindcss').Config} */
// Palette + fonts lifted from frontend_mockup/ArenaMind.dc.html so the port
// matches the design example. Values are CSS custom properties (RGB triplets,
// not hex) defined in src/index.css (:root = dark default, [data-theme="light"]
// override) so dark/light/system theming can swap them at runtime without
// touching any call site — keep the key list here and in index.css in sync.
// Mirrors client/tailwind.config.js exactly.
function withOpacity(cssVar) {
  return ({ opacityValue }) =>
    opacityValue === undefined
      ? `rgb(var(${cssVar}))`
      : `rgb(var(${cssVar}) / ${opacityValue})`;
}

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        arena: {
          bg: withOpacity("--arena-bg"),
          panel: withOpacity("--arena-panel"),
          panel2: withOpacity("--arena-panel2"),
          raised: withOpacity("--arena-raised"),
          black: withOpacity("--arena-black"),
          border: withOpacity("--arena-border"),
          border2: withOpacity("--arena-border2"),
          rowline: withOpacity("--arena-rowline"),
          gold: withOpacity("--arena-gold"),
          text: withOpacity("--arena-text"),
          dim: withOpacity("--arena-dim"),
          muted: withOpacity("--arena-muted"),
          faint: withOpacity("--arena-faint"),
          good: withOpacity("--arena-good"),
          bad: withOpacity("--arena-bad"),
          warn: withOpacity("--arena-warn"),
          // Dedicated B-tier badge color (Comps.tsx) — kept distinct from
          // `gold` (S-tier) and `warn` (unrelated "medium severity" usage
          // elsewhere, e.g. Mistakes.tsx/Dashboard.tsx), since `gold` and
          // `warn` are near-identical hex values and were rendering S/B
          // tier badges the same color.
          tierB: withOpacity("--arena-tier-b"),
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
