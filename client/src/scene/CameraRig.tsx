import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import { usePrefersReducedMotion } from "@/lib/motion";
import type { AgentId } from "@/stores";
import { useRoomStore } from "@/stores";
import { advanceRig, cameraPoseFor, createRig, poseAt, type RigState, retargetRig } from "./camera";

/**
 * Frames the active speaker (FR-UI-2). The only camera controller in the scene: XR replaces this
 * component and the headset owns the camera (docs/FRONTEND.md §9).
 */
export function CameraRig() {
  const rig = useRef<RigState>(createRig(cameraPoseFor(null)));
  const lastActive = useRef<AgentId | null>(null);
  const reduced = usePrefersReducedMotion();

  useFrame((state, dt) => {
    const active = useRoomStore.getState().activeAgent;
    if (active !== lastActive.current) {
      lastActive.current = active;
      rig.current = retargetRig(rig.current, cameraPoseFor(active), reduced);
    }
    rig.current = advanceRig(rig.current, dt);
    const pose = poseAt(rig.current);
    state.camera.position.set(...pose.position);
    state.camera.lookAt(...pose.lookAt);
  });

  return null;
}
