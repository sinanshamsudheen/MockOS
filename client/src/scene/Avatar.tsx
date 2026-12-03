import { useAnimations, useGLTF } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { type AnimationAction, Group, type Mesh, type Object3D } from "three";
import { usePrefersReducedMotion } from "@/lib/motion";
import { type AgentId, type Pose, useAudioStore, useRoomStore } from "@/stores";
import {
  AVATAR_URLS,
  CANDIDATE_EYE,
  HEAD_NODE_NAME,
  MORPH_MAP,
  type MorphKey,
  POSE_CLIP,
  SEATS,
  TIMING,
} from "./config";
import {
  type BlinkState,
  createBlinkState,
  type FaceBlend,
  type FaceWeights,
  headLookAngles,
  NEUTRAL_FACE,
  startFaceBlend,
  stepBlink,
  stepFaceBlend,
} from "./faces";
import { amplitudeDriver } from "./lipsync";

/** Name of the pivot that carries head look-at; clips never animate it (see attachLookPivot). */
const LOOK_PIVOT_NAME = "HeadLookPivot";

function isMorphMesh(object: Object3D): object is Mesh {
  const mesh = object as Mesh;
  return mesh.isMesh === true && mesh.morphTargetDictionary !== undefined;
}

function setMorph(meshes: readonly Mesh[], name: string, value: number): void {
  for (const mesh of meshes) {
    const index = mesh.morphTargetDictionary?.[name];
    if (index !== undefined && mesh.morphTargetInfluences) {
      mesh.morphTargetInfluences[index] = value;
    }
  }
}

/**
 * Puts the head under a pivot that sits at the neck. The clips keep animating the Head node,
 * while look-at rotates only the pivot, so the mixer never overwrites the gaze.
 */
function attachLookPivot(root: Object3D): Object3D | null {
  const head = root.getObjectByName(HEAD_NODE_NAME);
  if (!head?.parent) return null;
  if (head.parent.name === LOOK_PIVOT_NAME) return head.parent;
  const pivot = new Group();
  pivot.name = LOOK_PIVOT_NAME;
  pivot.position.copy(head.position);
  head.parent.add(pivot);
  pivot.add(head);
  head.position.set(0, 0, 0);
  return pivot;
}

export type AvatarProps = {
  agentId: AgentId;
  /** Called once after this avatar's GLB has loaded and mounted. */
  onLoaded?: (agentId: AgentId) => void;
};

/**
 * One panellist: GLB model, pose clips (crossfaded on store change), face presets, blinking,
 * amplitude lip-sync for the active speaker, and a subtle look toward the candidate.
 * Per-frame values are read with getState() inside useFrame (docs/CODING_STANDARDS.md §3).
 */
export function Avatar({ agentId, onLoaded }: AvatarProps) {
  useEffect(() => {
    onLoaded?.(agentId);
  }, [agentId, onLoaded]);
  const seat = SEATS[agentId];
  const model = useGLTF(AVATAR_URLS[agentId]);
  const animations = useGLTF(AVATAR_URLS.animations).animations;
  const reduced = usePrefersReducedMotion();
  const { actions } = useAnimations(animations, model.scene);

  const group = useRef<Group>(null);
  const lookPivot = useRef<Object3D | null>(null);
  const meshes = useRef<Mesh[]>([]);
  const clip = useRef<AnimationAction | null>(null);
  const jaw = useRef(0);
  const face = useRef<{ blend: FaceBlend; shown: FaceWeights }>({
    blend: startFaceBlend(NEUTRAL_FACE, useRoomStore.getState().agents[agentId].pose),
    shown: NEUTRAL_FACE,
  });
  const blink = useRef<BlinkState>(createBlinkState());

  useEffect(() => {
    lookPivot.current = attachLookPivot(model.scene);
    const found: Mesh[] = [];
    model.scene.traverse((object) => {
      if (isMorphMesh(object)) found.push(object);
    });
    meshes.current = found;
  }, [model]);

  useEffect(() => {
    const playPose = (pose: Pose) => {
      const next = actions[POSE_CLIP[pose]] ?? actions.idle;
      if (!next || next === clip.current) return;
      next.reset().setEffectiveWeight(1).play();
      clip.current?.crossFadeTo(next, TIMING.crossfadeSeconds, false);
      clip.current = next;
    };

    playPose(useRoomStore.getState().agents[agentId].pose);
    // Subscribe rather than wait for a React render: the crossfade and face blend start in the
    // same tick the store changes (FR-UI-3).
    return useRoomStore.subscribe((state, prev) => {
      const pose = state.agents[agentId].pose;
      if (pose === prev.agents[agentId].pose) return;
      face.current = {
        blend: startFaceBlend(face.current.shown, pose),
        shown: face.current.shown,
      };
      playPose(pose);
    });
  }, [agentId, actions]);

  useFrame((state, dt) => {
    const room = useRoomStore.getState();
    const presence = room.agents[agentId];

    const lip = amplitudeDriver.update({
      speaking: presence.speaking,
      isActive: room.activeAgent === agentId,
      pose: presence.pose,
      amplitude: useAudioStore.getState().botAmplitude,
      current: jaw.current,
      dt,
    });
    jaw.current = lip.jawOpen;

    const stepped = stepFaceBlend(face.current.blend, dt);
    face.current = { blend: stepped.blend, shown: stepped.weights };

    const eye = stepBlink(blink.current, dt);
    blink.current = eye.state;

    const morphs: Partial<Record<MorphKey, number>> = {
      ...stepped.weights,
      jawOpen: lip.jawOpen,
      eyeBlinkLeft: eye.weight,
      eyeBlinkRight: eye.weight,
    };
    for (const key of Object.keys(morphs) as MorphKey[]) {
      setMorph(meshes.current, MORPH_MAP[key], morphs[key] ?? 0);
    }

    const pivot = lookPivot.current;
    if (pivot) {
      const look = headLookAngles(seat.headPosition, CANDIDATE_EYE, seat.yaw);
      pivot.rotation.set(look.pitch, look.yaw, 0, "YXZ");
    }

    // Idle sway is disabled under reduced motion (docs/FRONTEND.md §10).
    if (group.current) {
      const sway = reduced ? 0 : Math.sin(state.clock.elapsedTime * 0.7) * 0.01;
      group.current.rotation.set(0, seat.yaw, sway);
    }
  });

  return (
    <group ref={group} position={seat.position} rotation={[0, seat.yaw, 0]}>
      <primitive object={model.scene} />
    </group>
  );
}
