import { useState } from "react";

/** An on/off choice this browser remembers; `initial` until the player changes it. */
export function useSavedFlag(key: string, initial: boolean): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => {
    try {
      const saved = localStorage.getItem(key);
      return saved === null ? initial : saved === "1";
    } catch { return initial; }
  });
  const set = (next: boolean) => {
    setOn(next);
    try { localStorage.setItem(key, next ? "1" : "0"); } catch { /* This visit only. */ }
  };
  return [on, set];
}
