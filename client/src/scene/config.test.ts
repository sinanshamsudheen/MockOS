import { describe, expect, it } from "vitest";
import { AGENT_IDS } from "@/stores";
import {
  CANDIDATE_EYE,
  CLIP_NAMES,
  MORPH_MAP,
  MOUTH_SCALE,
  PERSONAS,
  POSE_CLIP,
  SEAT_HEIGHT,
  SEAT_RADIUS,
  SEATS,
  TABLE_HEIGHT,
} from "./config";

describe("scene config", () => {
  it("FR-UI-4: MOUTH_SCALE matches docs/FRONTEND.md §6", () => {
    expect(MOUTH_SCALE).toEqual({
      idle: 1.0,
      engaged: 1.0,
      concerned: 0.8,
      thinking: 0.6,
      skeptical: 0.4,
      impressed: 0.7,
      aggressive: 0.3,
    });
  });

  it("FR-UI-3: engaged and concerned map onto the five base clips", () => {
    expect(POSE_CLIP).toEqual({
      idle: "idle",
      thinking: "thinking",
      skeptical: "skeptical",
      impressed: "impressed",
      aggressive: "aggressive",
      engaged: "idle",
      concerned: "thinking",
    });
    for (const clip of Object.values(POSE_CLIP)) {
      expect(CLIP_NAMES).toContain(clip);
    }
  });

  it("FR-UI-1: three seats sit on the far arc, all facing the candidate", () => {
    const xs = AGENT_IDS.map((agent) => SEATS[agent].position[0]);
    expect(new Set(xs).size).toBe(3);
    for (const agent of AGENT_IDS) {
      const seat = SEATS[agent];
      expect(seat.position[2]).toBeLessThan(0);
      expect(Math.hypot(seat.position[0], seat.position[2])).toBeCloseTo(SEAT_RADIUS);
      // Facing direction (sin yaw, cos yaw) must point at the candidate's seat.
      const toCandidate = [
        CANDIDATE_EYE[0] - seat.position[0],
        CANDIDATE_EYE[2] - seat.position[2],
      ];
      const length = Math.hypot(toCandidate[0] ?? 0, toCandidate[1] ?? 0);
      expect(Math.sin(seat.yaw)).toBeCloseTo((toCandidate[0] ?? 0) / length);
      expect(Math.cos(seat.yaw)).toBeCloseTo((toCandidate[1] ?? 0) / length);
    }
  });

  it("FR-UI-1: scale is real-world (table ~0.75 m, seated eye ~1.2 m)", () => {
    expect(TABLE_HEIGHT).toBeCloseTo(0.75);
    expect(CANDIDATE_EYE[1]).toBeCloseTo(1.2);
    for (const agent of AGENT_IDS) {
      expect(SEATS[agent].headPosition[1]).toBeCloseTo(SEAT_HEIGHT + 0.72);
    }
  });

  it("FR-UI-5: every persona has a name and role title for its name plate", () => {
    const names = AGENT_IDS.map((agent) => PERSONAS[agent].name);
    expect(new Set(names).size).toBe(3);
    expect(names.every((name) => name.length > 0)).toBe(true);
    expect(AGENT_IDS.map((agent) => PERSONAS[agent].role)).toEqual([
      "Technical Lead",
      "HR Manager",
      "Stress Tester",
    ]);
  });

  it("FRONTEND §5: MORPH_MAP names the morphs the presets and lip-sync need", () => {
    expect(Object.keys(MORPH_MAP).sort()).toEqual(
      [
        "jawOpen",
        "browInnerUp",
        "browDownLeft",
        "browDownRight",
        "eyeSquintLeft",
        "eyeSquintRight",
        "mouthSmileLeft",
        "mouthSmileRight",
        "eyeBlinkLeft",
        "eyeBlinkRight",
      ].sort(),
    );
  });
});
