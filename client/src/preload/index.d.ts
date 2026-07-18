import type { WinConditionBridge } from "@shared/types";

declare global {
  interface Window {
    wincondition: WinConditionBridge;
  }
}
