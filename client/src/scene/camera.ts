// Camera framing for the active speaker (FR-UI-2, docs/FRONTEND.md §9). CameraRig is the only
// consumer; in XR the headset owns the camera and this module is bypassed.
import type { AgentId } from "@/stores";
import { CANDIDATE_EYE, OVERVIEW_TARGET, SEATS, TIMING } from "./config";
import { clamp, easeInOutCubic, lerpVec3, type Vec3 } from "./math";

export type CameraPose = { position: Vec3; lookAt: Vec3 };

/** Framing target for the given active speaker (null = overview of the whole table). */
export function cameraPoseFor(active: AgentId | null): CameraPose {
  if (active === null) {
    return { position: CANDIDATE_EYE, lookAt: OVERVIEW_TARGET };
  }
  const seat = SEATS[active];
  // Slide the eye a little toward the speaker's side so the frame favours them.
  const position: Vec3 = [seat.headPosition[0] * 0.3, CANDIDATE_EYE[1], CANDIDATE_EYE[2]];
  return { position, lookAt: seat.headPosition };
}

export type RigState = { from: CameraPose; to: CameraPose; elapsed: number };

export function createRig(pose: CameraPose): RigState {
  return { from: pose, to: pose, elapsed: TIMING.cameraSeconds };
}

/** Pose at the current point of the transition (eased). */
export function poseAt(state: RigState): CameraPose {
  const t = easeInOutCubic(clamp(state.elapsed / TIMING.cameraSeconds, 0, 1));
  return {
    position: lerpVec3(state.from.position, state.to.position, t),
    lookAt: lerpVec3(state.from.lookAt, state.to.lookAt, t),
  };
}

/** Starts a transition from wherever the camera is now. Reduced motion snaps straight to `to`. */
export function retargetRig(state: RigState, to: CameraPose, reducedMotion: boolean): RigState {
  if (reducedMotion) {
    return { from: to, to, elapsed: TIMING.cameraSeconds };
  }
  return { from: poseAt(state), to, elapsed: 0 };
}

export function advanceRig(state: RigState, dt: number): RigState {
  return { ...state, elapsed: Math.min(state.elapsed + dt, TIMING.cameraSeconds) };
}
