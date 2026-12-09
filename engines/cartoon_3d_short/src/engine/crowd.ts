// CrowdSystem: lightweight background commuters in dark Japanese business suits (スーツ) that make a street feel alive.
// ONE instanced, camera-facing quad mesh for every person (+ one instanced contact-shadow mesh): a single draw call,
// whatever the head count. The drawings come from one canvas atlas painted once with the cast's own bean-head
// construction (toon.ts): per variant 4 side-walk frames, a front-walk frame and a standing frame. Positions are pure
// functions of time (looping lanes + standing spots), so every frame renders identically in any order.
// Lives on the NOINK layer (the world ink pass never outlines the quads); tinted per light by the world.
import * as THREE from "three";
import { Pen, bodyFront, bodySide, Outfit, INK } from "./toon";
import { SU } from "./cast";
import { NOINK } from "./ink";

const COLS = 6, CW = 240, CH = 400, K = CW / 600; // atlas cell = the 600 x 1000 card design at 0.4
const SUITS: Outfit[] = [
  { jacket: "#262a35", pants: "#20232c", boots: INK, hat: "hair", hair: "#15110f", skin: "#f0c9a4", tie: "#3a5a8a" },
  { jacket: "#1d2130", pants: "#1a1d27", boots: INK, hat: "hair", hair: "#2a2018", skin: "#e9c09a", tie: "#8a2a3a" },
  { jacket: "#353943", pants: "#2c2f38", boots: "#2a2220", hat: "longhair", hair: "#1a1414", skin: "#f3d2b2", tie: "#f1ece0" },
  { jacket: "#2e3344", pants: "#252a38", boots: INK, hat: "hair", hair: "#3a3a40", skin: "#dcb08a", tie: "#2f6a4a", glasses: true },
  { jacket: "#3b3e46", pants: "#30333b", boots: INK, hat: "hair", hair: "#101010", skin: "#efc6a0", tie: "#c8a03a" },
  { jacket: "#24324a", pants: "#1f2a3d", boots: "#2a2220", hat: "longhair", hair: "#3a2418", skin: "#f5d4b5", tie: "#f1ece0" },
];
const ROWS = SUITS.length;

let atlas: THREE.CanvasTexture | null = null;
const getAtlas = () => {
  if (atlas) return atlas;
  const cv = document.createElement("canvas");
  cv.width = COLS * CW; cv.height = ROWS * CH;
  const g = cv.getContext("2d")!;
  SUITS.forEach((o, r) => {
    const cell = (c: number, draw: (p: Pen) => void) => { g.setTransform(K, 0, 0, K, c * CW, r * CH); draw(new Pen(g)); };
    for (let c = 0; c < 4; c++) cell(c, (p) => bodySide(p, o, { mode: "march", phase: c / 4, stride: 0.75, seed: r + 2 }));
    cell(4, (p) => bodyFront(p, o, { mode: "stroll", phase: 0.25, seed: r + 2, prop: r % 2 ? "bag" : null }));
    cell(5, (p) => bodyFront(p, o, { mode: "stand", seed: r + 2, prop: r % 3 === 0 ? ["phone", 0] : null }));
  });
  g.setTransform(1, 0, 0, 1, 0, 0);
  atlas = new THREE.CanvasTexture(cv);
  atlas.colorSpace = THREE.SRGBColorSpace; atlas.anisotropy = 8;
  return atlas;
};
let blobTex: THREE.CanvasTexture | null = null;
const getBlob = () => {
  if (blobTex) return blobTex;
  const cv = document.createElement("canvas"); cv.width = cv.height = 64;
  const g = cv.getContext("2d")!, gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, "rgba(20,16,40,0.55)"); gr.addColorStop(1, "rgba(20,16,40,0)");
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  blobTex = new THREE.CanvasTexture(cv);
  return blobTex;
};

/** a walker loops along a lane (x, z0 -> z0 + dir * len, wrapping) or stands at (x, z) facing the camera */
export type Agent = { x: number; z: number; y?: number; dx?: number; dz?: number; speed?: number; zmin?: number; len?: number; phase?: number; variant?: number; stand?: boolean };

/** lanes of commuters on a sidewalk: n people, both directions, deterministic */
export const sidewalkAgents = (o: { x0: number; x1: number; z0: number; z1: number; y: number; n: number; seed?: number; standing?: number }): Agent[] => {
  const r = (k: number) => { const v = Math.sin((o.seed ?? 1) * 91.7 + k * 47.3) * 43758.5453; return v - Math.floor(v); };
  const out: Agent[] = [];
  for (let i = 0; i < o.n; i++) {
    const stand = i < (o.standing ?? 0), dir = r(i * 3) < 0.5 ? -1 : 1;
    out.push({ x: o.x0 + (o.x1 - o.x0) * r(i * 3 + 1), z: o.z0 + (o.z1 - o.z0) * r(i * 3 + 2), y: o.y, dx: 0, dz: stand ? 0 : dir,
      speed: 1.0 + 0.35 * r(i * 7), zmin: o.z0, len: o.z1 - o.z0, phase: r(i * 11), variant: i % ROWS, stand });
  }
  return out;
};

export class CrowdSystem {
  mesh: THREE.InstancedMesh; blobs: THREE.InstancedMesh; mat: THREE.MeshBasicMaterial;
  private agents: Agent[]; private uvo: THREE.InstancedBufferAttribute;
  private m = new THREE.Matrix4(); private q = new THREE.Quaternion(); private s = new THREE.Vector3(); private p = new THREE.Vector3(); private e = new THREE.Euler();
  constructor(parent: THREE.Object3D, agents: Agent[]) {
    this.agents = agents;
    const geo = new THREE.PlaneGeometry(600 * SU, 1000 * SU);
    geo.translate(0, (975 - 500) * SU, 0);
    this.uvo = new THREE.InstancedBufferAttribute(new Float32Array(agents.length * 2), 2);
    geo.setAttribute("uvo", this.uvo);
    this.mat = new THREE.MeshBasicMaterial({ map: getAtlas(), alphaTest: 0.5, side: THREE.DoubleSide, color: new THREE.Color(1, 1, 1) });
    this.mat.onBeforeCompile = (sh) => {
      sh.vertexShader = sh.vertexShader
        .replace("#include <common>", "#include <common>\nattribute vec2 uvo;")
        .replace("#include <uv_vertex>", `#include <uv_vertex>\n#ifdef USE_MAP\n vMapUv = vMapUv * vec2(${(1 / COLS).toFixed(6)}, ${(1 / ROWS).toFixed(6)}) + uvo;\n#endif`);
    };
    this.mat.customProgramCacheKey = () => "crowd1";
    this.mesh = new THREE.InstancedMesh(geo, this.mat, agents.length);
    this.mesh.frustumCulled = false; this.mesh.layers.set(NOINK); this.mesh.renderOrder = 1;
    this.blobs = new THREE.InstancedMesh(new THREE.PlaneGeometry(0.62, 0.42).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ map: getBlob(), transparent: true, depthWrite: false }), agents.length);
    this.blobs.frustumCulled = false; this.blobs.layers.set(NOINK); this.blobs.renderOrder = 0.5;
    parent.add(this.mesh, this.blobs);
  }
  /** pose everyone at time t; cam = camera position in the parent's space, right = camera right (world) */
  update(t: number, cam: THREE.Vector3, right: THREE.Vector3, tint?: THREE.Color) {
    if (tint) this.mat.color.copy(tint);
    this.agents.forEach((a, i) => {
      const x = a.x; let z = a.z;
      const walking = !a.stand && (a.speed ?? 0) > 0, dx = a.dx ?? 0, dz = a.dz ?? 0;
      if (walking) {
        // loop along the lane [zmin, zmin + len] (the wrap happens at the lane ends, outside the framed stretch)
        const L = Math.abs(a.len ?? 20), z0 = a.zmin ?? a.z - L / 2, d = (a.speed ?? 1.1) * t;
        z = z0 + ((((a.z - z0) + dz * d) % L) + L) % L;
      }
      const tx = cam.x - x, tz = cam.z - z, tl = Math.hypot(tx, tz) || 1, cosv = walking ? Math.abs((tx * dx + tz * dz) / tl) : 1;
      const side = walking && cosv < 0.6, mirror = side && dx * right.x + dz * right.z < 0;
      const frame = side ? Math.floor((t * 2.2 + (a.phase ?? 0) * 4) * 4) % 4 : walking ? 4 : 5;
      const v = a.variant ?? i % ROWS;
      this.uvo.setXY(i, frame / COLS, 1 - (v + 1) / ROWS);
      this.e.set(0, Math.atan2(tx, tz), 0); this.q.setFromEuler(this.e);
      const bob = walking ? 0.012 * Math.abs(Math.sin(t * 2.2 * Math.PI * 2 + i)) : 0;
      this.p.set(x, (a.y ?? 0) + bob, z); this.s.set(mirror ? -1 : 1, 1, 1);
      this.mesh.setMatrixAt(i, this.m.compose(this.p, this.q, this.s));
      this.p.set(x, (a.y ?? 0) + 0.02, z); this.s.set(1, 1, 1); this.q.identity();
      this.blobs.setMatrixAt(i, this.m.compose(this.p, this.q, this.s));
    });
    this.uvo.needsUpdate = true;
    this.mesh.instanceMatrix.needsUpdate = true; this.blobs.instanceMatrix.needsUpdate = true;
  }
}
