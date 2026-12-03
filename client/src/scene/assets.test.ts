import { readFileSync, statSync } from "node:fs";
import { basename, join } from "node:path";
import type { Mesh, Object3D } from "three";
import { type GLTF, GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import { AGENT_IDS } from "@/stores";
import { AVATAR_URLS, CLIP_NAMES, HEAD_NODE_NAME, MORPH_MAP } from "./config";

// Guards the placeholder (and later real) GLBs against name drift: a mismatch would make morphs
// and clips silently do nothing (docs/FRONTEND.md §5).
const AVATARS_DIR = join(__dirname, "../../public/avatars");

function parseGlb(file: string): Promise<GLTF> {
  return new Promise((resolve, reject) => {
    const bytes = readFileSync(join(AVATARS_DIR, file));
    new GLTFLoader().parse(new Uint8Array(bytes).buffer, "", resolve, reject);
  });
}

function morphMeshes(root: Object3D): Mesh[] {
  const found: Mesh[] = [];
  root.traverse((object) => {
    const mesh = object as Mesh;
    if (mesh.isMesh && mesh.morphTargetDictionary) found.push(mesh);
  });
  return found;
}

describe("avatar asset contract", () => {
  for (const agent of AGENT_IDS) {
    it(`FR-UI-4: ${basename(AVATAR_URLS[agent])} has a real morph target for every MORPH_MAP name`, async () => {
      const gltf = await parseGlb(basename(AVATAR_URLS[agent]));
      const meshes = morphMeshes(gltf.scene);
      expect(meshes.length).toBeGreaterThan(0);
      const names = new Set(
        meshes.flatMap((mesh) => Object.keys(mesh.morphTargetDictionary ?? {})),
      );
      for (const morph of Object.values(MORPH_MAP)) {
        expect(names).toContain(morph);
      }
    });

    it(`FR-UI-3: ${basename(AVATAR_URLS[agent])} has the head node the look-at pivot attaches to`, async () => {
      const gltf = await parseGlb(basename(AVATAR_URLS[agent]));
      expect(gltf.scene.getObjectByName(HEAD_NODE_NAME)).toBeDefined();
    });

    it(`FR-UI-3: ${basename(AVATAR_URLS[agent])} stays under 200 KB`, () => {
      expect(statSync(join(AVATARS_DIR, basename(AVATAR_URLS[agent]))).size).toBeLessThan(
        200 * 1024,
      );
    });
  }

  it("FR-UI-3: animations.glb provides every pose clip and each track resolves on every avatar", async () => {
    const animations = await parseGlb("animations.glb");
    const clipNames = animations.animations.map((clip) => clip.name);
    for (const clip of CLIP_NAMES) {
      expect(clipNames).toContain(clip);
    }
    for (const agent of AGENT_IDS) {
      const avatar = await parseGlb(basename(AVATAR_URLS[agent]));
      for (const clip of animations.animations) {
        for (const track of clip.tracks) {
          const nodeName = track.name.split(".")[0] ?? "";
          expect(
            avatar.scene.getObjectByName(nodeName),
            `${clip.name}: ${track.name}`,
          ).toBeDefined();
        }
      }
    }
  });
});
