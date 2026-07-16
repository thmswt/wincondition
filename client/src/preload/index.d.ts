import type { ArenaMindBridge } from "@shared/types";

declare global {
  interface Window {
    arenamind: ArenaMindBridge;
  }
}
