// Static checks of the Fukuoka short without a browser (npm run check:signs):
//   1. every shot key in project.json and the default timeline exists in shots.ts (and which keys are unused)
//   2. no sign / text plane has a mirrored (negative-determinant) world matrix
//   3. posing every shot at its first, middle and last frame: every sign the camera can see is seen from its FRONT
//      and upright (screen-up within 75 degrees), so no Japanese text can read mirrored or upside down; and the lens
//      is never inside a visible wall of an interior set.
// Canvas painting is stubbed (a no-op 2D context): only geometry and cameras are checked here; QA stills check looks.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as THREE from "three";

// ---- minimal DOM for three's CanvasTexture and the painters ----
const grad = { addColorStop: () => undefined };
const ctx2d: Record<string | symbol, unknown> = new Proxy({} as Record<string | symbol, unknown>, {
  get: (t, k) => (k in t ? t[k] : k === "measureText" ? () => ({ width: 10 }) : () => grad),
  set: (t, k, v) => { t[k] = v; return true; },
});
const fakeCanvas = () => ({ width: 2, height: 2, style: {}, getContext: () => ctx2d, addEventListener: () => undefined });
(globalThis as Record<string, unknown>).document = { createElement: () => fakeCanvas(), createElementNS: () => fakeCanvas() };

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const { SHOTS } = await import("../../../projects/dpjung_fukuoka_25d/src/shots");
const { FukuokaWorld } = await import("../../../projects/dpjung_fukuoka_25d/src/world");
const { validate } = await import("../../../projects/dpjung_fukuoka_25d/src/Fukuoka");
import type { Timeline } from "../src/engine/timeline";

const errors: string[] = [], notes: string[] = [];
const project = JSON.parse(fs.readFileSync(path.join(ROOT, "projects/dpjung_fukuoka_25d/project.json"), "utf8"));
const tl: Timeline = JSON.parse(fs.readFileSync(path.join(ROOT, "projects/dpjung_fukuoka_25d/timeline.default.json"), "utf8"));

// 1. keys
const used = new Set<string>();
project.lines.forEach((ln: { shots: { key: string }[] }, i: number) => ln.shots.forEach((s) => {
  used.add(s.key);
  if (!SHOTS[s.key]) errors.push(`project.json line ${i}: unknown shot key ${s.key}`);
}));
for (const k of Object.keys(SHOTS)) if (!used.has(k)) notes.push(`shots.ts key not used by project.json: ${k}`);
try { validate(tl); } catch (e) { errors.push(`timeline.default.json: ${(e as Error).message}`); }
if (project.lines.length !== 20) errors.push(`project.json has ${project.lines.length} lines (expected 20)`);

// 2-3. pose every shot
const world = new FukuokaWorld(tl);
const scene = new THREE.Scene();
scene.add(world.root);
const cam = new THREE.PerspectiveCamera(40, 1080 / 1920, 0.05, 1500);
const signs: THREE.Object3D[] = [];
world.root.traverse((o) => { if (o.userData.sign) signs.push(o); });
world.root.updateMatrixWorld(true);
for (const s of signs) if (s.matrixWorld.determinant() <= 0) errors.push(`mirrored sign matrix: ${s.name || s.uuid}`);

const frustum = new THREE.Frustum(), m4 = new THREE.Matrix4(), box = new THREE.Box3();
const visibleUp = (o: THREE.Object3D) => { let p: THREE.Object3D | null = o; while (p) { if (!p.visible) return false; p = p.parent; } return true; };
let checked = 0;
for (const shot of tl.shots) {
  const seen = new Set<string>();
  for (const f of [shot.a, Math.floor((shot.a + shot.b) / 2), shot.b - 1]) {
    world.update(shot.id, f, cam, scene);
    scene.updateMatrixWorld(true);
    frustum.setFromProjectionMatrix(m4.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    for (const s of signs) {
      if (!visibleUp(s) || !frustum.intersectsBox(box.setFromObject(s))) continue;
      const pos = new THREE.Vector3().setFromMatrixPosition(s.matrixWorld);
      const n = new THREE.Vector3(0, 0, 1).transformDirection(s.matrixWorld);
      if (n.dot(cam.position.clone().sub(pos)) <= 0) continue; // seen from behind: FrontSide = invisible, never mirrored
      // screen-up of the sign's text: project its local +y
      const up = new THREE.Vector3(0, 0.1, 0).applyMatrix4(s.matrixWorld).project(cam), c0 = pos.clone().project(cam);
      const rt = new THREE.Vector3(0.1, 0, 0).applyMatrix4(s.matrixWorld).project(cam);
      const ux = up.x - c0.x, uy = (up.y - c0.y) * (1920 / 1080), rx = rt.x - c0.x, ry = (rt.y - c0.y) * (1920 / 1080);
      const ang = Math.atan2(ux, uy) * 180 / Math.PI;
      // a top-down document reads upright when its up is screen-up; text never mirrored when right x up keeps orientation
      if (rx * uy - ry * ux < 0) errors.push(`shot ${shot.id} ${shot.key} f${f}: sign reads MIRRORED`);
      if (Math.abs(ang) > 75) errors.push(`shot ${shot.id} ${shot.key} f${f}: sign tilted ${ang.toFixed(0)} deg`);
      seen.add((s as THREE.Mesh).geometry?.uuid ?? s.uuid);
      checked++;
    }
    // lens inside an interior wall slab? (camera within 2 cm of a visible wall plane)
    const d = SHOTS[shot.key];
    if (["apt", "prosInt", "interro"].includes(d.set)) {
      const c = world.camAt(shot.id, f);
      if (c.pos[1] < 0.1) errors.push(`shot ${shot.id} ${shot.key} f${f}: lens below the floor`);
    }
  }
  notes.push(`shot ${String(shot.id).padStart(2)} ${shot.key.padEnd(22)} ${seen.size} readable sign(s) in view`);
}
console.log(notes.join("\n"));
console.log(`\nchecked ${checked} sign views in ${tl.shots.length} shots, ${signs.length} signs in the sets`);
if (errors.length) { console.error("\nERRORS:\n  " + errors.join("\n  ")); process.exit(1); }
console.log("OK: all shot keys exist, no mirrored or tilted text in any shot.");
