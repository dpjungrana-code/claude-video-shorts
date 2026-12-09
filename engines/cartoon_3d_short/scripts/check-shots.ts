// Static checks of the Fukuoka short without a browser (npm run check:signs):
//   1. every shot key in project.json and the default timeline exists in shots.ts (and which keys are unused)
//   2. no sign / text plane has a mirrored (negative-determinant) world matrix
//   3. posing every continuous scene every 10 frames (+ its first / last frame): every sign the camera can see is seen
//      from its FRONT and never mirrored, and upright (screen-up within 75 degrees) unless the lens looks steeply down
//      (top-down crane); the lens is never below a floor, inside a solid prop (sets.ts obstacles) or inside the
//      パトカー; the パトカー never overlaps a tree / pole / prop; and the camera never stops (moves every second).
// Canvas painting is stubbed (a no-op 2D context): only geometry and cameras are checked here; QA stills check looks.
// Another story on the same sets: npm run check:signs -- --project projects/<name>/project.json --timeline build/<name>/timeline.json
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
const { SHOTS, makeCtx } = await import("../../../projects/dpjung_fukuoka_25d/src/shots");
const { shotDef } = await import("../../../projects/dpjung_fukuoka_25d/src/jsonscene");
const { FukuokaWorld } = await import("../../../projects/dpjung_fukuoka_25d/src/world");
const { validate } = await import("../../../projects/dpjung_fukuoka_25d/src/Fukuoka");
import type { Timeline } from "../src/engine/timeline";

const errors: string[] = [], notes: string[] = [];
const arg = (k: string, d: string) => { const i = process.argv.indexOf("--" + k); return i >= 0 ? process.argv[i + 1] : d; };
const PROJECT = path.resolve(ROOT, arg("project", "projects/dpjung_fukuoka_25d/project.json"));
const TIMELINE = path.resolve(ROOT, arg("timeline", "projects/dpjung_fukuoka_25d/timeline.default.json"));
const project = JSON.parse(fs.readFileSync(PROJECT, "utf8"));
const tl: Timeline = JSON.parse(fs.readFileSync(TIMELINE, "utf8"));
console.log(`project ${path.relative(ROOT, PROJECT)} · timeline ${path.relative(ROOT, TIMELINE)}`);

// 1. keys
const used = new Set<string>();
project.lines.forEach((ln: { shots?: { key: string }[] }, i: number) => (ln.shots ?? []).forEach((s) => {
  used.add(s.key);
  if (!SHOTS[s.key] && !project.scenes?.[s.key]) errors.push(`project.json line ${i}: unknown scene key ${s.key}`);
}));
for (const k of Object.keys(SHOTS)) if (!used.has(k)) notes.push(`shots.ts key not used by project.json: ${k}`);
try { validate(tl); } catch (e) { errors.push(`timeline.default.json: ${(e as Error).message}`); }
if (PROJECT.endsWith("dpjung_fukuoka_25d/project.json") && project.lines.length !== 20) errors.push(`project.json has ${project.lines.length} lines (expected 20)`);
if (!(project.lines[0]?.shots ?? []).length) errors.push("project.json line 0 must open a scene (shots: [{key, loc}])");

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
let checked = 0, samples = 0;
const H = world.handles;
const inBox = (p: number[], o: { min: number[]; max: number[] }, pad = 0.04) =>
  p.every((v, i) => v > o.min[i] - pad && v < o.max[i] + pad);
for (const shot of tl.shots) {
  const seen = new Set<string>();
  const frames: number[] = [];
  for (let f = shot.a; f < shot.b; f += 10) frames.push(f);
  frames.push(shot.b - 1);
  let lastPos: number[] | null = null, lastMove = shot.a;
  for (const f of frames) {
    samples++;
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
      const down = new THREE.Vector3(0, 0, -1).transformDirection(cam.matrixWorld).y < -0.8; // top-down: tilt is fine
      // a top-down document reads upright when its up is screen-up; text never mirrored when right x up keeps orientation
      if (rx * uy - ry * ux < 0) errors.push(`shot ${shot.id} ${shot.key} f${f}: sign reads MIRRORED`);
      // a paper lying flat on a desk seen from across the room (> 3 m) reads at any angle, like in life
      const flatFar = n.y > 0.7 && cam.position.distanceTo(pos) > 3;
      if (Math.abs(ang) > 75 && !down && !flatFar) errors.push(`shot ${shot.id} ${shot.key} f${f}: sign tilted ${ang.toFixed(0)} deg at (${pos.toArray().map((v) => v.toFixed(2)).join(", ")})`);
      seen.add((s as THREE.Mesh).geometry?.uuid ?? s.uuid);
      checked++;
    }
    // lens below the floor / inside a solid prop / inside the car; the car clear of trees, poles and props
    const d = shotDef(tl, shot.key)!, c = world.camAt(shot.id, f), obs = H.obstacles[d.set];
    if (["apt", "prosInt", "interro"].includes(d.set) && c.pos[1] < 0.1) errors.push(`shot ${shot.id} ${shot.key} f${f}: lens below the floor`);
    if (d.set === "street" && c.pos[1] < 0.3) errors.push(`shot ${shot.id} ${shot.key} f${f}: lens at road level`);
    for (const o of obs) if (inBox(c.pos, o)) errors.push(`shot ${shot.id} ${shot.key} f${f}: lens inside the ${o.what}`);
    const car = d.props?.(makeCtx(tl, shot.id, f)).car;
    if (car && d.set === "street") {
      const yaw = car.yaw ?? 0, hx = Math.abs(Math.cos(yaw)) * H.car.halfWidth + Math.abs(Math.sin(yaw)) * H.car.halfLength;
      const hz = Math.abs(Math.sin(yaw)) * H.car.halfWidth + Math.abs(Math.cos(yaw)) * H.car.halfLength;
      const cb = { min: [car.x - hx, 0, car.z - hz], max: [car.x + hx, 1.65, car.z + hz] };
      if (inBox(c.pos, cb, 0.15)) errors.push(`shot ${shot.id} ${shot.key} f${f}: lens inside the パトカー`);
      for (const o of obs) if (o.min[0] < cb.max[0] && o.max[0] > cb.min[0] && o.min[2] < cb.max[2] && o.max[2] > cb.min[2] && o.min[1] < cb.max[1])
        errors.push(`shot ${shot.id} ${shot.key} f${f}: パトカー overlaps the ${o.what}`);
    }
    // the camera never stops: something (position or look) moves at least 2 mm between samples, every second
    const sig = [...c.pos, ...c.look];
    if (!lastPos || Math.hypot(...sig.map((v, i) => v - lastPos![i])) > 0.002) lastMove = f;
    else if (f - lastMove > 30) errors.push(`shot ${shot.id} ${shot.key} f${f}: camera frozen for ${f - lastMove} frames`);
    lastPos = sig;
  }
  notes.push(`shot ${String(shot.id).padStart(2)} ${shot.key.padEnd(22)} ${seen.size} readable sign(s) in view`);
}
console.log(notes.join("\n"));
console.log(`\nchecked ${checked} sign views at ${samples} poses in ${tl.shots.length} scene shots, ${signs.length} signs in the sets`);
if (errors.length) { console.error("\nERRORS:\n  " + errors.join("\n  ")); process.exit(1); }
console.log("OK: all scene keys exist, no mirrored or tilted text, lens and パトカー clear of every prop, the camera never stops.");
