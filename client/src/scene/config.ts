// Boardroom scene configuration (docs/FRONTEND.md §4–§6, docs/AI_AGENTS.md §2).
// Units are metres at real scale (docs/FRONTEND.md §9). Tunable values live here, not in components.
import type { AgentId, Pose } from "@/stores";
import type { Vec3 } from "./math";

export type { Vec3 } from "./math";

// ---------------------------------------------------------------- camera (FR-UI-1)
export const CAMERA_FOV = 60;
/** Candidate's seat at the near end of the table, seated eye height. */
export const CANDIDATE_EYE: Vec3 = [0, 1.2, 1.8];
/** Overview target: slightly below eye level, giving the downward tilt. */
export const OVERVIEW_TARGET: Vec3 = [0, 1.0, -1.5];

// ---------------------------------------------------------------- room geometry
export const TABLE_RADIUS = 1.4;
export const TABLE_HEIGHT = 0.75;
/** Seat cushion height; avatars sit on it so their eyes land near 1.2 m. */
export const SEAT_HEIGHT = 0.45;
/** Radius of the far arc on which the three seats sit. */
export const SEAT_RADIUS = 1.8;
/** Head pivot above an avatar's base (local to the avatar GLB). */
export const HEAD_PIVOT_Y = 0.72;
/** Name placards sit on the table edge in front of each seat. */
const PLACARD_RADIUS = 1.2;
export const PLACARD_Y = TABLE_HEIGHT + 0.03;

// ---------------------------------------------------------------- agents (FR-UI-1, FR-UI-5)
export type PersonaConfig = { name: string; role: string };

export const PERSONAS: Record<AgentId, PersonaConfig> = {
  technical: { name: "Arjun Rao", role: "Technical Lead" },
  hr: { name: "Nadia Brooks", role: "HR Manager" },
  stress: { name: "Viktor Hale", role: "Stress Tester" },
};

/** Seat angle in degrees from the table's far centre line (negative = left of centre). */
const SEAT_ANGLE_DEG: Record<AgentId, number> = { technical: 0, hr: -40, stress: 40 };

export type Seat = {
  agent: AgentId;
  /** Avatar root position (on the chair). */
  position: Vec3;
  /** Yaw (radians) that turns the avatar to face the candidate. */
  yaw: number;
  /** World position of the head pivot, used for look-at and name plates. */
  headPosition: Vec3;
  /** Where the name placard sits on the table in front of this seat. */
  placardPosition: Vec3;
};

const buildSeat = (agent: AgentId): Seat => {
  const angle = (SEAT_ANGLE_DEG[agent] * Math.PI) / 180;
  const x = SEAT_RADIUS * Math.sin(angle);
  const z = -SEAT_RADIUS * Math.cos(angle);
  const yaw = Math.atan2(CANDIDATE_EYE[0] - x, CANDIDATE_EYE[2] - z);
  const k = PLACARD_RADIUS / SEAT_RADIUS;
  return {
    agent,
    position: [x, SEAT_HEIGHT, z],
    yaw,
    headPosition: [x, SEAT_HEIGHT + HEAD_PIVOT_Y, z],
    placardPosition: [x * k, PLACARD_Y, z * k],
  };
};

/** Three seats on the far arc of the table (FR-UI-1). */
export const SEATS: Record<AgentId, Seat> = {
  technical: buildSeat("technical"),
  hr: buildSeat("hr"),
  stress: buildSeat("stress"),
};

// ---------------------------------------------------------------- lighting (FR-UI-2)
export const KEY_LIGHT_INTENSITY = 40;
/** Non-speaking seats are dimmed to this fraction of the key light. */
export const INACTIVE_LIGHT_LEVEL = 0.6;

// ---------------------------------------------------------------- timing
export const TIMING = {
  /** Camera eases to frame the active speaker (FR-UI-2). */
  cameraSeconds: 0.3,
  /** Pose crossfade (FR-UI-3). */
  crossfadeSeconds: 0.2,
  /** Face preset blend (FRONTEND §5). */
  faceBlendSeconds: 0.2,
  blinkMinSeconds: 2,
  blinkMaxSeconds: 6,
  blinkDurationSeconds: 0.16,
} as const;

// ---------------------------------------------------------------- animation clips (FRONTEND §5)
export const CLIP_NAMES = ["idle", "thinking", "skeptical", "impressed", "aggressive"] as const;
export type ClipName = (typeof CLIP_NAMES)[number];

/** Pose → base animation clip. engaged/concerned reuse base clips with their own face presets. */
export const POSE_CLIP: Record<Pose, ClipName> = {
  idle: "idle",
  thinking: "thinking",
  skeptical: "skeptical",
  impressed: "impressed",
  aggressive: "aggressive",
  engaged: "idle",
  concerned: "thinking",
};

// ---------------------------------------------------------------- morphs
/**
 * Logical morph key → morph target name on the avatar's meshes. Placeholders use ARKit names
 * (identity mapping); swap these values if a real Avaturn export uses other names
 * (docs/FRONTEND.md §5, public/avatars/README.md).
 */
export const MORPH_MAP = {
  jawOpen: "jawOpen",
  browInnerUp: "browInnerUp",
  browDownLeft: "browDownLeft",
  browDownRight: "browDownRight",
  eyeSquintLeft: "eyeSquintLeft",
  eyeSquintRight: "eyeSquintRight",
  mouthSmileLeft: "mouthSmileLeft",
  mouthSmileRight: "mouthSmileRight",
  eyeBlinkLeft: "eyeBlinkLeft",
  eyeBlinkRight: "eyeBlinkRight",
} as const;

export type MorphKey = keyof typeof MORPH_MAP;

/** Morphs driven by face presets (blended over FACE_BLEND_SECONDS). */
export type FaceKey = Exclude<MorphKey, "jawOpen" | "eyeBlinkLeft" | "eyeBlinkRight">;

/** Face presets per pose (FRONTEND §5 table). Unlisted keys are neutral (0). */
export const FACE_PRESETS: Record<Pose, Partial<Record<FaceKey, number>>> = {
  idle: {},
  // Eye and jaw movement from the §5 table has no morph in MORPH_MAP; only the brow is applied.
  thinking: { browInnerUp: 0.3 },
  skeptical: { browDownLeft: 0.5, browDownRight: 0.5, eyeSquintLeft: 0.2, eyeSquintRight: 0.2 },
  impressed: { browInnerUp: 0.6, mouthSmileLeft: 0.3, mouthSmileRight: 0.3 },
  aggressive: { browDownLeft: 0.9, browDownRight: 0.9, eyeSquintLeft: 0.6, eyeSquintRight: 0.6 },
  engaged: { browInnerUp: 0.2, mouthSmileLeft: 0.3, mouthSmileRight: 0.3 },
  concerned: { browInnerUp: 0.5 },
};

/** Lip-sync amplitude scale per pose (FRONTEND §6). */
export const MOUTH_SCALE: Record<Pose, number> = {
  idle: 1.0,
  engaged: 1.0,
  concerned: 0.8,
  thinking: 0.6,
  skeptical: 0.4,
  impressed: 0.7,
  aggressive: 0.3,
};

// ---------------------------------------------------------------- assets
export const AVATAR_URLS = {
  technical: "/avatars/technical.glb",
  hr: "/avatars/hr.glb",
  stress: "/avatars/stress.glb",
  animations: "/avatars/animations.glb",
} as const;

/** Node that carries the head mesh and receives the look-at pivot. */
export const HEAD_NODE_NAME = "Head";

/** Head look-at limits (radians): keeps the gaze subtle. */
export const HEAD_LOOK_LIMITS = { yaw: 0.5, pitch: 0.3 } as const;

/** Device-pixel-ratio range, dropped under load via PerformanceMonitor (FRONTEND §4). */
export const DPR_RANGE: { full: [number, number]; reduced: [number, number] } = {
  full: [1, 2],
  reduced: [0.75, 1],
};
