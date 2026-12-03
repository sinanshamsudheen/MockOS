import { describe, expect, it } from "vitest";
import { amplitudeFromSamples, smoothAmplitude } from "./amplitude";

describe("smoothAmplitude", () => {
  it("FR-UI-4: attack of 30 ms reaches about 63% of a rising step", () => {
    expect(smoothAmplitude(0, 1, 30)).toBeCloseTo(1 - Math.exp(-1), 6);
  });

  it("FR-UI-4: release of 80 ms leaves about 37% of a falling step", () => {
    expect(smoothAmplitude(1, 0, 80)).toBeCloseTo(Math.exp(-1), 6);
  });

  it("FR-UI-4: rises faster than it falls", () => {
    const up = smoothAmplitude(0, 1, 16) - 0;
    const down = 1 - smoothAmplitude(1, 0, 16);
    expect(up).toBeGreaterThan(down);
  });

  it("holds steady when already at the target and never overshoots", () => {
    expect(smoothAmplitude(0.5, 0.5, 100)).toBeCloseTo(0.5, 9);
    expect(smoothAmplitude(0, 0.2, 1_000)).toBeLessThanOrEqual(0.2);
  });
});

describe("amplitudeFromSamples", () => {
  it("returns 0 for silence and clamps loud input to 1", () => {
    expect(amplitudeFromSamples(new Float32Array(64))).toBe(0);
    expect(amplitudeFromSamples(new Float32Array(64).fill(1))).toBe(1);
  });

  it("maps RMS onto the 0–1 range", () => {
    expect(amplitudeFromSamples(new Float32Array(64).fill(0.1))).toBeCloseTo(0.4, 6);
  });
});
