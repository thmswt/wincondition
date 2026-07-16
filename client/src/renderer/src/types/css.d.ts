// Non-standard Electron/Chromium CSS property used by the custom draggable
// title strip (App.tsx) — @types/react's CSSProperties doesn't know it.
// The `import` below is what makes this a genuine module *augmentation*
// (merged onto react's real types) instead of a global re-declaration that
// silently replaces them and wipes out every other export react has.
import "react";

declare module "react" {
  interface CSSProperties {
    WebkitAppRegion?: "drag" | "no-drag";
  }
}
