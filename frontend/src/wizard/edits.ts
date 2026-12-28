/** Pure helpers for step 2 (remove / add buildings). */
import type { Edits } from "../types";

export function changesSummary(edits: Edits): { removed: number; added: number } {
  return {
    removed: edits.remove.length,
    added: edits.add.reduce((n, a) => n + a.count, 0),
  };
}
