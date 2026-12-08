// Every shot of the Fukuoka short, by key. project.json lists, per voice line, which keys play and on which spoken
// word each one cuts in; pipeline.py turns that into frames (cut = word onset - 2 f) and this file says what each
// key looks like: set, light, camera (pure function of the frame), cast, set props, depth of field and kicks.
// Camera grammar (upstream motion.md): every hold pushes in (dolly toward the look point), big reframes are cuts on
// a word, impacts get a 7-frame sign-flipping kick, rolls of 3-5 degrees on tense beats, DOF on CU / MS, none on wides.
// Positions are SET-LOCAL metres (sets.ts ORIGIN is added by world.ts). Japanese text lives only on sets.ts signs.
import { LightName } from "../../../engines/cartoon_3d_short/src/engine/lights";
import { person, blob, lidAt, LEAD, FPS, clamp01, smooth, viewOf, Stage, CamInfo, Who, FrontOpts, Expr } from "../../../engines/cartoon_3d_short/src/engine/cast";
import { Timeline, wordTime } from "../../../engines/cartoon_3d_short/src/engine/timeline";
import { INK } from "../../../engines/cartoon_3d_short/src/engine/toon";
import { SetName, V3 } from "./sets";
import { SignName, SIGNS, signTex } from "./signs";

// ---------------- context of one frame inside one shot ----------------
export type Ctx = {
  tl: Timeline; f: number; t: number;
  /** shot frames [a, b) and seconds */ a: number; b: number; ta: number; tb: number;
  line: number;
  /** line span start (s, = sfx "at" origin: speech onset - 0.12) and speech onset / end */ la: number; ls: number; le: number;
  /** onset (s) of the first word of this line starting with sub (nth match) */ w: (sub: string, nth?: number) => number;
  drop: number;
};
export const makeCtx = (tl: Timeline, id: number, f: number): Ctx => {
  const s = tl.shots[id], L = tl.lines[s.line];
  const ls = L ? L.t0 : 0, le = L ? L.t1 : tl.duration;
  return {
    tl, f, t: f / FPS, a: s.a, b: s.b, ta: s.a / FPS, tb: s.b / FPS, line: s.line,
    la: s.line === 0 ? 0 : Math.max(0, ls - 0.12), ls, le,
    w: (sub, nth = 0) => wordTime(tl, s.line, sub, nth), drop: tl.drop_time ?? 1e9,
  };
};

// ---------------- camera ----------------
export type Cam = { pos: V3; look: V3; fov: number; roll: number };
type CamFn = (c: Ctx) => Cam;
const glide = (u: number) => { const x = clamp01(u); return x * x * x * (x * (6 * x - 15) + 10); };
/** push-in factor since f0 (rate per frame), with a punch (rate prate for n frames, 8 f soft edges) from frame fp */
const pk = (f: number, f0: number, rate: number, fp = -1, prate = 0.006, n = 30) => {
  const x = Math.max(0, f - f0);
  let s = rate * x;
  if (fp >= 0 && prate > rate) for (let i = 0; i < Math.min(f - fp, n); i++) s += (prate - rate) * Math.max(0, Math.min(1, (i + 0.5) / 8, (n - i - 0.5) / 8));
  return Math.exp(-s);
};
const dollyC = (pos: V3, look: V3, k: number, fov = 40, roll = 0): Cam =>
  ({ pos: [look[0] + (pos[0] - look[0]) * k, look[1] + (pos[1] - look[1]) * k, look[2] + (pos[2] - look[2]) * k], look, fov, roll });
const zoomC = (pos: V3, look: V3, fov: number, k: number, roll = 0): Cam =>
  ({ pos, look, fov: (360 / Math.PI) * Math.atan(Math.tan((fov * Math.PI) / 360) * k), roll });
type HoldOpt = { fov?: number; roll?: number; rate?: number; punch?: (c: Ctx) => number; prate?: number; zoom?: boolean };
/** a framing that pushes in from the shot's first frame (optionally punching in harder from a word) */
const hold = (pos: V3, look: V3, o: HoldOpt = {}): CamFn => (c) => {
  const k = pk(c.f, c.a, o.rate ?? 0.0022, o.punch ? Math.round(o.punch(c) * FPS) : -1, o.prate ?? 0.006);
  return o.zoom ? zoomC(pos, look, o.fov ?? 40, k, o.roll ?? 0) : dollyC(pos, look, k, o.fov ?? 40, o.roll ?? 0);
};
const lerpCam = (A: Cam, B: Cam, u: number): Cam => ({
  pos: A.pos.map((v, i) => v + (B.pos[i] - v) * u) as V3, look: A.look.map((v, i) => v + (B.look[i] - v) * u) as V3,
  fov: A.fov + (B.fov - A.fov) * u, roll: A.roll + (B.roll - A.roll) * u,
});
/** a symmetric smootherstep glide from framing A to B, centred on time tm(c), dur frames long */
const glideTo = (A: CamFn, B: CamFn, tm: (c: Ctx) => number, dur = 24): CamFn => (c) =>
  lerpCam(A(c), B(c), glide((c.f - (tm(c) * FPS - dur / 2)) / dur));
// ---------------- props the world poses per shot ----------------
export type Props = {
  /** the patrol car (street): set-local position, yaw, light bar on */ car?: { x: number; z: number; yaw?: number; on: boolean };
  /** apartment door 0 closed .. 1 open */ door?: number;
  /** stage: gavel angle 0 struck .. 1 raised; card crack 0..1; red glow 0..1 */ gavel?: number; crack?: number; glow?: number;
  /** prosecutor's desk: stamp height above the paper (m; null = hidden); 不起訴 imprint 0..1 */ stamp?: number | null; mark?: number;
};

// ---------------- cast ----------------
export const MAN: Who = { i: 1, okey: "man", o: { jacket: "#36507a", pants: "#2c3140", boots: "#2a2220", hat: "hair", hair: "#141012", skin: "#b07a52", glasses: true, moustache: "#1a1210", zip: "#a9bbd6" } };
export const GF: Who = { i: 2, okey: "gf", o: { jacket: "#b5463c", pants: "#3a3550", boots: "#3a2a22", hat: "longhair", hair: "#1a1414", skin: "#c48a62", bindi: true } };
export const COP: Who = { i: 3, okey: "cop", o: { jacket: "#22304f", pants: "#1d2740", boots: INK, hat: "police", cap: "#1d2a48", skin: "#f0caa4", badge: "#e8c45a", belt: "#15151a" } };
export const DET: Who = { i: 4, okey: "det", o: { jacket: "#4a4f5c", pants: "#2c2f38", boots: "#2a2220", hat: "hair", hair: "#2a2220", skin: "#efc9a2", tie: "#3a5a8a" } };
export const PROS: Who = { i: 5, okey: "pros", o: { jacket: "#2b2f3a", pants: "#2b2f3a", boots: INK, hat: "hair", hair: "#3a3a40", skin: "#ecc7a0", tie: "#7a1f2b", glasses: true, build: "stout" } };
const EXTRA: Who[] = [
  { i: 6, okey: "x6", o: { jacket: "#e8a13a", pants: "#3b4a6a", boots: "#f1ede4", hat: "hair", hair: "#2a1d18", skin: "#f2cfae" } },
  { i: 7, okey: "x7", o: { jacket: "#5d8f6a", pants: "#2f2f38", boots: "#3a2a22", hat: "longhair", hair: "#3a2418", skin: "#f5d4b5" } },
  { i: 8, okey: "x8", o: { jacket: "#e9e4d8", pants: "#4a4f5c", boots: INK, hat: "hair", hair: "#111", skin: "#eec8a4", tie: "#2a3f8f" } },
];

const FRONT = { side: false, mirror: false };
/** a standing / sitting front-view character with blinks and a contact shadow */
const put = (c: Ctx, cam: CamInfo, out: Stage, who: Who, x: number, y: number, z: number, fo: FrontOpts, swaps: number[] = [], shadow = true) => {
  out.places.push(person(cam, who, x, y, z, FRONT, { mode: "stand", ...fo, blink: lidAt(c.t, who.i, swaps) }));
  if (shadow) blob(cam, out, x, y, z);
};
/** someone walking along (dx, dz) at 1.1 m/s: side or front view picked from the camera */
const walker = (c: Ctx, cam: CamInfo, out: Stage, who: Who, x: number, y: number, z: number, dx: number, dz: number, fo: FrontOpts = {}) => {
  const v = viewOf(cam, x, z, dx, dz), phase = c.t * 1.0 + who.i * 0.37;
  out.places.push(person(cam, who, x, y, z, v, { mode: "stroll", phase, ...fo, blink: lidAt(c.t, who.i) }, { mode: "march", phase, stride: 0.8 * Math.max(0.3, v.fs), expr: fo.expr }));
  blob(cam, out, x, y, z);
};
/** expression timeline: base, then each [time, expr] from its time (changes land LEAD before the word) */
const ex = (c: Ctx, base: Expr, steps: [number, Expr][]): [Expr, number[]] => {
  let e = base;
  for (const [t, x] of steps) if (c.t >= t - LEAD) e = x;
  return [e, steps.map((s) => s[0])];
};
/** mouth flaps while this line's words are spoken (for the man's quoted line) */
const talking = (c: Ctx, base: Expr = "neutral"): Expr => {
  const on = c.tl.words.some((w) => w.s === c.line && c.t >= w.t0 && c.t < w.t1 - 0.04);
  return on && Math.floor(c.f / 3) % 2 === 0 ? "talk" : base;
};
/** a screen-facing effect card made from a sign canvas, popping in over 6 frames from time t0 */
const card = (c: Ctx, out: Stage, name: SignName, x: number, y: number, z: number, w: number, t0: number) => {
  if (c.t < t0) return;
  const u = clamp01((c.t - t0) * FPS / 6), pop = u < 1 ? 0.6 + 0.55 * Math.sin(u * Math.PI * 0.75) : 1 + 0.03 * Math.sin((c.t - t0) * 5);
  const s = SIGNS[name], ww = w * pop;
  out.fx.push({ key: "card|" + name, cw: s.w, ch: s.h, draw: (p) => p.g.drawImage(signTex(name).image as CanvasImageSource, 0, 0), x, y: y + 0.04 * Math.sin((c.t - t0) * 3), z, w: ww, h: (ww * s.h) / s.w });
};

// ---------------- shot definitions ----------------
export type ShotDef = {
  set: SetName; light: LightName; label: string;
  cam: CamFn;
  cast?: (c: Ctx, cam: CamInfo, out: Stage) => void;
  props?: (c: Ctx) => Props;
  /** lens blur strength (cInf): 0 on wides, 10-16 on CU / MS */ dof?: number;
  /** focus point (set-local); default = the camera's look point */ focus?: (c: Ctx) => V3;
  /** impact kicks (s) */ kicks?: (c: Ctx) => number[];
};

// street layout: road x in [-4, 4] (y 0), sidewalks |x| > 4 (y 0.141); the car parks on the left lane
const CAR_PARK = { x: -2.6, z: -9.5, on: true };
const SW = 0.141;
// apartment marks
const A_MAN: V3 = [-0.45, 0, 0.15], A_GF: V3 = [0.45, 0, 0.32], A_COUNTER: V3 = [-1.0, 0, 1.5], A_GF_BACK: V3 = [0.75, 0, -0.35];
// interrogation: the man seated at the table end (chair x = -1.0, seat 0.45), the detective standing behind the table
// (a 9:16 frame cannot hold two people at opposite table ends)
const I_MAN: V3 = [-1.0, 0.42, 0.05], I_DET: V3 = [0.05, 0, -1.05];
// prosecutor's office: seated behind the desk
const P_PROS: V3 = [0, 0.42, -1.55];

const arrest = (c: Ctx, cam: CamInfo, out: Stage, sad: Expr, swapAt: number[] = []) => {
  put(c, cam, out, COP, -1.75, 0, -4.95, { expr: "determined", prop: ["reach", 0.85], facing: 1 }, swapAt);
  put(c, cam, out, MAN, -0.95, 0, -4.6, { expr: sad, prop: "cuffs", facing: -1, headTilt: 0.06 }, swapAt);
};

export const SHOTS: Record<string, ShotDef> = {
  // ===== L0 hook: night street, パトカー, the arrest =====
  hook_street_wide: {
    set: "street", light: "night", label: "Night street + パトカー (hook)",
    cam: hold([3.4, 3.0, 7.0], [-1.3, 1.5, -6.0], { fov: 44, rate: 0.003 }),
    props: () => ({ car: CAR_PARK }),
    cast: (c, cam, out) => { arrest(c, cam, out, "scared"); walker(c, cam, out, EXTRA[2], 5.4, SW, -16 + 1.1 * (c.t - c.ta), 0, 1); },
  },
  hook_cuffs_cu: {
    set: "street", light: "night", label: "Cuffs CU (पक्राउ)", dof: 14,
    cam: hold([0.35, 1.5, -2.3], [-0.95, 1.3, -4.6], { fov: 36, roll: -0.06, rate: 0.0035 }),
    props: () => ({ car: CAR_PARK }),
    cast: (c, cam, out) => arrest(c, cam, out, "sad"),
    kicks: (c) => [c.ta + 0.07],
  },
  hook_question: {
    set: "street", light: "night", label: "Twist tease ? (तर)", dof: 12,
    cam: hold([1.2, 1.15, -2.3], [-0.75, 1.75, -4.6], { fov: 40, roll: 0.06, rate: 0.003 }),
    props: () => ({ car: CAR_PARK }),
    cast: (c, cam, out) => {
      const [e, sw] = ex(c, "shock", [[c.w("सोच्नै"), "worried"]]);
      put(c, cam, out, MAN, -0.95, 0, -4.6, { expr: e, prop: "cuffs", facing: 1, look: 0.4 }, sw);
      card(c, out, "question", -0.35, 2.12, -4.45, 0.36, c.ta + 0.12);
    },
  },
  // ===== L1 day street, November 1 =====
  day_nov1_banner: {
    set: "street", light: "day", label: "Day street NOV 1 banner",
    cam: glideTo(hold([1.0, 1.5, 9.0], [5.2, 4.4, -4.0], { fov: 42 }), hold([1.4, 1.6, 8.0], [4.6, 2.6, -6.0], { fov: 42 }), (c) => c.ta + 1.0, 36),
    cast: (c, cam, out) => {
      const dt = c.t - c.ta;
      walker(c, cam, out, EXTRA[0], -5.3, SW, -8 + 1.1 * dt, 0, 1);
      walker(c, cam, out, EXTRA[1], -5.6, SW, 5 - 1.0 * dt, 0, -1);
      walker(c, cam, out, MAN, 5.3, SW, -11 + 1.2 * dt, 0, 1, { prop: "bag", expr: "neutral" });
    },
  },
  day_man_walk: {
    set: "street", light: "day", label: "Man walks to work (फुकुओकामा)", dof: 10,
    cam: (c) => { const z = -6 + 1.2 * (c.t - c.ta); return dollyC([4.55, 1.55, z + 4.0], [5.3, 1.3, z], pk(c.f, c.a, 0.0015), 38, 0); },
    focus: (c) => [5.3, 1.4, -6 + 1.2 * (c.t - c.ta)],
    cast: (c, cam, out) => {
      const dt = c.t - c.ta;
      walker(c, cam, out, MAN, 5.3, SW, -6 + 1.2 * dt, 0, 1, { prop: "bag", expr: dt > 1.2 ? "smile_closed" : "neutral" });
      walker(c, cam, out, EXTRA[2], 5.9, SW, -14 + 0.9 * dt, 0, 1);
    },
  },
  // ===== L2-L6 apartment =====
  apt_door_arrive: {
    set: "apt", light: "interior", label: "1K apartment: she arrives",
    cam: hold([-0.9, 1.5, -2.6], [0.55, 1.2, 2.0], { fov: 42, rate: 0.0025 }),
    props: (c) => ({ door: smooth((c.t - c.la - 0.6) / 0.6) }),
    cast: (c, cam, out) => {
      const u = smooth((c.t - c.la - 1.2) / 1.6), gz = 3.0 - 0.95 * u, gx = 1.0 - 0.25 * u;
      if (c.t > c.la + 0.8) put(c, cam, out, GF, gx, 0, gz, { expr: "smile", mode: u > 0 && u < 1 ? "stroll" : "stand", phase: c.t, facing: 0 });
      put(c, cam, out, MAN, -0.45, 0, 0.6, { expr: c.t > c.la + 1.0 ? "smile" : "neutral", wave: c.t > c.la + 1.0 ? Math.sin(c.t * 9) : undefined, facing: 1 });
    },
  },
  apt_argue_wide: {
    set: "apt", light: "interior", label: "Apartment argument (wide)",
    cam: hold([0.15, 1.5, 2.85], [0, 1.25, -0.3], { fov: 42, rate: 0.0022 }),
    cast: (c, cam, out) => {
      const [e, sw] = ex(c, "talk", [[c.w("झगडा"), "angry"]]);
      put(c, cam, out, MAN, ...A_MAN, { expr: e, facing: 1, prop: c.t > c.w("झगडा") ? ["point", 1] : null }, sw);
      put(c, cam, out, GF, ...A_GF, { expr: e === "talk" ? "neutral" : "angry", facing: -1 }, sw);
    },
  },
  apt_argue_ots: {
    set: "apt", light: "interior", label: "Argument OTS (झगडा)", dof: 14,
    cam: hold([0.45, 1.55, 2.05], [A_MAN[0], 1.42, A_MAN[2]], { fov: 38, roll: 0.04, rate: 0.003 }),
    focus: () => [A_MAN[0], 1.5, A_MAN[2]],
    cast: (c, cam, out) => {
      put(c, cam, out, MAN, ...A_MAN, { expr: Math.floor(c.f / 4) % 3 ? "yell" : "angry", facing: 1, prop: ["point", 1] });
    },
  },
  apt_escalate: {
    set: "apt", light: "interior", label: "Escalation two-shot", dof: 10,
    cam: hold([0.05, 1.45, 3.05], [0, 1.35, 0.2], { fov: 40, roll: 0.05, rate: 0.0035 }),
    cast: (c, cam, out) => {
      put(c, cam, out, MAN, -0.38, 0, 0.18, { expr: "yell", facing: 1, prop: ["point", 1] });
      put(c, cam, out, GF, 0.38, 0, 0.3, { expr: Math.floor(c.f / 5) % 2 ? "yell" : "angry", facing: -1 });
    },
  },
  apt_grab: {
    set: "apt", light: "interior", label: "He grabs her jacket (ज्याकेट)", dof: 14,
    cam: hold([0.0, 1.38, 2.45], [0, 1.25, 0.25], { fov: 38, roll: -0.05, rate: 0.004 }),
    cast: (c, cam, out) => {
      const k = smooth((c.t - c.ta) / 0.25);
      put(c, cam, out, MAN, -0.36, 0, 0.18, { expr: "angry", facing: 1, prop: ["reach", k] });
      put(c, cam, out, GF, 0.34, 0, 0.3, { expr: k > 0.6 ? "scared" : "angry", facing: -1, prop: "chest" }, [c.ta + 0.15]);
    },
    kicks: (c) => [c.ta + 0.25],
  },
  apt_knife_low: {
    set: "apt", light: "interior", label: "Kitchen knife (low angle)", dof: 8,
    cam: hold([0.75, 0.6, -0.55], [A_COUNTER[0], 1.35, A_COUNTER[2]], { fov: 40, roll: -0.07, rate: 0.003 }),
    cast: (c, cam, out) => {
      const k = smooth((c.t - c.ta - 0.15) / 0.45);
      put(c, cam, out, MAN, ...A_COUNTER, { expr: "angry", facing: 1, prop: ["knife", k] });
    },
    kicks: (c) => [c.ta + 0.5],
  },
  apt_gf_scared: {
    set: "apt", light: "interior", label: "She is threatened (नराम्रो)", dof: 14,
    cam: hold([-0.25, 1.52, 1.0], [A_GF_BACK[0], 1.45, A_GF_BACK[2]], { fov: 36, roll: 0.05, rate: 0.004 }),
    cast: (c, cam, out) => put(c, cam, out, GF, ...A_GF_BACK, { expr: "scared", facing: -1, prop: "chest" }),
  },
  apt_slash_cu: {
    set: "apt", light: "interior", label: "Knife only cuts the jacket", dof: 14,
    cam: hold([0.4, 1.25, 1.45], [A_GF_BACK[0], 1.12, A_GF_BACK[2]], { fov: 36, rate: 0.003 }),
    cast: (c, cam, out) => put(c, cam, out, GF, ...A_GF_BACK, { expr: "scared", facing: -1, prop: "chest", slash: smooth((c.t - c.ta - 0.12) / 0.2) }),
    kicks: (c) => [c.ta + 0.2],
  },
  apt_relief: {
    set: "apt", light: "interior", label: "No injury (धन्य)", dof: 10,
    cam: hold([1.15, 1.5, -2.9], [0.0, 1.3, 0.9], { fov: 40, rate: 0.002 }),
    focus: () => [A_GF_BACK[0], 1.4, A_GF_BACK[2]],
    cast: (c, cam, out) => {
      put(c, cam, out, GF, ...A_GF_BACK, { expr: "relief", facing: 1, prop: "chest", slash: 1 });
      put(c, cam, out, MAN, ...A_COUNTER, { expr: "shock", facing: -1, prop: ["knife", 0] });
    },
  },
  // ===== L7 police =====
  street_police_arrive: {
    set: "street", light: "night", label: "パトカー arrives",
    cam: hold([2.4, 0.6, -2.0], [-1.6, 1.15, -14.0], { fov: 40, rate: 0.002 }),
    props: (c) => ({ car: { x: CAR_PARK.x, z: CAR_PARK.z - 30 * (1 - smooth((c.t - c.ta) / 2.2)) ** 1.0, on: true } }),
  },
  street_arrest: {
    set: "street", light: "night", label: "Arrest at the car (पक्राउ)", dof: 10,
    cam: hold([1.3, 1.6, -1.6], [-1.4, 1.3, -6.0], { fov: 38, roll: -0.04, rate: 0.0025 }),
    props: () => ({ car: CAR_PARK }),
    cast: (c, cam, out) => arrest(c, cam, out, "sad"),
  },
  // ===== L8-L9 verdict stage =====
  stage_gavel: {
    set: "stage", light: "stage", label: "Spotlight: gavel", dof: 12,
    cam: hold([3.3, 1.5, 2.5], [1.7, 1.1, 0.65], { fov: 36, rate: 0.003 }),
    props: (c) => { const ti = c.la + 1.45, k = c.t < ti - 0.17 ? 1 : c.t < ti ? (ti - c.t) / 0.17 : Math.min(0.12, (c.t - ti) * 0.6); return { gavel: k, crack: 0, glow: 0 }; },
    kicks: (c) => [c.la + 1.45],
  },
  stage_card: {
    set: "stage", light: "stage", label: "在留カード cracks (भिसा)", dof: 10,
    cam: hold([0, 1.45, 1.55], [0, 1.45, -1.62], { fov: 38, rate: 0.0025, punch: (c) => c.ta, prate: 0.006 }),
    props: (c) => { const k = smooth((c.t - c.ta - 0.1) / 0.45); return { gavel: 0, crack: k, glow: k * (0.75 + 0.25 * Math.sin(c.t * 7)) }; },
    kicks: (c) => [c.ta + 0.2],
  },
  stage_man_alone: {
    set: "stage", light: "stage", label: "Alone in the spotlight",
    cam: hold([0, 4.6, 7.4], [0, 0.9, 0], { fov: 40, rate: 0.0018 }),
    props: () => ({ gavel: 0, crack: 1, glow: 0.6 }),
    cast: (c, cam, out) => put(c, cam, out, MAN, 0, 0.28, 0.2, { expr: "sad", headTilt: 0.08 }),
  },
  // ===== L10 prosecutors office, the 不起訴 twist =====
  pros_ext: {
    set: "prosExt", light: "day", label: "福岡地方検察庁 (NOV 16)",
    cam: hold([-0.7, 1.45, 11.0], [0, 3.2, -4.0], { fov: 44, rate: 0.0025 }),
  },
  pros_decide: {
    set: "prosInt", light: "office", label: "Prosecutor decides (अचम्मको)", dof: 10,
    cam: hold([0.35, 1.45, 1.35], [0, 1.15, -1.2], { fov: 38, roll: 0.03, rate: 0.003 }),
    props: () => ({ stamp: 0.25, mark: 0 }),
    cast: (c, cam, out) => put(c, cam, out, PROS, ...P_PROS, { expr: "stern", mode: "sit", prop: "file" }, [], false),
  },
  pros_stamp: {
    set: "prosInt", light: "office", label: "不起訴 stamp (drop)", dof: 12,
    cam: hold([0.0, 1.32, -0.18], [0, 0.78, -0.62], { fov: 40, rate: 0.0025 }),
    props: (c) => {
      const td = c.drop, t = c.t;
      const lift = t < td ? 0.32 * (1 - clamp01((t - c.ta) / Math.max(0.05, td - c.ta)) ** 2) : t < td + 0.45 ? 0 : 0.5 * smooth((t - td - 0.45) / 0.35);
      return { stamp: lift, mark: t >= td ? 1 : 0 };
    },
    kicks: (c) => [c.drop],
  },
  // ===== L11 why? =====
  man_question: {
    set: "stage", light: "stage", label: "Why? (?)",
    cam: hold([0.8, 1.6, 2.7], [0, 1.35, 0.2], { fov: 38, rate: 0.0025 }),
    props: () => ({ gavel: 0, crack: 0, glow: 0 }),
    cast: (c, cam, out) => {
      put(c, cam, out, MAN, 0, 0.28, 0.2, { expr: "thinking", facing: -1, look: 0.4 });
      card(c, out, "question", 0.55, 2.35, 0.25, 0.38, c.ls + 0.05);
      card(c, out, "question", -0.5, 2.15, 0.15, 0.3, c.w("के"));
    },
  },
  man_question_cu: {
    set: "stage", light: "stage", label: "Watch till the end (यही)", dof: 14,
    cam: hold([0.25, 1.62, 1.3], [0, 1.55, 0.2], { fov: 34, rate: 0.003, punch: (c) => c.ta, prate: 0.006 }),
    props: () => ({ gavel: 0, crack: 0, glow: 0 }),
    cast: (c, cam, out) => put(c, cam, out, MAN, 0, 0.28, 0.2, { expr: "determined", facing: 0 }),
  },
  // ===== L12-L14 police station interrogation =====
  int_wide: {
    set: "interro", light: "cold", label: "警察署 取調室 (wide)",
    cam: hold([0.0, 1.9, 3.4], [-0.45, 1.0, -0.3], { fov: 48, rate: 0.0022 }),
    cast: (c, cam, out) => {
      put(c, cam, out, MAN, ...I_MAN, { expr: "worried", mode: "sit", facing: 1 }, [], false);
      put(c, cam, out, DET, ...I_DET, { expr: "stern", facing: -1, prop: "notebook" });
    },
  },
  int_man_talk: {
    set: "interro", light: "cold", label: "His statement", dof: 12,
    cam: hold([-0.1, 1.4, 1.45], [I_MAN[0], 1.2, I_MAN[2]], { fov: 38, rate: 0.0025 }),
    cast: (c, cam, out) => put(c, cam, out, MAN, ...I_MAN, { expr: talking(c, "worried"), mode: "sit", facing: 1 }, [], false),
  },
  apt_joke_memory: {
    set: "apt", light: "interior", label: "Memory: knife as a 'joke' (छुरी)", dof: 8,
    cam: hold([0.7, 0.8, -0.5], [A_COUNTER[0], 1.35, A_COUNTER[2]], { fov: 40, roll: 0.05, rate: 0.003 }),
    cast: (c, cam, out) => put(c, cam, out, MAN, ...A_COUNTER, { expr: talking(c, "grin"), facing: 1, prop: ["knife", 0.75] }),
  },
  int_officer_notes: {
    set: "interro", light: "cold", label: "Detective notes (मजाकमा)", dof: 12,
    cam: hold([0.3, 1.6, 1.0], [I_DET[0], 1.42, I_DET[2]], { fov: 38, rate: 0.0025 }),
    cast: (c, cam, out) => put(c, cam, out, DET, ...I_DET, { expr: "thinking", facing: -1, prop: "notebook" }),
  },
  int_man_shrug: {
    set: "interro", light: "cold", label: "'It was a joke' (shrug)", dof: 10,
    cam: hold([0.15, 1.45, 1.9], [I_MAN[0], 1.15, I_MAN[2]], { fov: 40, roll: 0.04, rate: 0.0025 }),
    cast: (c, cam, out) => {
      const [e, sw] = ex(c, "grin", [[c.w("झगडा"), "nervous"]]);
      put(c, cam, out, MAN, ...I_MAN, { expr: e, mode: "sit", facing: 1, prop: "shrug" }, sw, false);
    },
  },
  // ===== L15 decision on the evidence =====
  pros_review: {
    set: "prosInt", light: "office", label: "Prosecutor reviews evidence", dof: 10,
    cam: hold([-0.9, 1.5, 0.95], [0, 1.15, -1.3], { fov: 40, rate: 0.0022 }),
    props: () => ({ stamp: 0.5, mark: 1 }),
    cast: (c, cam, out) => put(c, cam, out, PROS, ...P_PROS, { expr: "thinking", mode: "sit", prop: "file" }, [], false),
  },
  pros_doc_final: {
    set: "prosInt", light: "office", label: "処分通知書 不起訴 (मुद्दा)", dof: 8,
    cam: hold([0.03, 1.2, -0.28], [0, 0.78, -0.62], { fov: 38, rate: 0.003, punch: (c) => c.ta, prate: 0.005 }),
    props: () => ({ stamp: null, mark: 1 }),
  },
  // ===== L16 warning: a "joke" is still a police case =====
  street_night_patrol: {
    set: "street", light: "night", label: "Night patrol",
    cam: hold([2.8, 1.3, -2.0], [-1.5, 1.2, -16.0], { fov: 40, rate: 0.002 }),
    props: (c) => ({ car: { x: -2.0, z: -34 + 3.2 * (c.t - c.ta), on: true } }),
    cast: (c, cam, out) => { walker(c, cam, out, EXTRA[0], 5.4, SW, -20 + 1.0 * (c.t - c.ta), 0, 1); walker(c, cam, out, EXTRA[1], -5.5, SW, -6 - 1.0 * (c.t - c.ta), 0, -1); },
  },
  apt_warning: {
    set: "apt", light: "interior", label: "Even as a joke (मजाक)", dof: 8,
    cam: hold([0.8, 0.65, -0.35], [A_COUNTER[0], 1.35, A_COUNTER[2]], { fov: 38, roll: 0.06, rate: 0.004 }),
    cast: (c, cam, out) => put(c, cam, out, MAN, ...A_COUNTER, { expr: "grin", facing: 1, prop: ["knife", smooth((c.t - c.ta) / 0.4)] }),
    kicks: (c) => [c.la + 1.8],
  },
  street_arrest_again: {
    set: "street", light: "night", label: "...and an arrest (पक्राउ)", dof: 10,
    cam: hold([0.6, 1.55, -1.9], [-1.3, 1.35, -5.6], { fov: 38, roll: 0.05, rate: 0.003 }),
    props: () => ({ car: CAR_PARK }),
    cast: (c, cam, out) => arrest(c, cam, out, "scared"),
  },
  // ===== L17 calm down: think ten times =====
  apt_calm: {
    set: "apt", light: "interior", label: "Think ten times (×10)", dof: 8,
    cam: hold([0.5, 1.2, 1.45], [-0.05, 0.75, -0.55], { fov: 40, rate: 0.0025 }),
    cast: (c, cam, out) => {
      const [e, sw] = ex(c, "worried", [[c.w("दश"), "thinking"]]);
      put(c, cam, out, MAN, -0.05, 0.08, -0.55, { expr: e, mode: "sit", facing: 0 }, sw);
      card(c, out, "ten", 0.4, 1.45, -0.45, 0.5, c.w("दश"));
    },
  },
  // ===== L18 what do you think? =====
  pros_ext_comment: {
    set: "prosExt", light: "day", label: "Your opinion? (Comment)",
    cam: hold([1.9, 1.5, 7.6], [0.5, 2.1, -2.0], { fov: 44, rate: 0.0022 }),
    cast: (c, cam, out) => {
      put(c, cam, out, MAN, 0.8, 0, 0.6, { expr: "thinking", facing: -1, look: 0.3 });
      card(c, out, "comment", 1.35, 2.25, 0.7, 0.7, c.w("Comment"));
    },
  },
  // ===== L19 outro: share / follow =====
  day_outro: {
    set: "street", light: "day", label: "Outro: everyone waves (@Dp Jung)",
    cam: hold([0.0, 1.55, 7.6], [0, 1.25, -0.5], { fov: 40, rate: 0.0016 }),
    cast: (c, cam, out) => {
      const wv = (k: number) => Math.sin(c.t * 8 + k);
      put(c, cam, out, COP, -1.08, 0, -0.1, { expr: "smile", wave: wv(0) });
      put(c, cam, out, MAN, -0.36, 0, 0.15, { expr: "smile", wave: wv(1) });
      put(c, cam, out, GF, 0.36, 0, 0.15, { expr: "smile", wave: wv(2) });
      put(c, cam, out, PROS, 1.08, 0, -0.1, { expr: "smile_closed", wave: wv(3) });
    },
  },
};
export type ShotKey = keyof typeof SHOTS;
