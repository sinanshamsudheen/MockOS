// Lip-sync drivers (FR-UI-4, docs/FRONTEND.md §6). Avatar only sees the LipSyncDriver interface,
// so a viseme driver can replace the amplitude driver later without touching Avatar.
import type { Pose } from "@/stores";
import { MOUTH_SCALE } from "./config";
import { clamp, damp } from "./math";

/** Release rate for a closed mouth (higher = closes faster). */
export const MOUTH_RELEASE_LAMBDA = 18;

export type LipSyncFrame = {
  speaking: boolean;
  /** True when this agent is the room's active speaker. */
  isActive: boolean;
  pose: Pose;
  /** Smoothed bot amplitude, 0–1 (audioStore.botAmplitude). */
  amplitude: number;
  /** Previous jaw value, used for the release damping. */
  current: number;
  dt: number;
};

/** Morph weights a driver produces. Viseme drivers will add more keys here. */
export type LipSyncWeights = { jawOpen: number };

export interface LipSyncDriver {
  readonly name: string;
  update(frame: LipSyncFrame): LipSyncWeights;
}

/** State-clamped amplitude driver (MVP). Only the active, speaking agent's mouth moves. */
export const amplitudeDriver: LipSyncDriver = {
  name: "amplitude",
  update({ speaking, isActive, pose, amplitude, current, dt }) {
    if (speaking && isActive) {
      return { jawOpen: clamp(amplitude * MOUTH_SCALE[pose], 0, 1) };
    }
    return { jawOpen: damp(current, 0, MOUTH_RELEASE_LAMBDA, dt) };
  },
};
