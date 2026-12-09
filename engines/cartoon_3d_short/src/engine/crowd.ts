// CrowdSystem: lightweight background commuters in dark Japanese business suits (スーツ) that make a street feel alive.
// ONE instanced, camera-facing quad mesh for every person (+ one instanced contact-shadow mesh): a single draw call,
// whatever the head count. The drawings come from one canvas atlas painted once with the SAME articulated
// CharacterRig as the cast (rig.ts: same ink weight, face shading, proportions): per look 8 profile-walk frames, 4
// front-walk, 4 back-walk and a standing frame; the walk frame comes from the distance walked (planted feet). Positions
// are pure functions of time (looping lanes + standing spots), so every frame renders identically in any order.
// Lives on the NOINK layer (the world ink pass never outlines the quads); tinted per light by the world.
import * as THREE from "three";
import { Pen } from "./toon";
import { SU } from "./cast";
import { NOINK } from "./ink";
import { drawRig, Look, RigPose } from "./rig";

// atlas cell = the 600 x 1000 card design at 0.32; per look: 8 profile-walk frames, 4 front-walk, 4 back-walk, 1 standing
const CW = 192, CH = 320, K = CW / 600, PROF = 0, FRONTW = 8, BACKW = 12, STAND = 16, COLS = 17;
const CYCLE = 2 * 190 * SU; // one walk cycle (two steps) in metres: the drawn feet stay planted at this pace
const atlases = new Map<string, THREE.CanvasTexture>();
const getAtlas = (looks: Look[]) => {
  const key = looks.map((l) => l.name).join(",");
  let a = atlases.get(key);
  if (a) return a;
  const cv = document.createElement("canvas");
  cv.width = COLS * CW; cv.height = looks.length * CH;
  const g = cv.getContext("2d")!;
  const base: RigPose = { yaw: 0, mode: "walk", phase: 0, amp: 0.85, emo: "neutral", mouth: "closed", lid: 0, gaze: [0, 0], gesture: "rest", k: 0, light: -2.1 };
  looks.forEach((L, r) => {
    const cell = (c: number, P: Partial<RigPose>) => { g.setTransform(K, 0, 0, K, c * CW, r * CH); drawRig(new Pen(g), L, { ...base, ...P }); };
    const bag: Partial<RigPose> = r % 2 ? { gesture: "bag" } : {};
    for (let c = 0; c < 8; c++) cell(PROF + c, { yaw: 90, phase: c / 8, ...bag });
    for (let c = 0; c < 4; c++) cell(FRONTW + c, { yaw: 0, phase: c / 4, ...bag });
    for (let c = 0; c < 4; c++) cell(BACKW + c, { yaw: 180, phase: c / 4, ...bag });
    cell(STAND, { yaw: 14, mode: "stand", amp: 0, gesture: r % 3 === 0 ? "phone" : "rest", k: 0, gaze: [0, 0.6] });
  });
  g.setTransform(1, 0, 0, 1, 0, 0);
  a = new THREE.CanvasTexture(cv);
  a.colorSpace = THREE.SRGBColorSpace; a.anisotropy = 8;
  atlases.set(key, a);
  return a;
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
      speed: 1.0 + 0.35 * r(i * 7), zmin: o.z0, len: o.z1 - o.z0, phase: r(i * 11), variant: i, stand });
  }
  return out;
};

export class CrowdSystem {
  mesh: THREE.InstancedMesh; blobs: THREE.InstancedMesh; mat: THREE.MeshBasicMaterial;
  private agents: Agent[]; private uvo: THREE.InstancedBufferAttribute; private rows: number;
  private m = new THREE.Matrix4(); private q = new THREE.Quaternion(); private s = new THREE.Vector3(); private p = new THREE.Vector3(); private e = new THREE.Euler();
  /** looks: the commuter designs (CharacterRig, same construction as the cast) */
  constructor(parent: THREE.Object3D, agents: Agent[], looks: Look[]) {
    this.agents = agents; this.rows = looks.length;
    const ROWS = looks.length;
    const geo = new THREE.PlaneGeometry(600 * SU, 1000 * SU);
    geo.translate(0, (975 - 500) * SU, 0);
    this.uvo = new THREE.InstancedBufferAttribute(new Float32Array(agents.length * 2), 2);
    geo.setAttribute("uvo", this.uvo);
    this.mat = new THREE.MeshBasicMaterial({ map: getAtlas(looks), alphaTest: 0.5, side: THREE.DoubleSide, color: new THREE.Color(1, 1, 1) });
    this.mat.onBeforeCompile = (sh) => {
      sh.vertexShader = sh.vertexShader
        .replace("#include <common>", "#include <common>\nattribute vec2 uvo;")
        .replace("#include <uv_vertex>", `#include <uv_vertex>\n#ifdef USE_MAP\n vMapUv = vMapUv * vec2(${(1 / COLS).toFixed(6)}, ${(1 / ROWS).toFixed(6)}) + uvo;\n#endif`);
    };
    this.mat.customProgramCacheKey = () => "crowd2|" + ROWS;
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
      const tx = cam.x - x, tz = cam.z - z, tl = Math.hypot(tx, tz) || 1, cosv = walking ? (tx * dx + tz * dz) / tl : 1;
      // walk frame from the distance walked (feet planted); facing: toward the lens = front, away = back, else profile
      const dist = (a.speed ?? 1.1) * t + (a.phase ?? 0) * CYCLE, cyc = dist / CYCLE;
      let frame = STAND, mirror = false;
      if (walking) {
        if (cosv > 0.62) frame = FRONTW + (Math.floor(cyc * 4) % 4);
        else if (cosv < -0.62) frame = BACKW + (Math.floor(cyc * 4) % 4);
        else { frame = PROF + (Math.floor(cyc * 8) % 8); mirror = dx * right.x + dz * right.z < 0; }
      }
      const v = (a.variant ?? i) % this.rows;
      this.uvo.setXY(i, frame / COLS, 1 - (v + 1) / this.rows);
      this.e.set(0, Math.atan2(tx, tz), 0); this.q.setFromEuler(this.e);
      this.p.set(x, a.y ?? 0, z); this.s.set(mirror ? -1 : 1, 1, 1);
      this.mesh.setMatrixAt(i, this.m.compose(this.p, this.q, this.s));
      this.p.set(x, (a.y ?? 0) + 0.02, z); this.s.set(1, 1, 1); this.q.identity();
      this.blobs.setMatrixAt(i, this.m.compose(this.p, this.q, this.s));
    });
    this.uvo.needsUpdate = true;
    this.mesh.instanceMatrix.needsUpdate = true; this.blobs.instanceMatrix.needsUpdate = true;
  }
}
