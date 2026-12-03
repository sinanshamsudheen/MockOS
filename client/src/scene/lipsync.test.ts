import { describe, expect, it } from "vitest";
import { amplitudeDriver, MOUTH_RELEASE_LAMBDA } from "./lipsync";

const base = {
  speaking: true,
  isActive: true,
  pose: "idle" as const,
  amplitude: 0.5,
  current: 0,
  dt: 1 / 60,
};

describe("amplitude lip-sync driver", () => {
  it("FR-UI-4: mouth opens only for the active speaking agent, scaled by pose", () => {
    expect(
      amplitudeDriver.update({ ...base, pose: "skeptical", amplitude: 1 }).jawOpen,
    ).toBeCloseTo(0.4);
    expect(
      amplitudeDriver.update({ ...base, pose: "aggressive", amplitude: 0.5 }).jawOpen,
    ).toBeCloseTo(0.15);
    expect(
      amplitudeDriver.update({ ...base, pose: "concerned", amplitude: 0.5 }).jawOpen,
    ).toBeCloseTo(0.4);
  });

  it("FR-UI-4: jaw value is clamped to 0–1", () => {
    expect(amplitudeDriver.update({ ...base, pose: "idle", amplitude: 2 }).jawOpen).toBe(1);
    expect(amplitudeDriver.update({ ...base, pose: "idle", amplitude: -1 }).jawOpen).toBe(0);
  });

  it("FR-UI-4: non-active or silent agents damp their mouth toward 0", () => {
    const notActive = amplitudeDriver.update({
      ...base,
      isActive: false,
      current: 0.8,
      dt: 0.1,
    }).jawOpen;
    expect(notActive).toBeGreaterThan(0);
    expect(notActive).toBeLessThan(0.8);
    const silent = amplitudeDriver.update({
      ...base,
      speaking: false,
      current: 0.8,
      dt: 0.1,
    }).jawOpen;
    expect(silent).toBeGreaterThan(0);
    expect(silent).toBeLessThan(0.8);
    const longRelease = amplitudeDriver.update({
      ...base,
      isActive: false,
      current: 0.8,
      dt: 10,
    }).jawOpen;
    expect(longRelease).toBeCloseTo(0, 5);
    expect(MOUTH_RELEASE_LAMBDA).toBeGreaterThan(0);
  });
});
