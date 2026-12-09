// The Fukuoka short as six CONTINUOUS-CAMERA scenes ("the camera never stops"). project.json names one scene key on
// the first line of each scene (lines without `shots` continue the running scene); pipeline.py turns that into frame
// spans. Each key here is one camera path through timed keys (engine camera.ts: centripetal Catmull-Rom + monotone
// time, handheld / drone micro-drift) anchored on SPOKEN WORDS of any line (W / L below), so the same choreography
// fits the estimated timeline and the Whisper-aligned voice. Inside a scene the acting changes per beat (engine
// emote.ts: emotion, pose, hand-held prop every ~1.5-3 s, blink + squash-and-stretch on each switch), drawn by
// engine perform.ts as articulated living CharacterRig characters (rig.ts): real walk cycles from the distance walked,
// facing from movement / the talk partner, lip-sync from the voice envelope, blinks, gaze, joint-held props (static
// AI sheets only when project.json opts in with "static_cast_sheets": true).
//   1 s1_street_arrival  night street: top-down crane over the arriving パトカー -> eye level, cuffs, the "?" tease
//     s1_commute         day street, NOV 1: drone drop into a tracking shot of the man among commuters
//   2 s2_apartment       mid-air -> corridor -> through the 305号室 door behind her -> orbit of the argument ->
//                        ECU swoop onto the kitchen knife -> the threat -> the slashed jacket
//   3 s3_arrest_pullout  officer comes in, handcuffs, 在留カード ECU on "visa", drone pull-out through the window
//                        to the glowing night skyline
//   5 s5_twist           NOV 16: corridor of 福岡地方検察庁 -> through the 検事室 door -> the red 不起訴 stamp ECU
//   4 s4_interro         取調室: top-down crane, orbit, his statement (s4_flashback: the knife "joke"), the shrug
//     s5_review          prosecutor reviews the evidence -> ECU of the 不起訴 notice
//   6 s6_street          night street, commuters, the パトカー rolls in, an arrest (speed lines)
//     s6_closing         the man calms down (x10) -> window pull-out to the skyline, drifting through the CTA
// Positions are SET-LOCAL metres (sets.ts ORIGIN is added by world.ts). Japanese text lives only on sets.ts signs.
import { LightName } from "../../../engines/cartoon_3d_short/src/engine/lights";
import { FPS, clamp01, smooth, Stage, CamInfo, Who } from "../../../engines/cartoon_3d_short/src/engine/cast";
import { Timeline, wordTime } from "../../../engines/cartoon_3d_short/src/engine/timeline";
import { INK } from "../../../engines/cartoon_3d_short/src/engine/toon";
import { rig, chain, Key, Cam, topDownCrane, doorwayFlythrough, smoothOrbit, windowDronePullout, Drift } from "../../../engines/cartoon_3d_short/src/engine/camera";
import { Beat } from "../../../engines/cartoon_3d_short/src/engine/emote";
import { perform, PerformOpts } from "../../../engines/cartoon_3d_short/src/engine/perform";
import { L_MAN, L_GF, L_COP, L_PROS } from "./castlooks";
import { SetName, V3 } from "./sets";
import { SignName, SIGNS, signTex } from "./signs";

export type { Cam };

// ---------------- context of one frame inside one shot ----------------
export type LineT = { a: number; s: number; e: number; n: number };
export type Ctx = {
  tl: Timeline; f: number; t: number;
  /** shot frames [a, b) and seconds */ a: number; b: number; ta: number; tb: number;
  line: number;
  /** line span start (s, = sfx "at" origin: speech onset - 0.12) and speech onset / end of the shot's first line */ la: number; ls: number; le: number;
  /** onset (s) of the first word of the shot's line starting with sub (nth match) */ w: (sub: string, nth?: number) => number;
  /** onset (s) of a word of ANY line (scenes span several lines) */ W: (li: number, sub: string, nth?: number) => number;
  /** line li: span start a, speech onset s / end e, next line's span start n (or the video end) */ L: (li: number) => LineT;
  drop: number; end: number;
};
export const makeCtx = (tl: Timeline, id: number, f: number): Ctx => {
  const s = tl.shots[id];
  const L = (li: number): LineT => {
    const l = tl.lines[Math.max(0, Math.min(tl.lines.length - 1, li))], nx = tl.lines[li + 1];
    return { a: li <= 0 ? 0 : Math.max(0, l.t0 - 0.12), s: l.t0, e: l.t1, n: nx ? Math.max(0, nx.t0 - 0.12) : tl.duration };
  };
  const l0 = L(s.line);
  const W = (li: number, sub: string, nth = 0) => wordTime(tl, li, sub, nth);
  return {
    tl, f, t: f / FPS, a: s.a, b: s.b, ta: s.a / FPS, tb: s.b / FPS, line: s.line, la: l0.a, ls: l0.s, le: l0.e,
    w: (sub, nth = 0) => W(s.line, sub, nth), W, L,
    drop: tl.drop_time ?? W(10, "नचलाउने"), end: tl.duration,
  };
};

// ---------------- props the world poses per shot ----------------
export type Props = {
  /** the patrol car (street): set-local ground centre, yaw (0 = heading +z), light bar on */ car?: { x: number; z: number; yaw?: number; on: boolean };
  /** apartment door 0 closed .. 1 open (outward) */ door?: number;
  /** 検事室 door 0 closed .. 1 open (inward) */ prosDoor?: number;
  /** the kitchen knife: 0 in its block .. 1 pulled out of frame (then hidden: it is in his hand) */ knife?: number;
  /** 在留カード on the low table (default shown) */ card?: boolean;
  /** prosecutor's desk: stamp height above the paper (m; null = hidden), its slide off the paper (m, +x); 不起訴 imprint 0 / 1 */
  stamp?: number | null; stampX?: number; stampZ?: number; mark?: number;
};

// ---------------- cast (sheet = file names looked up in public/cast, first hit wins) ----------------
export const MAN: Who = { i: 1, okey: "man", sheet: ["man"], look: L_MAN, scale: 1.05, o: { jacket: "#36507a", pants: "#2c3140", boots: "#2a2220", hat: "hair", hair: "#141012", skin: "#b07a52", glasses: true, moustache: "#1a1210", zip: "#a9bbd6", tie: "#7a1f2b" } };
export const GF: Who = { i: 2, okey: "gf", sheet: ["girlfriend", "gf", "woman"], look: L_GF, scale: 0.98, o: { jacket: "#b5463c", pants: "#3a3550", boots: "#3a2a22", hat: "longhair", hair: "#1a1414", skin: "#c48a62", bindi: true } };
export const COP: Who = { i: 3, okey: "cop", sheet: ["officer", "police", "cop"], look: L_COP, scale: 1.07, o: { jacket: "#22304f", pants: "#1d2740", boots: INK, hat: "police", cap: "#1d2a48", skin: "#f0caa4", badge: "#e8c45a", belt: "#15151a" } };
export const PROS: Who = { i: 5, okey: "pros", sheet: ["prosecutor", "pros"], look: L_PROS, scale: 1.04, o: { jacket: "#2b2f3a", pants: "#2b2f3a", boots: INK, hat: "hair", hair: "#3a3a40", skin: "#ecc7a0", tie: "#7a1f2b", glasses: true, build: "stout" } };
export const CAST = { MAN, GF, COP, PROS };

/** a timed walk: [t, x, z] waypoints, eased per leg; before / after it the walker stands at the ends. Also returns the
 *  velocity (m/s) and the distance walked so far (m): the rig's legs cycle on the distance, so feet never slide */
export type Way = [number, number, number];
export const walkAt = (t: number, ws: Way[]) => {
  let dist = 0;
  if (t <= ws[0][0]) return { x: ws[0][1], z: ws[0][2], moving: false, vx: 0, vz: 0, dist: 0 };
  for (let i = 0; i + 1 < ws.length; i++) {
    const [t0, x0, z0] = ws[i], [t1, x1, z1] = ws[i + 1], seg = Math.hypot(x1 - x0, z1 - z0);
    if (t < t1) {
      const T = Math.max(1e-3, t1 - t0), q = (t - t0) / T, u = smooth(q), du = (6 * q * (1 - q)) / T;
      return { x: x0 + (x1 - x0) * u, z: z0 + (z1 - z0) * u, moving: seg * du > 0.05, vx: (x1 - x0) * du, vz: (z1 - z0) * du, dist: dist + seg * u };
    }
    dist += seg;
  }
  const l = ws[ws.length - 1];
  return { x: l[1], z: l[2], moving: false, vx: 0, vz: 0, dist };
};
/** where a walker is at t, as [x, z] (a talk partner to face) */
const xz = (t: number, ws: Way[]): [number, number] => { const p = walkAt(t, ws); return [p.x, p.z]; };
/** someone acting along a walk: the rig walks (facing the way it moves) while moving, acts per beat when standing */
const actor = (c: Ctx, cam: CamInfo, out: Stage, who: Who, y: number, ws: Way[], beats: Beat[], o: PerformOpts = {}) => {
  const p = walkAt(c.t, ws);
  return perform(c, cam, out, who, p.x, y, p.z, beats, { ...o, vel: p.moving ? [p.vx, p.vz] : undefined, dist: p.dist });
};
const at = (x: number, z: number): Way[] => [[0, x, z]];

/** a screen-facing effect card made from a sign canvas, popping in over 6 frames from time t0 */
const card = (c: Ctx, out: Stage, name: SignName, x: number, y: number, z: number, w: number, t0: number) => {
  if (c.t < t0) return;
  const u = clamp01((c.t - t0) * FPS / 6), pop = u < 1 ? 0.6 + 0.55 * Math.sin(u * Math.PI * 0.75) : 1 + 0.03 * Math.sin((c.t - t0) * 5);
  const s = SIGNS[name], ww = w * pop;
  out.fx.push({ key: "card|" + name, cw: s.w, ch: s.h, draw: (p) => p.g.drawImage(signTex(name).image as CanvasImageSource, 0, 0), x, y: y + 0.04 * Math.sin((c.t - t0) * 3), z, w: ww, h: (ww * s.h) / s.w });
};

/** the 不起訴 stamp: on the desk by the files -> picked up (a hand's width, beside the paper) -> wind-up over the
 *  document -> SLAM on the drop (the 0.35 s dead silence + boom) -> pressed -> lifted aside to show the red imprint */
const stampPath = (c: Ctx) => {
  const t = c.t, d = c.drop, A = wordTime(c.tl, 10, "अचम्मको");
  const up = ramp(t, A - 0.2, A + 0.4), over = ramp(t, d - 0.32, d - 0.12), off = ramp(t, d + 0.4, d + 0.8);
  let lift = 0.07 * up;
  if (t >= d - 0.32 && t < d - 0.12) lift = 0.07 + 0.05 * over;
  else if (t >= d - 0.12 && t < d) lift = 0.12 * (1 - ((t - (d - 0.12)) / 0.12) ** 2);
  else if (t >= d && t < d + 0.4) lift = 0;
  else if (t >= d + 0.4) lift = 0.06 * off;
  const x = STAMP_REST[0] + (DOC[0] - STAMP_REST[0]) * over + (STAMP_REST[0] - DOC[0]) * off * (t >= d ? 1 : 0);
  const z = STAMP_REST[2] + (DOC[2] + 0.02 - STAMP_REST[2]) * over + (STAMP_REST[2] - DOC[2] - 0.02) * off * (t >= d ? 1 : 0);
  return { stamp: lift, stampX: x, stampZ: z };
};

// ---------------- shot definitions ----------------
export type ShotDef = {
  set: SetName; light: LightName; label: string;
  cam: (c: Ctx) => Cam;
  cast?: (c: Ctx, cam: CamInfo, out: Stage) => void;
  props?: (c: Ctx) => Props;
  /** lens blur strength (cInf): 0 on wides / skyline, 8-14 on close and medium framings */ dof?: number | ((c: Ctx) => number);
  /** focus point (set-local); default = the camera's look point */ focus?: (c: Ctx) => V3;
  /** impact kicks (s): a 7-frame sign-flipping camera shake */ kicks?: (c: Ctx) => number[];
  /** fog override [near, far] (m): the skyline pull-outs see 600+ m of city */ fog?: [number, number];
};
/** a scene camera: keys built from the frame's word times, then the rig (spline + drift) */
const R = (keys: (c: Ctx) => Key[], d: Drift = {}) => (c: Ctx) => rig(keys(c), c.t, d);
const ramp = (t: number, t0: number, t1: number) => smooth((t - t0) / Math.max(1e-3, t1 - t0));
/** ease-out arrival along z (cubic): a car braking to its mark */
const arrive = (t: number, t0: number, t1: number, z0: number, z1: number) => { const u = clamp01((t - t0) / Math.max(1e-3, t1 - t0)); return z0 + (z1 - z0) * (1 - (1 - u) ** 3); };

// ---- street marks: the car keeps left heading +z (toward the lens) and parks at x 2.3; the road is x in [-4, 4] ----
const CAR_X = 2.3, CAR_Z = -9.5, SW = 0.141;
// ---- apartment marks ----
const A_MAN: V3 = [-0.45, 0, 0.15], A_GF: V3 = [0.45, 0, 0.32], A_COUNTER: V3 = [-1.0, 0, 1.5], A_GF_BACK: V3 = [0.62, 0, -0.05];
const KNIFE: V3 = [-1.25, 1.2, 2.075], CARD: V3 = [0.05, 0.364, -1.32], WIN: V3 = [0.45, 1.45, -3.6];
// ---- interrogation: the man seated at the table end, the officer standing behind the table with his notebook ----
const I_MAN: V3 = [-1.0, 0, 0.05], I_COP: V3 = [0.2, 0, -1.0], I_SEAT = 0.48;
// ---- prosecutor's office: seated close behind the desk (seat 0.46); the decision document on HIS side of the desk, so
// the stamp in his (3D) hand reaches it; the stamp rests by the pad on his left until he picks it up ----
const P_PROS: V3 = [0, 0, -1.32], P_SEAT = 0.46, DOC: V3 = [0, 0.785, -0.9], STAMP_REST: V3 = [0.34, 0.79, -0.98];

const D_IN: Drift = { pos: 0.012, look: 0.008, roll: 0.003 };      // handheld, interiors
const D_AIR: Drift = { pos: 0.05, look: 0.03, roll: 0.004, speed: 0.6 }; // drone, exteriors

export const SHOTS: Record<string, ShotDef> = {
  // ================= 1. night street: パトカー arrival (L0) =================
  s1_street_arrival: {
    set: "street", light: "night", label: "1 Night street: crane over the arriving パトカー",
    cam: R((c) => {
      const P = c.W(0, "पक्राउ"), Q = c.W(0, "तर"), E = c.L(1).a;
      return chain(
        topDownCrane({ t0: 0, t1: P, center: [2.6, 0, -8.0], high: 11, back: 6.5, yaw: 0.6, eye: [-1.1, 1.6, -1.3], settle: [1.0, 1.35, -5.8], fov: 50 }),
        [{ t: Q, pos: [-0.25, 1.55, -2.9], look: [0.95, 1.5, -5.6], fov: 38 },
          { t: E + 0.3, pos: [0.15, 1.62, -3.7], look: [0.95, 1.6, -5.6], fov: 34, roll: 0.03 }],
      );
    }, D_AIR),
    dof: (c) => 10 * ramp(c.t, c.W(0, "पक्राउ") - 0.9, c.W(0, "पक्राउ") - 0.2),
    props: (c) => ({ car: { x: CAR_X, z: arrive(c.t, 0, Math.min(3.0, c.W(0, "पक्राउ") - 0.3), -48, CAR_Z), on: true } }),
    cast: (c, cam, out) => {
      const P = c.W(0, "पक्राउ"), Q = c.W(0, "तर");
      const M: [number, number] = [0.9, -5.6], K: [number, number] = [1.7, -5.95];
      actor(c, cam, out, COP, 0, at(...K), [{ t: 0, emo: "neutral", prop: "handcuffs" }, { t: P, emo: "angry", prop: "reach", to: 0.85, talk: true }], { faceTo: M });
      actor(c, cam, out, MAN, 0, at(...M), [
        { t: 0, emo: "angry" }, { t: P, emo: "shocked", prop: "cuffs" }, { t: Q, emo: "pleading", prop: "cuffs", look: 0.4 },
        { t: c.W(0, "सोच्नै"), emo: "thinking", prop: "cuffs", look: 0.4 },
      ], { faceTo: K });
    },
    kicks: (c) => [c.W(0, "पक्राउ")],
  },
  s1_commute: {
    set: "street", light: "day", label: "1 Day street NOV 1: drone drop into the commute",
    cam: (c) => {
      const a = c.L(1).a, E = c.L(2).a, z = (t: number) => -24 + 1.15 * (t - a);
      const k = (t: number, p: V3, l: V3, fov = 42): Key => ({ t, pos: [5.1 + p[0], p[1], z(t) + p[2]], look: [5.1 + l[0], l[1], z(t) + l[2]], fov });
      return rig([
        k(a, [-4.5, 7.2, 9.5], [0, 1.0, 0], 46), k(a + 0.42 * (E - a), [-2.6, 2.3, 4.6], [0, 1.25, 0], 42),
        k(c.W(1, "फुकुओकामा"), [-1.5, 1.65, 3.1], [0, 1.35, 0], 40), k(E + 0.3, [-0.95, 1.55, 2.25], [0.1, 1.45, 0], 36),
      ], c.t, D_AIR);
    },
    dof: (c) => 9 * ramp(c.t, c.W(1, "फुकुओकामा") - 0.6, c.W(1, "फुकुओकामा")),
    focus: (c) => [5.1, 1.4, -24 + 1.15 * (c.t - c.L(1).a)],
    cast: (c, cam, out) => {
      const a = c.L(1).a, z = -24 + 1.15 * (c.t - a);
      perform(c, cam, out, MAN, 5.1, SW, z, [{ t: a, emo: "neutral", prop: "bag" }, { t: c.W(1, "३२"), emo: "smug", prop: "bag" }, { t: c.W(1, "कम्पनीमा"), emo: "laugh", prop: "bag" }],
        { mode: "walk", vel: [0, 1.15], dist: 1.15 * (c.t - a) });
    },
  },

  // ================= 2. the apartment: doorway fly-through, the argument, the knife (L2-L6) =================
  s2_apartment: {
    set: "apt", light: "interior", label: "2 Apartment: through the 305 door, argument orbit, knife ECU",
    cam: R((c) => {
      const L2 = c.L(2), L5 = c.L(5), L6 = c.L(6), kt = c.W(5, "छुरी") + 0.2, n6 = L6.n;
      const kd: V3 = [0.5, 0.28, -0.82];
      const near = (k: number): V3 => [KNIFE[0] + kd[0] * 0.36 * k, KNIFE[1] + kd[1] * 0.36 * k, KNIFE[2] + kd[2] * 0.36 * k];
      return chain(
        doorwayFlythrough({ t0: L2.a, t1: L2.e + 0.15, door: [0.95, 1.55, 3.34], dir: [0, -1], target: [0.0, 1.3, 0.25], approach: 4.0, fov: 44, endPos: [0.72, 1.52, 2.25] }),
        smoothOrbit({ t0: c.L(3).a + 0.25, t1: L5.a - 0.05, center: [0, 1.3, 0.22], r: 2.1, r1: 1.6, a0: 0.3, a1: -0.72, h: 1.55, h1: 1.45, look: [0, 1.3, 0.22], fov: 42 }),
        [
          { t: kt - 0.3, pos: near(1), look: KNIFE, fov: 34 },
          { t: kt + 0.2, pos: near(0.85), look: [KNIFE[0], KNIFE[1] + 0.06, KNIFE[2]], fov: 33 },
          { t: kt + 1.0, pos: [0.95, 1.5, 2.55], look: [-0.1, 1.25, 0.6], fov: 40 },
          { t: c.W(5, "नराम्रो") + 0.2, pos: [0.85, 1.45, 1.75], look: [0.45, 1.3, -0.05], fov: 40 },
          { t: L6.s + 0.12, pos: [0.0, 1.4, 0.75], look: [A_GF_BACK[0], 1.15, A_GF_BACK[2]], fov: 36, roll: -0.03 },
          { t: c.W(6, "धन्य"), pos: [0.3, 1.5, -1.7], look: [A_GF_BACK[0], 1.3, A_GF_BACK[2]], fov: 44 },
          { t: n6 + 0.3, pos: [0.5, 1.62, -3.0], look: [0.0, 1.2, 0.6], fov: 52 },
        ],
      );
    }, D_IN),
    dof: (c) => 8 + 6 * (1 - ramp(Math.abs(c.t - c.W(5, "छुरी") - 0.2), 0.3, 0.7)),
    props: (c) => {
      const kt = c.W(5, "छुरी") + 0.2;
      return { door: ramp(c.t, c.L(2).a + 0.05, c.L(2).a + 0.55), knife: ramp(c.t, kt, kt + 0.3) };
    },
    cast: (c, cam, out) => {
      const L2 = c.L(2), L3 = c.L(3), L4 = c.L(4), L5 = c.L(5), L6 = c.L(6), D = L2.e + 0.15 - L2.a;
      const kt = c.W(5, "छुरी") + 0.2, J = c.W(4, "ज्याकेट"), G = c.W(3, "झगडा"), N = c.W(5, "नराम्रो"), Dh = c.W(6, "धन्य");
      // she walks in through the door (her back / 3-4 to the following lens), then the two face each other
      const manW: Way[] = [[L5.a, ...pick(A_MAN)], [L5.a + 0.5, ...pick(A_COUNTER)]];
      const gfW: Way[] = [
        [L2.a + 0.12 * D, 0.95, 3.3], [L2.a + 0.3 * D, 0.9, 2.2], [L2.a + 0.5 * D, 0.75, 1.0], [L2.a + D, A_GF[0], A_GF[2]],
        [L5.a + 0.1, A_GF[0], A_GF[2]], [L5.a + 0.7, A_GF_BACK[0], A_GF_BACK[2]],
      ];
      const mP = xz(c.t, manW), gP = xz(c.t, gfW);
      actor(c, cam, out, MAN, 0, manW, [
        { t: 0, emo: "neutral" }, { t: L2.s + 1.3, emo: "laugh", wave: true }, { t: L3.s, emo: "talk", talk: true },
        { t: G, emo: "angry", prop: "point", talk: true }, { t: L4.s + 0.9, emo: "angry", prop: "point", talk: true, headTilt: -0.05 },
        { t: J, emo: "angry", prop: "reach", ease: 0.25 }, { t: L5.a, emo: "angry" },
        { t: kt + 0.3, emo: "angry", prop: "knife", ease: 0.3 }, { t: N, emo: "angry", prop: "knife", talk: true, headTilt: 0.06 },
        { t: L6.s + 0.3, emo: "shocked", prop: "knife", to: 0.4 }, { t: Dh + 0.6, emo: "pleading", prop: "knife", to: 0 },
      ], { faceTo: c.t < L2.a + D ? undefined : gP, gazeAt: [gP[0], 1.45, gP[1]] });
      actor(c, cam, out, GF, 0, gfW, [
        { t: 0, emo: "laugh" }, { t: L3.s, emo: "neutral" }, { t: G, emo: "angry", talk: true },
        { t: L4.s + 0.9, emo: "angry", talk: true }, { t: J, emo: "shocked", prop: "chest" },
        { t: N, emo: "cry", prop: "chest" }, { t: L6.s, emo: "shocked", prop: "chest" }, { t: Dh, emo: "cry", prop: "chest" },
      ], { faceTo: mP, slash: ramp(c.t, L6.s + 0.15, L6.s + 0.35) });
    },
    kicks: (c) => [c.W(4, "ज्याकेट") + 0.1, c.W(5, "छुरी") + 0.25, c.L(6).s + 0.2],
  },

  // ================= 3. the arrest, the visa, the window pull-out to the skyline (L7-L9) =================
  s3_arrest_pullout: {
    set: "apt", light: "interior", label: "3 Arrest, 在留カード ECU, window drone pull-out", fog: [45, 720],
    cam: R((c) => {
      const L7 = c.L(7), L8 = c.L(8), L9 = c.L(9), P = c.W(7, "पक्राउ"), V = c.W(8, "भिसा");
      const t0 = Math.max(V + 1.2, L9.a), up: V3 = [CARD[0], CARD[1] + 0.27, CARD[2] + 0.17];
      return chain(
        [
          { t: L7.a, pos: [-0.2, 1.55, -1.3], look: [0.9, 1.4, 3.0], fov: 44 },
          { t: P, pos: [1.15, 1.55, -1.55], look: [-0.1, 1.25, 0.95], fov: 42 },
          { t: L8.s, pos: [0.95, 1.5, -1.25], look: [-0.15, 1.2, 0.85], fov: 40 },
          { t: V - 0.1, pos: up, look: CARD, fov: 34 },
          { t: V + 0.7, pos: [up[0], up[1] - 0.05, up[2] - 0.04], look: CARD, fov: 32 },
        ],
        windowDronePullout({ t0, t1: L9.n + 0.4, win: WIN, out: [0, -1], inside: 2.0, far: 30, rise: 12, lookIn: [-0.45, 1.2, 0.95] }),
      );
    }, D_IN),
    dof: (c) => {
      const V = c.W(8, "भिसा"), t0 = Math.max(V + 1.2, c.L(9).a);
      return (8 + 6 * (1 - ramp(Math.abs(c.t - V - 0.3), 0.4, 0.8))) * (1 - ramp(c.t, t0 + 0.6, t0 + 1.4));
    },
    // the card lies face up for the ECU (text toward +z); from the window side it would read upside down: it is
    // pocketed as evidence before the pull-out
    props: (c) => ({ door: ramp(c.t, c.L(7).a + 0.15, c.L(7).a + 0.7), knife: 1, card: c.t < c.W(8, "भिसा") + 1.0 }),
    cast: (c, cam, out) => {
      const L7 = c.L(7), L8 = c.L(8), L9 = c.L(9), P = c.W(7, "पक्राउ"), V = c.W(8, "भिसा");
      const copW: Way[] = [[L7.a + 0.45, 0.95, 4.0], [L7.s + 1.3, 0.75, 1.5], [P - 0.1, 0.25, 1.05]], kP = xz(c.t, copW), M: [number, number] = [-0.55, 1.0];
      actor(c, cam, out, COP, 0, copW, [
        { t: 0, emo: "angry", prop: "handcuffs" }, { t: P, emo: "neutral", prop: "reach", to: 0.85 }, { t: L8.s, emo: "thinking", prop: "notebook" },
        { t: L9.s, emo: "neutral", prop: "notebook" },
      ], { faceTo: M });
      actor(c, cam, out, MAN, 0, at(...M), [
        { t: 0, emo: "shocked" }, { t: L7.s + 1.0, emo: "pleading", look: 0.3 }, { t: P, emo: "cry", prop: "cuffs" },
        { t: L8.s, emo: "shocked", prop: "cuffs" }, { t: V, emo: "cry", prop: "cuffs", headTilt: 0.08 }, { t: L9.s, emo: "cry", prop: "cuffs", headTilt: 0.1 },
      ], { faceTo: kP });
      actor(c, cam, out, GF, 0, at(1.05, -0.65), [
        { t: 0, emo: "cry", prop: "chest" }, { t: P, emo: "pleading", prop: "chest" }, { t: L8.s + 1.0, emo: "thinking" }, { t: L9.s, emo: "cry" },
      ], { faceTo: M, slash: 1 });
    },
    kicks: (c) => [c.W(7, "पक्राउ"), c.W(8, "भिसा")],
  },

  // ================= 5. the twist: 福岡地方検察庁, the 検事室 door, the 不起訴 stamp (L10) =================
  s5_twist: {
    set: "prosInt", light: "office", label: "5 NOV 16: through the 検事室 door, 不起訴 stamp ECU",
    cam: R((c) => {
      const L10 = c.L(10), N = c.W(10, "November"), A = c.W(10, "अचम्मको"), d = c.drop, n = L10.n;
      return chain([
        { t: L10.a, pos: [-5.4, 1.75, 4.85], look: [-3.3, 2.05, 3.12], fov: 44 },
        { t: N + 0.9, pos: [-0.95, 1.62, 4.55], look: [-0.9, 1.5, 2.0], fov: 44 },
        { t: Math.max(N + 1.6, A - 0.2), pos: [-0.85, 1.55, 2.4], look: [-0.2, 1.1, -1.2], fov: 44 },
        { t: Math.max(N + 2.3, A + 0.8), pos: [-0.2, 1.45, 1.0], look: [0, 1.1, -1.4], fov: 40 },
        { t: d - 0.35, pos: [0.05, 1.25, DOC[2] + 0.5], look: [DOC[0], 0.8, DOC[2]], fov: 36 },
        { t: d + 0.45, pos: [0.03, 1.12, DOC[2] + 0.4], look: [DOC[0], 0.79, DOC[2]], fov: 34 },
        { t: n + 0.4, pos: [0.4, 1.42, 0.6], look: [0, 0.95, -0.9], fov: 40 },
      ]);
    }, D_IN),
    dof: (c) => 4 + 7 * ramp(c.t, c.W(10, "अचम्मको") - 0.8, c.W(10, "अचम्मको")),
    props: (c) => ({ prosDoor: ramp(c.t, c.L(10).a + 0.25, c.L(10).a + 1.0), ...stampPath(c), mark: c.t >= c.drop ? 1 : 0 }),
    cast: (c, cam, out) => {
      const A = c.W(10, "अचम्मको"), d = c.drop, hold = c.t >= A - 0.2;
      // the stamp is IN his left hand: a real 3D arm from his shoulder to the 3D stamp's handle (Stage.links), so it
      // rests on the desk, rises a hand's width beside the paper (never in front of his face) and slams onto it
      const r = perform(c, cam, out, PROS, ...P_PROS, [
        { t: 0, emo: "thinking", prop: "file" }, { t: A - 0.2, emo: "neutral" }, { t: d - 0.8, emo: "angry", talk: false }, { t: d + 0.4, emo: "smug" },
      ], { mode: "sit", seat: P_SEAT, shadow: false, faceTo: [DOC[0], DOC[2] + 0.6], gazeAt: DOC, arm3d: hold ? "L" : undefined });
      if (hold && r.place && r.joints) {
        const sp = stampPath(c);
        (out.links ??= []).push({ place: r.place, from: r.joints.shoulders.L, to: [sp.stampX, 0.79 + (sp.stamp ?? 0) + 0.23, sp.stampZ], sleeve: L_PROS.top, cuff: L_PROS.inner ?? "#ffffff", skin: L_PROS.skin });
      }
    },
    kicks: (c) => [c.drop],
  },

  // ================= 4. the police station: crane, orbit, his statement, the shrug (L11-L14) =================
  s4_interro: {
    set: "interro", light: "cold", label: "4 取調室: top-down crane, orbit, the statement",
    cam: R((c) => {
      const L11 = c.L(11), L12 = c.L(12), L13 = c.L(13), L14 = c.L(14);
      return chain(
        topDownCrane({ t0: L11.a, t1: L12.a + 0.4, center: [-0.45, 0, -0.45], high: 6.5, yaw: 0.4, eye: [0.85, 1.6, 2.1], settle: [-0.55, 1.15, -0.4], fov: 46 }),
        smoothOrbit({ t0: L12.a + 1.0, t1: L13.s + 0.4, center: [-0.55, 1.15, -0.35], r: 2.45, r1: 1.9, a0: 0.45, a1: -0.05, h: 1.6, h1: 1.45, fov: 42 }),
        [
          { t: c.W(13, "छुरी") - 0.1, pos: [-0.35, 1.35, 1.15], look: [-1.0, 1.2, 0.05], fov: 38 },
          { t: c.W(13, "मजाकमा"), pos: [0.25, 1.4, 0.95], look: [-0.4, 1.25, -0.4], fov: 40 },
          { t: L14.s, pos: [0.15, 1.45, 1.3], look: [-0.95, 1.15, 0.05], fov: 40 },
          { t: c.W(14, "झगडा"), pos: [-0.2, 1.3, 1.0], look: [-1.0, 1.15, 0.05], fov: 36 },
          { t: L14.n + 0.4, pos: [0.6, 1.9, 1.9], look: [-0.6, 1.0, -0.3], fov: 44 },
        ],
      );
    }, D_IN),
    dof: (c) => 10 * ramp(c.t, c.L(12).a - 0.4, c.L(12).a + 0.4),
    cast: (c, cam, out) => {
      const L11 = c.L(11), L12 = c.L(12), L13 = c.L(13), L14 = c.L(14), K = c.W(11, "के"), J = c.W(13, "मजाकमा");
      perform(c, cam, out, MAN, ...I_MAN, [
        { t: 0, emo: "thinking" }, { t: K, emo: "shocked" }, { t: c.W(11, "यही"), emo: "thinking", look: 0.3 },
        { t: L12.s, emo: "pleading" }, { t: L13.s, emo: "talk" }, { t: c.W(13, "छुरी"), emo: "smug" }, { t: J, emo: "laugh" },
        { t: L14.s, emo: "smug" }, { t: c.W(14, "झगडा"), emo: "pleading" },
      ], { mode: "sit", seat: I_SEAT, ownLines: [13], shadow: false, faceTo: [I_COP[0], I_COP[2]] });
      perform(c, cam, out, COP, ...I_COP, [
        { t: 0, emo: "neutral", prop: "notebook" }, { t: K, emo: "thinking", prop: "notebook" }, { t: L12.s, emo: "neutral", prop: "notebook" },
        { t: L13.s + 1.0, emo: "thinking", prop: "notebook" }, { t: J, emo: "shocked", prop: "notebook" }, { t: L14.s + 0.8, emo: "angry", prop: "notebook" },
      ], { faceTo: [I_MAN[0], I_MAN[2]] });
      if (c.t < L11.n) card(c, out, "question", -0.55, 2.3, 0.0, 0.34, K);
    },
  },
  s4_flashback: {
    set: "apt", light: "interior", label: "4 Flashback: the knife 'joke'",
    cam: R((c) => {
      const a = c.W(13, "छुरी") - 0.3, b = c.W(13, "भनेको") + 0.4;
      return [
        { t: a, pos: [0.7, 0.8, -0.3], look: [-1.0, 1.35, 1.5], fov: 40, roll: 0.06 },
        { t: b, pos: [0.38, 1.1, 0.4], look: [-0.9, 1.4, 1.5], fov: 36, roll: 0.03 },
      ];
    }, D_IN),
    dof: 8,
    props: () => ({ knife: 1, door: 0 }),
    cast: (c, cam, out) => {
      const a = c.W(13, "छुरी");
      perform(c, cam, out, MAN, ...A_COUNTER, [{ t: 0, emo: "laugh", prop: "knife", to: 0.75 }, { t: a + 0.9, emo: "smug", prop: "knife", to: 0.75, talk: true }], { faceTo: [-0.3, 2.0] });
      perform(c, cam, out, GF, -0.3, 0, 2.0, [{ t: 0, emo: "angry" }, { t: a + 0.7, emo: "shocked", prop: "chest" }], { faceTo: [A_COUNTER[0], A_COUNTER[2]] });
    },
  },

  // ================= 5b. the decision on the evidence (L15) =================
  s5_review: {
    set: "prosInt", light: "office", label: "5 Prosecutor reviews the evidence -> 不起訴 notice ECU",
    cam: R((c) => {
      const L15 = c.L(15), M = c.W(15, "मुद्दा");
      return chain(
        smoothOrbit({ t0: L15.a, t1: M - 0.45, center: [0, 1.0, -1.1], r: 2.3, r1: 1.9, a0: 0.75, a1: -0.25, h: 1.65, h1: 1.5, fov: 42 }),
        [
          { t: M + 0.2, pos: [0.0, 1.2, DOC[2] + 0.37], look: [DOC[0], DOC[1], DOC[2] - 0.03], fov: 34 },
          { t: M + 1.4, pos: [0.0, 1.1, DOC[2] + 0.29], look: [DOC[0], DOC[1], DOC[2] - 0.02], fov: 32 },
          { t: L15.n + 0.4, pos: [0.25, 1.35, DOC[2] + 0.6], look: [0, 0.85, DOC[2] - 0.18], fov: 36 },
        ],
      );
    }, D_IN),
    dof: 10,
    props: () => ({ stamp: 0, stampX: STAMP_REST[0], stampZ: STAMP_REST[2], mark: 1, prosDoor: 0 }),
    cast: (c, cam, out) => {
      const L15 = c.L(15);
      perform(c, cam, out, PROS, ...P_PROS, [
        { t: 0, emo: "thinking", prop: "file" }, { t: c.W(15, "अवस्था"), emo: "neutral", prop: "notebook" },
        { t: c.W(15, "प्रमाण"), emo: "thinking", prop: "file" }, { t: c.W(15, "मुद्दा"), emo: "neutral" }, { t: L15.e - 0.4, emo: "smug" },
      ], { mode: "sit", seat: P_SEAT, shadow: false });
    },
  },

  // ================= 6. night street again: commuters, the car, an arrest (L16) =================
  s6_street: {
    set: "street", light: "night", label: "6 Night street: crowd, パトカー, arrest (speed lines)",
    cam: R((c) => {
      const L16 = c.L(16), S = c.W(16, "पक्राउ") - 0.5;
      return [
        { t: L16.a, pos: [-1.8, 6.5, 16], look: [0, 1.5, -25], fov: 46 },
        { t: c.W(16, "मजाक"), pos: [-1.0, 3.2, 4.0], look: [1.2, 1.2, -16], fov: 44 },
        { t: S, pos: [-0.6, 1.75, -1.8], look: [1.3, 1.25, -8.4], fov: 40 },
        { t: L16.n + 0.4, pos: [-0.2, 1.62, -4.4], look: [0.8, 1.4, -8.2], fov: 36 },
      ];
    }, D_AIR),
    dof: (c) => 9 * ramp(c.t, c.W(16, "पक्राउ") - 1.1, c.W(16, "पक्राउ") - 0.4),
    props: (c) => ({ car: { x: CAR_X, z: arrive(c.t, c.L(16).a, c.W(16, "पक्राउ") - 0.5, -80, CAR_Z), on: true } }),
    cast: (c, cam, out) => {
      const S = c.W(16, "पक्राउ") - 0.5, J = c.W(16, "मजाक");
      const copW: Way[] = [[S, 1.25, -9.3], [S + 0.6, 0.95, -8.55]];
      perform(c, cam, out, MAN, 0.25, 0, -8.0, [
        { t: 0, emo: "neutral", prop: "phone" }, { t: c.W(16, "केस"), emo: "talk", prop: "phone", talk: true }, { t: J, emo: "laugh", prop: "knife", to: 0.7 },
        { t: S + 0.3, emo: "shocked", prop: "cuffs" }, { t: S + 1.6, emo: "cry", prop: "cuffs" },
      ], { faceTo: c.t >= S ? xz(c.t, copW) : undefined, facing: 1 });
      if (c.t >= S) actor(c, cam, out, COP, 0, copW, [{ t: S, emo: "angry", prop: "handcuffs" }, { t: S + 0.9, emo: "neutral", prop: "reach", to: 0.85 }], { faceTo: [0.25, -8.0] });
    },
    kicks: (c) => [c.W(16, "पक्राउ")],
  },

  // ================= 6b. the lesson, the window pull-out, the skyline through the CTA (L17-L19 + tail) =================
  s6_closing: {
    set: "apt", light: "interior", label: "6 Think x10 -> window pull-out to the skyline (CTA)", fog: [45, 780],
    cam: R((c) => {
      const L17 = c.L(17), L18 = c.L(18), L19 = c.L(19), T = c.W(17, "दश"), end = c.end;
      const t1 = Math.min(end - 1.2, L19.s + 2.0), polar = (r: number, a: number, y: number): V3 => [WIN[0] + r * Math.sin(a), y, WIN[2] + r * Math.cos(a)];
      return chain(
        [
          { t: L17.a, pos: [0.95, 1.55, 1.9], look: [-0.05, 0.85, -0.55], fov: 42 },
          { t: T, pos: [0.55, 1.15, 0.55], look: [-0.05, 0.85, -0.55], fov: 38 },
          { t: L18.a - 0.1, pos: [1.0, 1.35, -1.0], look: [-0.05, 0.9, -0.55], fov: 40 },
        ],
        windowDronePullout({ t0: L18.a + 0.5, t1, win: WIN, out: [0, -1], inside: 2.0, far: 34, rise: 14, lookIn: [-0.05, 0.95, -0.4] }),
        [
          { t: (t1 + end) / 2 + 0.3, pos: polar(44, Math.PI - 0.16, WIN[1] + 19), look: [WIN[0], WIN[1] + 4.2, WIN[2]], fov: 52 },
          { t: end + 0.5, pos: polar(54, Math.PI - 0.36, WIN[1] + 24), look: [WIN[0], WIN[1] + 5.0, WIN[2]], fov: 52 },
        ],
      );
    }, D_IN),
    dof: (c) => 8 * (1 - ramp(c.t, c.L(18).a + 1.0, c.L(18).a + 2.0)),
    props: () => ({ knife: 0, door: 0, card: false }),
    cast: (c, cam, out) => {
      const L18 = c.L(18), L19 = c.L(19), T = c.W(17, "दश");
      perform(c, cam, out, MAN, -0.05, 0, -0.55, [
        { t: 0, emo: "angry" }, { t: c.W(17, "हातमा"), emo: "pleading" }, { t: T, emo: "thinking" }, { t: c.W(17, "सोच्नुहोस्"), emo: "smug" },
        { t: L18.s, emo: "thinking", look: 0.3 }, { t: c.W(18, "Comment"), emo: "talk", talk: true }, { t: L19.s, emo: "laugh", wave: true },
      ], { mode: "sit", seat: 0.12, facing: 0, shadow: false });
      if (c.t < L18.a) card(c, out, "ten", 0.5, 1.62, -0.9, 0.38, T);
    },
  },
};
export type ShotKey = keyof typeof SHOTS;

/** V3 -> [x, z] for walk waypoints */
function pick(p: V3): [number, number] { return [p[0], p[2]]; }