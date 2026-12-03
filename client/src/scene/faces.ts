// Face expression blending, procedural blinking and head look-at. Pure functions so the timing
// rules (FR-UI-3, FRONTEND §5) are unit-tested without WebGL.

import type { Pose } from "@/stores";
import { FACE_PRESETS, type FaceKey, HEAD_LOOK_LIMITS, TIMING } from "./config";
import { clamp, easeInOutCubic, lerp, wrapAngle } from "./math";

export type FaceWeights = Record<FaceKey, number>;

const FACE_KEYS: readonly FaceKey[] = [
  "browInnerUp",
  "browDownLeft",
  "browDownRight",
  "eyeSquintLeft",
  "eyeSquintRight",
  "mouthSmileLeft",
  "mouthSmileRight",
];

export const NEUTRAL_FACE: FaceWeights = Object.fromEntries(
  FACE_KEYS.map((key) => [key, 0]),
) as FaceWeights;

/** Target expression weights for a pose. */
export function faceWeightsFor(pose: Pose): FaceWeights {
  return { ...NEUTRAL_FACE, ...FACE_PRESETS[pose] };
}

export type FaceBlend = { from: FaceWeights; to: FaceWeights; elapsed: number };

/** Starts a blend from the currently displayed weights (so interrupted blends stay smooth). */
export function startFaceBlend(current: FaceWeights, pose: Pose): FaceBlend {
  return { from: current, to: faceWeightsFor(pose), elapsed: 0 };
}

/** Advances a blend; `weights` is the value to display this frame. */
export function stepFaceBlend(
  blend: FaceBlend,
  dt: number,
): { blend: FaceBlend; weights: FaceWeights } {
  const elapsed = blend.elapsed + dt;
  const t = easeInOutCubic(clamp(elapsed / TIMING.faceBlendSeconds, 0, 1));
  const weights = Object.fromEntries(
    FACE_KEYS.map((key) => [key, lerp(blend.from[key], blend.to[key], t)]),
  ) as FaceWeights;
  return { blend: { ...blend, elapsed }, weights };
}

/** Blink timing state: seconds until the next blink, and seconds into an active blink. */
export type BlinkState = { countdown: number; closing: number | null };

const nextBlinkDelay = (rng: () => number): number =>
  TIMING.blinkMinSeconds + rng() * (TIMING.blinkMaxSeconds - TIMING.blinkMinSeconds);

export function createBlinkState(rng: () => number = Math.random): BlinkState {
  return { countdown: nextBlinkDelay(rng), closing: null };
}

/** Advances blinking; `weight` (0–1) is the eyeBlink value for both eyes this frame. */
export function stepBlink(
  state: BlinkState,
  dt: number,
  rng: () => number = Math.random,
): { state: BlinkState; weight: number } {
  if (state.closing !== null) {
    const elapsed = state.closing + dt;
    if (elapsed >= TIMING.blinkDurationSeconds) {
      return { state: { countdown: nextBlinkDelay(rng), closing: null }, weight: 0 };
    }
    const weight = Math.sin((Math.PI * elapsed) / TIMING.blinkDurationSeconds);
    return { state: { countdown: state.countdown, closing: elapsed }, weight };
  }
  const countdown = state.countdown - dt;
  if (countdown <= 0) {
    return { state: { countdown: 0, closing: 0 }, weight: 0 };
  }
  return { state: { countdown, closing: null }, weight: 0 };
}

/**
 * Local yaw/pitch (radians) that turn a head toward a target. `seatYaw` is the avatar's group yaw.
 * Positive pitch looks down in three.js, so the result is negated.
 */
export function headLookAngles(
  head: readonly [number, number, number],
  target: readonly [number, number, number],
  seatYaw: number,
): { yaw: number; pitch: number } {
  const dx = target[0] - head[0];
  const dy = target[1] - head[1];
  const dz = target[2] - head[2];
  const yaw = clamp(
    wrapAngle(Math.atan2(dx, dz) - seatYaw),
    -HEAD_LOOK_LIMITS.yaw,
    HEAD_LOOK_LIMITS.yaw,
  );
  const pitch = clamp(
    -Math.atan2(dy, Math.hypot(dx, dz)),
    -HEAD_LOOK_LIMITS.pitch,
    HEAD_LOOK_LIMITS.pitch,
  );
  return { yaw, pitch };
}
