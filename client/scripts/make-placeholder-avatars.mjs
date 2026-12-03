#!/usr/bin/env node
// Generates low-poly placeholder avatars and animation clips into public/avatars/ so the boardroom
// runs before real Avaturn + Mixamo exports exist (see public/avatars/README.md).
//
//   node scripts/make-placeholder-avatars.mjs
//
// Colours come from src/lib/tokens.ts and morph names from src/scene/config.ts (MORPH_MAP), read
// as text so there is a single source of truth and no hand-typed hex values.
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Document, NodeIO } from "@gltf-transform/core";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const OUT_DIR = join(ROOT, "public", "avatars");

function readSource(relPath) {
  return readFileSync(join(ROOT, relPath), "utf8");
}

function readPalette() {
  const block = readSource("src/lib/tokens.ts").match(
    /export const palette = \{([\s\S]*?)\} as const;/,
  );
  if (!block?.[1]) throw new Error("palette block not found in src/lib/tokens.ts");
  return Object.fromEntries(
    [...block[1].matchAll(/"?([a-z0-9-]+)"?:\s*"(#[0-9a-fA-F]{6})"/g)].map((m) => [m[1], m[2]]),
  );
}

/** [logicalKey, morphTargetName] pairs from MORPH_MAP. */
function readMorphMap() {
  const block = readSource("src/scene/config.ts").match(
    /export const MORPH_MAP = \{([\s\S]*?)\} as const;/,
  );
  if (!block?.[1]) throw new Error("MORPH_MAP block not found in src/scene/config.ts");
  return [...block[1].matchAll(/(\w+):\s*"(\w+)"/g)].map((m) => [m[1], m[2]]);
}

const PALETTE = readPalette();
const MORPH_MAP = readMorphMap();

/** sRGB hex → linear RGB, as glTF baseColorFactor expects. */
function hexToLinear(hex) {
  const channel = (i) => {
    const v = Number.parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return [channel(0), channel(1), channel(2), 1];
}

function token(name) {
  const hex = PALETTE[name];
  if (!hex) throw new Error(`palette token "${name}" missing from src/lib/tokens.ts`);
  return hexToLinear(hex);
}

// ------------------------------------------------------------------ geometry helpers

/** Appends a triangle, flipping winding so it faces away from `outward`. */
function pushTriangle(indices, positions, a, b, c, outward) {
  const [ax, ay, az] = positions[a];
  const [bx, by, bz] = positions[b];
  const [cx, cy, cz] = positions[c];
  const ux = bx - ax,
    uy = by - ay,
    uz = bz - az;
  const vx = cx - ax,
    vy = cy - ay,
    vz = cz - az;
  const nx = uy * vz - uz * vy,
    ny = uz * vx - ux * vz,
    nz = ux * vy - uy * vx;
  const dot = nx * outward[0] + ny * outward[1] + nz * outward[2];
  if (dot >= 0) indices.push(a, b, c);
  else indices.push(a, c, b);
}

function boxGeometry(width, height, depth) {
  const [x, y, z] = [width / 2, height / 2, depth / 2];
  const faces = [
    {
      n: [1, 0, 0],
      corners: [
        [x, -y, z],
        [x, -y, -z],
        [x, y, -z],
        [x, y, z],
      ],
    },
    {
      n: [-1, 0, 0],
      corners: [
        [-x, -y, -z],
        [-x, -y, z],
        [-x, y, z],
        [-x, y, -z],
      ],
    },
    {
      n: [0, 1, 0],
      corners: [
        [-x, y, z],
        [x, y, z],
        [x, y, -z],
        [-x, y, -z],
      ],
    },
    {
      n: [0, -1, 0],
      corners: [
        [-x, -y, -z],
        [x, -y, -z],
        [x, -y, z],
        [-x, -y, z],
      ],
    },
    {
      n: [0, 0, 1],
      corners: [
        [-x, -y, z],
        [x, -y, z],
        [x, y, z],
        [-x, y, z],
      ],
    },
    {
      n: [0, 0, -1],
      corners: [
        [x, -y, -z],
        [-x, -y, -z],
        [-x, y, -z],
        [x, y, -z],
      ],
    },
  ];
  const positions = [];
  const normals = [];
  const indices = [];
  for (const face of faces) {
    const base = positions.length;
    for (const corner of face.corners) {
      positions.push(corner);
      normals.push(face.n);
    }
    pushTriangle(indices, positions, base, base + 1, base + 2, face.n);
    pushTriangle(indices, positions, base, base + 2, base + 3, face.n);
  }
  return { positions, normals, indices };
}

const smooth = (v) => Math.min(1, Math.max(0, v));
const gauss = (v, centre, sigma) => Math.exp(-((v - centre) ** 2) / (2 * sigma * sigma));
const front = (z) => smooth(z + 0.2);

/**
 * Morph displacement in unit-sphere space, per logical key. Left = negative x.
 * Each key moves a small region of the face so the target is visibly different from the base.
 */
const MORPH_DELTA = {
  jawOpen: ([, y, z]) => {
    const w = smooth((-y - 0.15) / 0.5) * front(z);
    return [0, -0.28 * w, 0.05 * w];
  },
  browInnerUp: ([x, y, z]) => {
    const w = smooth((y - 0.25) / 0.3) * front(z) * gauss(x, 0, 0.35);
    return [0, 0.12 * w, 0];
  },
  browDownLeft: ([x, y, z]) => {
    const w = smooth((y - 0.2) / 0.3) * front(z) * gauss(x, -0.35, 0.25);
    return [0, -0.12 * w, 0.02 * w];
  },
  browDownRight: ([x, y, z]) => {
    const w = smooth((y - 0.2) / 0.3) * front(z) * gauss(x, 0.35, 0.25);
    return [0, -0.12 * w, 0.02 * w];
  },
  eyeSquintLeft: ([x, y, z]) => [
    0,
    -0.05 * gauss(x, -0.35, 0.15) * gauss(y, 0.12, 0.12) * front(z),
    0,
  ],
  eyeSquintRight: ([x, y, z]) => [
    0,
    -0.05 * gauss(x, 0.35, 0.15) * gauss(y, 0.12, 0.12) * front(z),
    0,
  ],
  eyeBlinkLeft: ([x, y, z]) => {
    const w = gauss(x, -0.35, 0.15) * gauss(y, 0.12, 0.1) * front(z);
    return [0, -0.14 * w, 0.02 * w];
  },
  eyeBlinkRight: ([x, y, z]) => {
    const w = gauss(x, 0.35, 0.15) * gauss(y, 0.12, 0.1) * front(z);
    return [0, -0.14 * w, 0.02 * w];
  },
  mouthSmileLeft: ([x, y, z]) => {
    const w = gauss(x, -0.28, 0.18) * gauss(y, -0.38, 0.14) * front(z);
    return [-0.06 * w, 0.08 * w, 0];
  },
  mouthSmileRight: ([x, y, z]) => {
    const w = gauss(x, 0.28, 0.18) * gauss(y, -0.38, 0.14) * front(z);
    return [0.06 * w, 0.08 * w, 0];
  },
};

const HEAD_RADII = [0.1, 0.12, 0.11];

/** Ellipsoid head with one REAL morph target per MORPH_MAP entry (the morph code path runs). */
function headGeometry() {
  const rings = 18;
  const segments = 24;
  const unit = [];
  for (let r = 0; r <= rings; r++) {
    const phi = (r / rings) * Math.PI;
    for (let s = 0; s <= segments; s++) {
      const theta = (s / segments) * 2 * Math.PI;
      unit.push([Math.sin(phi) * Math.cos(theta), Math.cos(phi), Math.sin(phi) * Math.sin(theta)]);
    }
  }
  const scale = (v) => [v[0] * HEAD_RADII[0], v[1] * HEAD_RADII[1], v[2] * HEAD_RADII[2]];
  const positions = unit.map(scale);
  const normals = unit.map((u) => {
    const n = [u[0] / HEAD_RADII[0] ** 2, u[1] / HEAD_RADII[1] ** 2, u[2] / HEAD_RADII[2] ** 2];
    const len = Math.hypot(...n);
    return n.map((c) => c / len);
  });
  const indices = [];
  const row = segments + 1;
  for (let r = 0; r < rings; r++) {
    for (let s = 0; s < segments; s++) {
      const a = r * row + s;
      const b = a + row;
      const outward = unit[a];
      if (r !== 0) pushTriangle(indices, positions, a, b, a + 1, outward);
      if (r !== rings - 1) pushTriangle(indices, positions, a + 1, b, b + 1, outward);
    }
  }
  const targets = MORPH_MAP.map(([key, name]) => {
    const delta = MORPH_DELTA[key];
    if (!delta) throw new Error(`no placeholder morph defined for MORPH_MAP key "${key}"`);
    const displacement = unit.flatMap((u) => {
      const d = delta(u);
      return [d[0] * HEAD_RADII[0], d[1] * HEAD_RADII[1], d[2] * HEAD_RADII[2]];
    });
    return { name, displacement };
  });
  return { positions: positions.flat(), normals: normals.flat(), indices, targets };
}

// ------------------------------------------------------------------ glTF builders

const accessor = (doc, buffer, type, array) =>
  doc.createAccessor().setType(type).setArray(array).setBuffer(buffer);

function meshFromBox(doc, buffer, name, material, width, height, depth) {
  const geo = boxGeometry(width, height, depth);
  const prim = doc
    .createPrimitive()
    .setMaterial(material)
    .setAttribute("POSITION", accessor(doc, buffer, "VEC3", new Float32Array(geo.positions.flat())))
    .setAttribute("NORMAL", accessor(doc, buffer, "VEC3", new Float32Array(geo.normals.flat())))
    .setIndices(accessor(doc, buffer, "SCALAR", new Uint16Array(geo.indices)));
  return doc.createMesh(name).addPrimitive(prim);
}

function meshFromHead(doc, buffer, name, material) {
  const geo = headGeometry();
  const prim = doc
    .createPrimitive()
    .setMaterial(material)
    .setAttribute("POSITION", accessor(doc, buffer, "VEC3", new Float32Array(geo.positions)))
    .setAttribute("NORMAL", accessor(doc, buffer, "VEC3", new Float32Array(geo.normals)))
    .setIndices(accessor(doc, buffer, "SCALAR", new Uint16Array(geo.indices)));
  for (const target of geo.targets) {
    prim.addTarget(
      doc
        .createPrimitiveTarget(target.name)
        .setAttribute(
          "POSITION",
          accessor(doc, buffer, "VEC3", new Float32Array(target.displacement)),
        ),
    );
  }
  return doc
    .createMesh(name)
    .addPrimitive(prim)
    .setWeights(geo.targets.map(() => 0))
    .setExtras({ targetNames: geo.targets.map((t) => t.name) });
}

/** Rig shared by avatar and animation files: Root > Body (pivot at base), Head (pivot at neck). */
function buildRig(doc) {
  const scene = doc.createScene("Scene");
  const root = doc.createNode("Root");
  const body = doc.createNode("Body");
  const head = doc.createNode("Head").setTranslation([0, 0.72, 0]);
  scene.addChild(root);
  root.addChild(body);
  root.addChild(head);
  return { body, head };
}

function buildAvatar(bodyToken) {
  const doc = new Document();
  const buffer = doc.createBuffer();
  const { body, head } = buildRig(doc);
  const bodyMaterial = doc
    .createMaterial("Suit")
    .setBaseColorFactor(token(bodyToken))
    .setRoughnessFactor(0.7)
    .setMetallicFactor(0);
  const skinMaterial = doc
    .createMaterial("Skin")
    .setBaseColorFactor(token("ink-muted"))
    .setRoughnessFactor(0.55)
    .setMetallicFactor(0);

  const bodyMesh = meshFromBox(doc, buffer, "BodyGeom", bodyMaterial, 0.46, 0.6, 0.26);
  body.addChild(doc.createNode("BodyMesh").setTranslation([0, 0.3, 0]).setMesh(bodyMesh));
  head.addChild(
    doc.createNode("HeadMesh").setMesh(meshFromHead(doc, buffer, "HeadGeom", skinMaterial)),
  );
  return doc;
}

/** Quaternion [x, y, z, w] for Euler angles in XYZ order (three.js default). */
function quatFromEuler([x, y, z]) {
  const [c1, s1] = [Math.cos(x / 2), Math.sin(x / 2)];
  const [c2, s2] = [Math.cos(y / 2), Math.sin(y / 2)];
  const [c3, s3] = [Math.cos(z / 2), Math.sin(z / 2)];
  return [
    s1 * c2 * c3 + c1 * s2 * s3,
    c1 * s2 * c3 - s1 * c2 * s3,
    c1 * c2 * s3 + s1 * s2 * c3,
    c1 * c2 * c3 - s1 * s2 * s3,
  ];
}

/** Base clips: the Euler pose each bone reaches at t = 1 s. Keys are rest, pose, rest (2 s loop). */
const CLIPS = {
  idle: { Head: [0.02, 0.06, 0], Body: [0, 0, 0.01] },
  thinking: { Head: [-0.14, 0.2, 0.06], Body: [0, 0, 0] },
  skeptical: { Head: [0, -0.12, 0.14], Body: [0, 0, 0.02] },
  impressed: { Head: [0.12, 0, 0], Body: [-0.04, 0, 0] },
  aggressive: { Head: [0.08, 0, 0], Body: [0.12, 0, 0] },
};

function buildAnimations() {
  const doc = new Document();
  const buffer = doc.createBuffer();
  const { body, head } = buildRig(doc);
  const nodes = { Body: body, Head: head };
  const times = accessor(doc, buffer, "SCALAR", new Float32Array([0, 1, 2]));
  for (const [clipName, bones] of Object.entries(CLIPS)) {
    const animation = doc.createAnimation(clipName);
    for (const [boneName, euler] of Object.entries(bones)) {
      const rest = [0, 0, 0, 1];
      const values = accessor(
        doc,
        buffer,
        "VEC4",
        new Float32Array([...rest, ...quatFromEuler(euler), ...rest]),
      );
      const sampler = doc
        .createAnimationSampler()
        .setInput(times)
        .setOutput(values)
        .setInterpolation("LINEAR");
      animation.addSampler(sampler);
      animation.addChannel(
        doc
          .createAnimationChannel(`${clipName}-${boneName}`)
          .setTargetNode(nodes[boneName])
          .setTargetPath("rotation")
          .setSampler(sampler),
      );
    }
  }
  return doc;
}

// ------------------------------------------------------------------ main

mkdirSync(OUT_DIR, { recursive: true });
const io = new NodeIO();
const AVATARS = [
  ["technical.glb", "agent-technical"],
  ["hr.glb", "agent-hr"],
  ["stress.glb", "agent-stress"],
];
for (const [file, bodyToken] of AVATARS) {
  await io.write(join(OUT_DIR, file), buildAvatar(bodyToken));
}
await io.write(join(OUT_DIR, "animations.glb"), buildAnimations());
console.log(`wrote ${AVATARS.length} avatars and animations.glb to ${OUT_DIR}`);
