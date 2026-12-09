// One acting character per frame: the beat list (emote.ts) + where the character is and how it moves -> a living
// CharacterRig card (rig.ts) for the world:
//   facing   from the movement direction while walking, else toward `faceTo` (talk partner, door, desk) relative to the
//            camera -> front / 3/4 / profile / back (a walker entering a room shows its back or 3/4, never a sideways slide)
//   legs     walk phase = distance travelled / stride cycle (planted feet), amplitude from speed (settles to a stance)
//   mouth    the voice's RMS envelope (timeline.lip, pipeline.py) on the frames the character speaks -> 5 mouth shapes,
//            shaped by the emotion (shout when angry, wide happy mouth when laughing, trembling when crying)
//   eyes     blinks every 2.5-4.5 s (own phase per character) + a blink on every emotion swap; pupils on the gaze target
//   hands    the beat's gesture / prop, drawn in the gripping hand; optional 3D arm (Stage.links) for a world prop
// Static 3x2 AI emotion sheets (sprites.ts) are an explicit opt-in only (timeline.staticCast, project.json
// "static_cast_sheets": true); by default every character is the articulated rig.
import * as THREE from "three";
import { person, blob, lidAt, tier, Stage, CamInfo, Who, FrontOpts, light2D, SU, hh, Place } from "./cast";
import { act, bodyScale, Beat, Acting } from "./emote";
import { sheetFor, drawSheet } from "./sprites";
import { Timeline, lipAt } from "./timeline";
import { drawRig, rigKey, RigPose, Mouth, Gesture, RigOut } from "./rig";
import { Pen } from "./toon";
import type { Expr, Prop } from "./toon";

export type PerformOpts = {
  /** stand / walk / sit ("stroll" = walk, legacy) */ mode?: FrontOpts["mode"] | "walk";
  phase?: number; facing?: -1 | 0 | 1; ownLines?: number[]; shadow?: boolean; scale?: number;
  slash?: number; face?: Expr; tilt?: number;
  /** walking: velocity [vx, vz] (m/s, set-local) and distance travelled so far (m) */ vel?: [number, number]; dist?: number;
  /** sit: seat height above the floor the card stands on (m) */ seat?: number;
  /** turn toward this set-local [x, z] while standing */ faceTo?: [number, number];
  /** pupils look at this set-local point (default: the faceTo point at head height) */ gazeAt?: [number, number, number];
  /** stamp gesture: desk top height above the card's floor (m) */ desk?: number;
  /** this arm is a real 3D arm drawn by the world (Stage.links) */ arm3d?: "L" | "R";
};
export type Performed = { A: Acting; place: Place | null; joints: RigOut | null; pose: RigPose | null };
const FRONT = { side: false, mirror: false };
const STRIDE = 190; // rig.ts step length at full amplitude (design units): one cycle = 2 steps

let probe: Pen | null = null;
/** joint positions of a pose without a visible draw (a 1 x 1 scratch canvas) */
export const rigJoints = (who: Who, pose: RigPose): RigOut => {
  if (!probe) { const cv = document.createElement("canvas"); cv.width = cv.height = 1; probe = new Pen(cv.getContext("2d")!); }
  return drawRig(probe, who.look!, pose);
};

const gestureOf = (A: Acting): [Gesture, number] => {
  if (A.wave !== undefined) return ["wave", 1];
  const pr = A.prop as Prop;
  if (!pr) return ["rest", 0];
  if (typeof pr === "string") {
    const m: Record<string, Gesture> = { cuffs: "cuffs", file: "file", shrug: "shrug", chest: "chest", bag: "bag", notebook: "notebook" };
    return [m[pr] ?? "rest", 1];
  }
  const [kind, k] = pr;
  return [(kind === "reach" || kind === "point" ? kind : kind) as Gesture, k];
};
/** loudness -> one of the five mouth shapes, biased by the emotion */
const mouthOf = (v: number, emo: Acting["emo"]): Mouth => {
  const b = v + (emo === "angry" ? 0.14 : emo === "laugh" ? 0.08 : emo === "thinking" ? -0.08 : 0);
  return b < 0.1 ? "closed" : b < 0.3 ? "small_o" : b < 0.55 ? "mid_open" : b < 0.8 ? "wide_talk" : "shout";
};

export const perform = (c: { t: number; tl: Timeline }, cam: CamInfo, out: Stage, who: Who, x: number, y: number, z: number, beats: Beat[], o: PerformOpts = {}): Performed => {
  const A = act(beats, c.t, { tl: c.tl, ownLines: o.ownLines });
  const sc = (o.scale ?? 1) * (who.scale ?? 1);
  const sheet = c.tl.staticCast ? sheetFor(who.sheet) : null;
  let [sx, sy] = bodyScale(c.t, A.since, who.i, sheet ? 1 : 0.45);
  const d = cam.pos.distanceTo(new THREE.Vector3(x, y + 1.2 * sc, z)) / sc, [w, h, k] = tier(d);
  if (o.shadow !== false) blob(cam, out, x, y, z, sc);
  if (sheet) {
    // opt-in static sheet: the talk cell + a small mouth bob of the whole card
    const emo = A.expr === "talk" && A.emo === "neutral" ? "talk" : A.emo;
    if (A.expr !== A.beat.emo && /talk|yell|grin|worried/.test(A.expr)) sy *= 1.012;
    const prop = (Array.isArray(A.prop) ? [A.prop[0], Math.round(A.prop[1] * 10) / 10] : A.prop) as Prop, sit = o.mode === "sit";
    const pl: Place = { key: `SH|${sheet}|${emo}|${sit ? "s" : ""}|${JSON.stringify(prop)}`, x, y, z, scale: sc, sx, sy, size: [w, h, k], draw: (p) => drawSheet(p, sheet, emo, { sit, prop }) };
    out.places.push(pl);
    return { A, place: pl, joints: null, pose: null };
  }
  if (!who.look) {
    const fo: FrontOpts = { mode: (o.mode === "walk" ? "stroll" : o.mode) ?? "stand", phase: o.phase, expr: o.face ?? A.expr, prop: A.prop, look: A.look, headTilt: A.headTilt,
      facing: A.facing ?? o.facing, wave: A.wave, blink: lidAt(c.t, who.i, A.swaps), fxT: A.fxT, slash: o.slash };
    const pl = person(cam, who, x, y, z, FRONT, fo, {}, sc);
    pl.sx = sx; pl.sy = sy; out.places.push(pl);
    return { A, place: pl, joints: null, pose: null };
  }
  // ---- facing (yaw relative to the camera) ----
  const tcx = cam.pos.x - x, tcz = cam.pos.z - z, tl = Math.hypot(tcx, tcz) || 1, rl = Math.hypot(cam.right.x, cam.right.z) || 1;
  const yawOf = (dx: number, dz: number) => (Math.atan2((dx * cam.right.x + dz * cam.right.z) / rl, (dx * tcx + dz * tcz) / tl) * 180) / Math.PI;
  const speed = o.vel ? Math.hypot(o.vel[0], o.vel[1]) : 0, walking = speed > 0.05 && o.mode !== "sit";
  const target = A.beat.faceTo ?? o.faceTo;
  let yaw: number;
  if (walking) yaw = yawOf(o.vel![0], o.vel![1]);
  else if (target && Math.hypot(target[0] - x, target[1] - z) > 0.05) {
    yaw = yawOf(target[0] - x, target[1] - z);
    // standing / talking: turn toward the partner but keep the face readable (strong 3/4 at most) unless truly behind
    if (Math.abs(yaw) < 115) yaw = Math.max(-68, Math.min(68, yaw * 0.85));
  } else yaw = ((A.facing ?? o.facing ?? 0) as number) * 24;
  // ---- legs ----
  const cycle = 2 * STRIDE * SU * sc;
  const amp = walking ? Math.min(1, speed / 0.7) : 0;
  const phase = walking ? (o.dist ?? speed * c.t) / cycle + 0.13 * who.i : 0;
  // ---- mouth: the voice envelope on this character's spoken frames ----
  let mouth: Mouth = "closed";
  if (A.talking) mouth = mouthOf(lipAt(c.tl, c.t) * (0.92 + 0.16 * hh(who.i, Math.floor(c.t * 10))), A.emo);
  else if (A.emo === "laugh") mouth = Math.floor(c.t * 7) % 2 ? "wide_talk" : "mid_open"; // "ha-ha-ha"
  else if (A.emo === "cry") mouth = Math.floor(c.t * 2.6 + who.i) % 3 === 0 ? "mid_open" : "closed"; // sobs
  // ---- eyes: blink + gaze ----
  const lid = lidAt(c.t, who.i, A.swaps);
  const gp = o.gazeAt ?? (target ? [target[0], y + 1.45 * sc, target[1]] : null);
  let gaze: [number, number];
  if (gp) {
    const hy = y + 1.45 * sc, dx = gp[0] - x, dy = gp[1] - hy, dz = gp[2] - z, dl = Math.hypot(dx, dy, dz) || 1;
    gaze = [Math.max(-1, Math.min(1, ((dx * cam.right.x + dz * cam.right.z) / rl / dl) * 1.6)), Math.max(-1, Math.min(1, (-dy / dl) * 1.8))];
  } else {
    const n = Math.floor(c.t / 1.3 + who.i * 0.37); // small saccades: the eyes are alive even with nothing to look at
    gaze = [(hh(who.i, n) - 0.5) * 0.7, (hh(who.i + 7, n) - 0.5) * 0.4];
  }
  if (A.look) gaze[0] = Math.max(-1, Math.min(1, gaze[0] + A.look));
  if (A.emo === "thinking") gaze = [gaze[0] * 0.4 + 0.5, -0.7];
  if (A.emo === "cry") gaze = [gaze[0], 0.5];
  const [gesture, gk] = gestureOf(A);
  const pose: RigPose = {
    yaw, mode: o.mode === "sit" ? "sit" : walking ? "walk" : "stand", phase, amp,
    seat: o.mode === "sit" ? (o.seat ?? 0.45) / (SU * sc) : undefined,
    emo: A.emo, prev: A.prev, blend: Math.min(1, Math.max(0, A.since / 0.25)), mouth, lid, gaze,
    gesture, k: gk, desk: o.desk !== undefined ? 975 - o.desk / (SU * sc) : undefined,
    headTilt: A.headTilt ?? 0, fxT: A.fxT, slash: o.slash, light: light2D(cam, false), arm3d: o.arm3d,
  };
  const look = who.look;
  const pl: Place = { key: `RIG|${rigKey(look, pose)}`, x, y, z, scale: sc, sx, sy, size: [w, h, k], draw: (p) => { drawRig(p, look, pose); } };
  out.places.push(pl);
  return { A, place: pl, joints: o.arm3d ? rigJoints(who, pose) : null, pose };
};
