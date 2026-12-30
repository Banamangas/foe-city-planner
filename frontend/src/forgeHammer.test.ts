import { expect, it } from "vitest";
import { hammerCategory, hammerColors } from "./forgeHammer";

it("uses the original catalogue type for moved buildings and honours road-free overrides", () => {
  const b = { townhall: false, needs_road: true };
  expect(hammerColors[hammerCategory(b, "residential")].fill).toBe("#7abaff");
  expect(hammerColors[hammerCategory(b, "greatbuilding")].stroke).toBe("#af3d2b");
  expect(hammerCategory(b, "unknown")).toBe("other");
  expect(hammerCategory({ ...b, needs_road: false }, "military")).toBe("plain");
  expect(hammerCategory({ townhall: true, needs_road: false })).toBe("townhall");
});
