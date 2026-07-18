/** @type {import('tailwindcss').Config} */
// Mirrors frontend/tailwind.config.js exactly — the client is a companion app
// to the WinCondition web app and shares its visual identity, not the
// design_desktop_app/ mockup's colors (see docs/history/remote_client_architecture.md
// Phase C — same brand, different surface). Values are CSS custom properties
// (RGB triplets, not hex) defined in src/renderer/src/index.css (:root = dark
// default, [data-theme="light"] override) so dark/light/system theming can
// swap them at runtime without touching any call site — keep the key list
// here and in that index.css in sync.
function withOpacity(cssVar) {
  return ({ opacityValue }) =>
    opacityValue === undefined
      ? `rgb(var(${cssVar}))`
      : `rgb(var(${cssVar}) / ${opacityValue})`;
}

export default {
  content: ["./src/renderer/index.html", "./src/renderer/src/**/*.{ts,tsx}"],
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
