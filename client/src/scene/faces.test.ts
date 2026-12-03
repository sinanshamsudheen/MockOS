import { describe, expect, it } from "vitest";
import { TIMING } from "./config";
import {
  createBlinkState,
  faceWeightsFor,
  headLookAngles,
  NEUTRAL_FACE,
  startFaceBlend,
  stepBlink,
  stepFaceBlend,
} from "./faces";

describe("face presets", () => {
  it("FR-UI-3: aggressive preset sets brow furrow 0.9 and squint 0.6", () => {
    const weights = faceWeightsFor("aggressive");
    expect(weights.browDownLeft).toBe(0.9);
    expect(weights.browDownRight).toBe(0.9);
    expect(weights.eyeSquintLeft).toBe(0.6);
  });

  it("FR-UI-3: face presets blend over 200 ms from the displayed weights", () => {
    let blend = startFaceBlend(NEUTRAL_FACE, "aggressive");
    expect(TIMING.faceBlendSeconds).toBe(0.2);
    let step = stepFaceBlend(blend, 0.1);
    expect(step.weights.browDownLeft).toBeGreaterThan(0);
    expect(step.weights.browDownLeft).toBeLessThan(0.9);
    blend = step.blend;
    step = stepFaceBlend(blend, 0.1);
    expect(step.weights.browDownLeft).toBeCloseTo(0.9);
    step = stepFaceBlend(step.blend, 0.5);
    expect(step.weights.browDownLeft).toBeCloseTo(0.9);

    // Interrupted mid-blend: the new blend starts from what was on screen.
    const mid = stepFaceBlend(startFaceBlend(NEUTRAL_FACE, "aggressive"), 0.1).weights;
    const interrupted = stepFaceBlend(startFaceBlend(mid, "idle"), 0.2).weights;
    expect(interrupted.browDownLeft).toBeCloseTo(0);
  });
});

describe("blinking", () => {
  it("FRONTEND §5: blinks fire every 2–6 s and close then reopen", () => {
    expect(createBlinkState(() => 0).countdown).toBeCloseTo(2);
    expect(createBlinkState(() => 1).countdown).toBeCloseTo(6);

    const rng = () => 0.5;
    let state = createBlinkState(() => 0); // first blink after 2 s
    let peak = 0;
    let blinked = false;
    for (let t = 0; t < 3; t += 1 / 60) {
      const step = stepBlink(state, 1 / 60, rng);
      state = step.state;
      peak = Math.max(peak, step.weight);
      if (state.closing !== null) blinked = true;
    }
    expect(blinked).toBe(true);
    expect(peak).toBeGreaterThan(0.9);
    expect(state.closing).toBeNull();
    expect(state.countdown).toBeGreaterThanOrEqual(2);
    expect(state.countdown).toBeLessThanOrEqual(6);
  });
});

describe("head look-at", () => {
  it("FRONTEND §5: looking straight at the target gives zero yaw and pitch", () => {
    const angles = headLookAngles([0, 1, 0], [0, 1, 2], 0);
    expect(angles.yaw).toBeCloseTo(0);
    expect(angles.pitch).toBeCloseTo(0);
  });

  it("FRONTEND §5: target above the head pitches up (negative in three.js) and limits clamp", () => {
    const up = headLookAngles([0, 1, 0], [0, 2, 0.5], 0);
    expect(up.pitch).toBeLessThan(0);
    const far = headLookAngles([0, 1, 0], [50, 1, 0.01], 0);
    expect(far.yaw).toBeCloseTo(0.5);
  });
});
