import { describe, expect, it } from "vitest";
import { INACTIVE_LIGHT_LEVEL } from "./config";
import { keyLightLevel } from "./lightLevels";

describe("key light levels", () => {
  it("FR-UI-2: speaker's key light is full and the other seats are dimmed to 60 %", () => {
    expect(INACTIVE_LIGHT_LEVEL).toBe(0.6);
    expect(keyLightLevel("hr", "hr")).toBe(1);
    expect(keyLightLevel("technical", "hr")).toBeCloseTo(0.6);
    expect(keyLightLevel("stress", "hr")).toBeCloseTo(0.6);
  });

  it("FR-UI-2: with no active speaker every key light is at full level", () => {
    expect(keyLightLevel("technical", null)).toBe(1);
    expect(keyLightLevel("hr", null)).toBe(1);
    expect(keyLightLevel("stress", null)).toBe(1);
  });
});
