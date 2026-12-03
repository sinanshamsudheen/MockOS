import { describe, expect, it } from "vitest";
import {
  advanceRig,
  type CameraPose,
  cameraPoseFor,
  createRig,
  poseAt,
  retargetRig,
} from "./camera";
import { OVERVIEW_TARGET, SEATS, TIMING } from "./config";

const expectVec = (actual: readonly number[], expected: readonly number[]) => {
  expect(actual).toHaveLength(expected.length);
  for (const [i, value] of expected.entries()) {
    expect(actual[i]).toBeCloseTo(value);
  }
};

describe("camera framing", () => {
  it("FR-UI-2: camera targets the active speaker's head, overview when nobody speaks", () => {
    expectVec(cameraPoseFor("technical").lookAt, SEATS.technical.headPosition);
    expectVec(cameraPoseFor("stress").lookAt, SEATS.stress.headPosition);
    expectVec(cameraPoseFor(null).lookAt, OVERVIEW_TARGET);
  });

  it("FR-UI-2: camera eases to the new speaker over 300 ms", () => {
    const overview = cameraPoseFor(null);
    const target: CameraPose = cameraPoseFor("stress");
    expect(TIMING.cameraSeconds).toBe(0.3);
    let rig = retargetRig(createRig(overview), target, false);
    rig = advanceRig(rig, 0.15);
    const mid = poseAt(rig).lookAt;
    expect(mid[0]).toBeGreaterThan(Math.min(overview.lookAt[0], target.lookAt[0]));
    expect(mid[0]).toBeLessThan(Math.max(overview.lookAt[0], target.lookAt[0]));
    rig = advanceRig(rig, 0.1);
    expect(poseAt(rig).lookAt[0]).not.toBeCloseTo(target.lookAt[0]);
    rig = advanceRig(rig, 0.1);
    expectVec(poseAt(rig).lookAt, target.lookAt);
  });

  it("FR-UI-2: reduced motion snaps the camera straight to the new speaker", () => {
    const target = cameraPoseFor("hr");
    const rig = retargetRig(createRig(cameraPoseFor(null)), target, true);
    expectVec(poseAt(rig).lookAt, target.lookAt);
    expectVec(poseAt(rig).position, target.position);
  });
});
