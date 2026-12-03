// Pure amplitude helpers for lip-sync (docs/FRONTEND.md §6). No React, no Web Audio.

export const ATTACK_MS = 30;
export const RELEASE_MS = 80;
/** Speech RMS is typically 0.05–0.3; this gain maps it onto the 0–1 mouth range. */
const RMS_GAIN = 4;

/** Exponential smoothing with separate attack (rising) and release (falling) time constants. */
export function smoothAmplitude(prev: number, target: number, dtMs: number): number {
  const tau = target > prev ? ATTACK_MS : RELEASE_MS;
  const alpha = 1 - Math.exp(-Math.max(0, dtMs) / tau);
  return prev + (target - prev) * alpha;
}

/** RMS of time-domain samples mapped to 0–1. */
export function amplitudeFromSamples(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const s of samples) sum += s * s;
  const rms = Math.sqrt(sum / samples.length);
  return Math.min(1, Math.max(0, rms * RMS_GAIN));
}
