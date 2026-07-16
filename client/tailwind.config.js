/** @type {import('tailwindcss').Config} */
// Mirrors frontend/tailwind.config.js exactly — the client is a companion app
// to the ArenaMind web app and shares its visual identity, not the
// design_desktop_app/ mockup's colors (see docs/history/remote_client_architecture.md
// Phase C — same brand, different surface).
export default {
  content: ["./src/renderer/index.html", "./src/renderer/src/**/*.{ts,tsx}"],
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
