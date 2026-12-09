// CharacterRig: articulated, living Canvas2D characters for the 2.5D world (our own construction, drawn live per
// frame into the pooled billboard cards of cast.ts). One rig draws EVERY person on screen (main cast and the instanced
// background crowd), so ink weight, face shading and proportions are identical everywhere.
//
// The skeleton lives in a small 3D body frame and is projected orthographically onto the card by the body's yaw
// relative to the camera, so one drawing routine gives front, 3/4, profile and back views (and every angle between):
//   X = the character's LEFT (screen right when facing the camera), Y = DOWN (design units, soles at y = 975),
//   Z = FORWARD (the way the character faces).   screen x = 300 + X cos(yaw) + Z sin(yaw),  depth = Z cos - X sin
//   yaw 0 = facing the camera, +90 = profile facing screen right, 180 = back to the camera.
// Legs: 2-segment hip -> knee -> ankle -> shoe chains, the walk cycle driven by the DISTANCE actually travelled (the
// stance foot is planted: it moves back exactly as fast as the body moves forward), knee IK, foot lift, heel-toe pitch,
// counter-swinging arms and a stance-height body bounce; at speed 0 the legs settle into a natural stance, and seated
// characters bend at hip and knee (chair height or cross-legged on the floor).
// Arms: shoulder -> elbow -> wrist 3D two-bone IK toward per-gesture hand targets; every held prop is drawn INSIDE the
// gripping hand (palm behind the prop, fingers wrapped over it); handcuffs lock both wrists together. The joint
// positions are returned (RigOut) so the world can attach real 3D props (a 3D arm holding the 不起訴 stamp).
// Face: spherical feature placement (eyes, brows, nose, mouth, ears, glasses, hairline all turn with the head), big
// white eyes with pupils that track a gaze target, eyelids that blink, heavy tapered wedge brows per emotion (blended
// from the previous emotion), five lip-sync mouth shapes modulated by emotion, tears / sweat drops / anger vein.
// Light: a soft crescent on the side away from the scene's key light on head, hair and clothes, and a thick-thin ink
// silhouette (thick away from the light) over fine inner detail lines.
import { Pen, INK, mul, mix, blobPts, Blob, thickAngle } from "./toon";
import type { Emo } from "./emote";

type P2 = [number, number];
type V3 = [number, number, number];
type C3 = [number, number, number];

export type HairStyle = "messy" | "bob" | "sidepart" | "short" | "long" | "bun" | "crop";
export type TopKind = "zip" | "suit" | "police" | "coat" | "cardigan";
export type Look = {
  name: string; seed: number;
  skin: string; hair: string; hairStyle: HairStyle; brow?: string;
  build?: "adult" | "stout" | "slim";
  glasses?: "round" | "rect" | null; bindi?: boolean;
  top: string; topKind: TopKind; inner?: string; zip?: string; tie?: string; badge?: string; pin?: string; belt?: string;
  gloves?: string; cap?: { color: string; band: string; emblem: string } | null;
  pants: string; shoes: string; sole?: string;
};
export type Mouth = "closed" | "small_o" | "mid_open" | "wide_talk" | "shout";
export const MOUTHS: Mouth[] = ["closed", "small_o", "mid_open", "wide_talk", "shout"];
/** what the hands do: a gesture or a held prop (k = gesture amount 0..1) */
export type Gesture = "rest" | "point" | "reach" | "chest" | "shrug" | "wave" | "cuffs" | "handcuffs" | "knife" | "phone"
  | "card" | "stamp" | "notebook" | "file" | "box" | "bag" | "hammer";
export type RigPose = {
  yaw: number; mode: "stand" | "walk" | "sit";
  /** walk cycle 0..1 (from distance travelled) and its amplitude 0..1 (from speed) */ phase: number; amp: number;
  /** sit: hip height above the floor (design units) */ seat?: number;
  emo: Emo; prev?: Emo; blend?: number; mouth: Mouth; lid: number; gaze: [number, number];
  gesture: Gesture; k: number;
  /** stamp: desk top height in design y (the stamp face lands on it at k 1) */ desk?: number;
  headTilt?: number; lean?: number; fxT?: number; slash?: number; light?: number;
  /** this arm is drawn by the world in 3D (left / right of the character): skip it, still return its shoulder */
  arm3d?: "L" | "R";
};
export type RigOut = { hands: { L: P2; R: P2 }; shoulders: { L: P2; R: P2 }; head: P2; headR: number };

// ---------------- small math ----------------
const rad = (d: number) => (d * Math.PI) / 180;
const clamp = (x: number, a: number, b: number) => Math.max(a, Math.min(b, x));
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const add = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const scl = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const len = (a: V3) => Math.hypot(a[0], a[1], a[2]);
const lerp3 = (a: V3, b: V3, t: number): V3 => [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
const frac = (x: number) => ((x % 1) + 1) % 1;
const ell = (cx: number, cy: number, rx: number, ry: number, rot = 0, n = 36, a0 = 0, a1 = 360): P2[] => {
  const pts: P2[] = [], r = rad(rot);
  for (let i = 0; i <= n; i++) {
    const a = rad(a0 + ((a1 - a0) * i) / n), x = rx * Math.cos(a), y = ry * Math.sin(a);
    pts.push([cx + x * Math.cos(r) - y * Math.sin(r), cy + x * Math.sin(r) + y * Math.cos(r)]);
  }
  return pts;
};
const rrect = (x0: number, y0: number, x1: number, y1: number, r: number, n = 5): P2[] => {
  const pts: P2[] = [];
  for (const [cx, cy, a] of [[x1 - r, y0 + r, -90], [x1 - r, y1 - r, 0], [x0 + r, y1 - r, 90], [x0 + r, y0 + r, 180]])
    for (let i = 0; i <= n; i++) pts.push([cx + r * Math.cos(rad(a + (90 * i) / n)), cy + r * Math.sin(rad(a + (90 * i) / n))]);
  return pts;
};
const rot2 = (pts: P2[], a: number, c: P2): P2[] =>
  pts.map(([x, y]) => [c[0] + (x - c[0]) * Math.cos(a) - (y - c[1]) * Math.sin(a), c[1] + (x - c[0]) * Math.sin(a) + (y - c[1]) * Math.cos(a)]);
/** convex hull (monotone chain) */
const hull = (pts: P2[]): P2[] => {
  const s = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cr = (o: P2, a: P2, b: P2) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lo: P2[] = [], up: P2[] = [];
  for (const q of s) { while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], q) <= 0) lo.pop(); lo.push(q); }
  for (const q of s.reverse()) { while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], q) <= 0) up.pop(); up.push(q); }
  return lo.slice(0, -1).concat(up.slice(0, -1));
};
/** Catmull-Rom subdivision of a closed polygon (smooth silhouettes) */
const smoothClosed = (pts: P2[], n = 4): P2[] => {
  const out: P2[] = [], m = pts.length;
  for (let i = 0; i < m; i++) {
    const p0 = pts[(i + m - 1) % m], p1 = pts[i], p2 = pts[(i + 1) % m], p3 = pts[(i + 2) % m];
    for (let k = 0; k < n; k++) {
      const t = k / n, t2 = t * t, t3 = t2 * t;
      out.push([0, 1].map((j) => 0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3)) as P2);
    }
  }
  return out;
};
/** 3D two-bone IK: elbow / knee toward `pole` (a direction from the root) */
const ik3 = (S: V3, H: V3, l1: number, l2: number, pole: V3): { E: V3; H: V3 } => {
  let d = sub(H, S), L = len(d);
  const maxL = (l1 + l2) * 0.995;
  if (L > maxL) { H = add(S, scl(d, maxL / L)); d = sub(H, S); L = maxL; }
  if (L < 1e-3) return { E: add(S, [0, l1, 0]), H };
  const dir = scl(d, 1 / L), a = (l1 * l1 - l2 * l2 + L * L) / (2 * L), r = Math.sqrt(Math.max(0, l1 * l1 - a * a));
  let n = sub(pole, scl(dir, dot(pole, dir)));
  const nl = len(n);
  n = nl > 1e-4 ? scl(n, 1 / nl) : [0, 1, 0];
  return { E: add(add(S, scl(dir, a)), scl(n, r)), H };
};

// ---------------- palette helpers ----------------
const SH_SKIN: C3 = [0.86, 0.74, 0.78];   // stronger crescent than the old flat cards: heads read as round
const SH_HAIR: C3 = [0.62, 0.6, 0.72];
const SH_CLOTH: C3 = [0.62, 0.62, 0.74];
const MOUTH_IN = "#4a1620", TONGUE = "#e46a76", TEAR = "#8fd3ff", WHITE = "#ffffff";
const darker = (c: string, k: number) => mul(c, [k, k, k]);

// ---------------- body proportions (design units; an adult is ~760 units = 1.64 m before the per-cast scale) ----------------
type Dims = { lt: number; ls: number; hipX: number; shX: number; torso: number; wSh: number; wWaist: number; wHem: number; hD: number; belly: number;
  la: number; lf: number; R: number; B: number; armW: number; legW: number };
const DIMS = (b: Look["build"]): Dims => {
  const d: Dims = { lt: 160, ls: 150, hipX: 30, shX: 60, torso: 205, wSh: 68, wWaist: 58, wHem: 62, hD: 40, belly: 1, la: 100, lf: 92, R: 100, B: 110, armW: 30, legW: 40 };
  if (b === "stout") return { ...d, wSh: 76, wWaist: 74, wHem: 72, hD: 48, belly: 1.3, armW: 33, legW: 44, R: 104 };
  if (b === "slim") return { ...d, shX: 54, wSh: 60, wWaist: 50, wHem: 58, hD: 36, la: 95, lf: 88, armW: 27, legW: 36, R: 96, B: 108 };
  return d;
};

/** projection by yaw (+ the walk / emotion lean about the hips) */
class Proj {
  c: number; s: number; hipY = 660; lean = 0;
  constructor(public yaw: number) { this.c = Math.cos(rad(yaw)); this.s = Math.sin(rad(yaw)); }
  /** apply the forward lean to points above the hips */
  L(v: V3): V3 {
    if (!this.lean || v[1] >= this.hipY) return v;
    const h = this.hipY - v[1];
    return [v[0], this.hipY - h * Math.cos(this.lean), v[2] + h * Math.sin(this.lean)];
  }
  /** + a slight perspective drop for points toward the camera (front-view steps read as steps) */
  p(v: V3): P2 { const w = this.L(v); return [300 + w[0] * this.c + w[2] * this.s, w[1] + 0.1 * (w[2] * this.c - w[0] * this.s) * Math.max(0, this.c)]; }
  d(v: V3) { const w = this.L(v); return w[2] * this.c - w[0] * this.s; }
}

// ---------------- emotion tables ----------------
/** brow offsets (+ = down) [inner, outer] for the screen-left brow and the screen-right brow */
const BROW: Record<Emo, [number, number, number, number]> = {
  neutral: [0, -3, 0, -3], talk: [-3, -5, -3, -5], laugh: [-8, -5, -8, -5], cry: [-15, 7, -15, 7],
  angry: [12, -8, 12, -8], shocked: [-19, -15, -19, -15], thinking: [4, 1, -12, -11], pleading: [-16, 6, -16, 6], smug: [6, 2, 2, -10],
};
/** eyes: upper lid base, lid slant (inner side lower when +), size scale, pupil scale */
const EYE: Record<Emo, { lid: number; slant: number; k: number; pu: number; kind: "open" | "happy" | "squeeze" }> = {
  neutral: { lid: 0.16, slant: 0, k: 1, pu: 1, kind: "open" }, talk: { lid: 0.1, slant: 0, k: 1, pu: 1, kind: "open" },
  laugh: { lid: 0, slant: 0, k: 1, pu: 1, kind: "happy" }, cry: { lid: 0, slant: 0, k: 1, pu: 1, kind: "squeeze" },
  angry: { lid: 0.34, slant: 0.32, k: 0.95, pu: 0.9, kind: "open" }, shocked: { lid: 0, slant: 0, k: 1.2, pu: 0.55, kind: "open" },
  thinking: { lid: 0.26, slant: -0.08, k: 1, pu: 0.95, kind: "open" }, pleading: { lid: 0.02, slant: -0.18, k: 1.08, pu: 1.35, kind: "open" },
  smug: { lid: 0.46, slant: -0.1, k: 0.95, pu: 0.95, kind: "open" },
};
const TEARS = new Set<Emo>(["cry"]), SWEAT = new Set<Emo>(["shocked", "pleading"]), VEIN = new Set<Emo>(["angry"]);

/** hairline height (units from the head centre, - = up) at |theta| = 0, 40, 95, 140, 180 degrees around the head */
const HAIRLINE: Record<HairStyle, number[]> = {
  messy: [-46, -42, -6, 50, 56], bob: [-30, -26, 46, 98, 104], sidepart: [-56, -50, -8, 48, 52], short: [-56, -50, -10, 44, 48],
  long: [-40, -34, 50, 112, 120], bun: [-54, -48, -6, 40, 44], crop: [-62, -56, -16, 36, 40],
};
const hairV = (st: HairStyle, th: number, B: number) => {
  const a = Math.abs(((((th + 180) % 360) + 360) % 360) - 180), K = [0, 40, 95, 140, 180], V = HAIRLINE[st];
  for (let i = 0; i + 1 < K.length; i++) if (a <= K[i + 1]) {
    const u = (a - K[i]) / (K[i + 1] - K[i]), e = u * u * (3 - 2 * u);
    return (V[i] + (V[i + 1] - V[i]) * e) * (B / 110);
  }
  return V[4] * (B / 110);
};

// ---------------- drawing helpers ----------------
/** limb: ink rim + coloured core (pants, sleeves) */
const limb = (p: Pen, pts: P2[], w: number, col: string, rim: number) => {
  const g = p.g; g.lineCap = "round"; g.lineJoin = "round";
  p.path(pts, false); g.strokeStyle = INK; g.lineWidth = w + 2 * rim; g.stroke();
  p.path(pts, false); g.strokeStyle = col; g.lineWidth = w; g.stroke();
};
/** tapered wedge brow: thick inner base -> sharp outer point, gently arched */
const wedge = (p: Pen, a: P2, b: P2, wa: number, arch: number, col: string) => {
  const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, nx = -dy / l, ny = dx / l;
  const sgn = ny > 0 ? -1 : 1; // arch upward on screen
  const m: P2 = [(a[0] + b[0]) / 2 + nx * arch * sgn, (a[1] + b[1]) / 2 + ny * arch * sgn];
  const top: P2[] = [], bot: P2[] = [];
  for (let i = 0; i <= 10; i++) {
    const t = i / 10, s = 1 - t;
    const x = s * s * a[0] + 2 * s * t * m[0] + t * t * b[0], y = s * s * a[1] + 2 * s * t * m[1] + t * t * b[1];
    const w = (wa / 2) * (1 - t) ** 0.8 + 0.6;
    top.push([x + nx * w, y + ny * w]); bot.push([x - nx * w, y - ny * w]);
  }
  p.poly([...top, ...bot.reverse()], col, 0);
};
const drop = (p: Pen, x: number, y: number, r: number, col = TEAR, ol = 2) => {
  const pts: P2[] = [[x, y - 2.2 * r]];
  for (let i = 0; i <= 16; i++) { const a = rad(-30 + (240 * i) / 16); pts.push([x + r * Math.cos(a), y + r * Math.sin(a)]); }
  p.poly(pts, col, ol);
  p.dot(x - 0.35 * r, y - 0.1 * r, 0.28 * r, WHITE);
};

// ---------------- mouth ----------------
const drawMouth = (p: Pen, sh: Mouth, emo: Emo, mx: number, my: number, cs: number, t: number) => {
  const X = (x: number) => mx + x * cs, ol = 3.4;
  const tremble = emo === "cry" ? 1.4 * Math.sin(t * 40) : 0;
  if (sh === "closed") {
    // closed mouth: an emotion-shaped line
    const c: Record<Emo, [number, number, number, number]> = { // [halfW, left corner dy, centre dy, right corner dy]
      neutral: [13, -2, 1, -2], talk: [13, -2, 1, -2], laugh: [19, -9, 4, -9], cry: [14, 6, -3, 6], angry: [14, 5, -2, 5],
      shocked: [7, 0, 0, 0], thinking: [10, 2, 0, -3], pleading: [11, 3, -1, 3], smug: [14, 1, 1, -8],
    };
    const [hw, l, m, r] = c[emo];
    if (emo === "shocked") { p.ell(X(0), my + 2, 6 * cs + 2, 8, MOUTH_IN, ol); return; }
    const pts: P2[] = [];
    for (let i = 0; i <= 12; i++) {
      const u = i / 6 - 1;
      const y = my + (u < 0 ? lerp(m, l, u * u) : lerp(m, r, u * u)) + (emo === "cry" || emo === "pleading" ? 1.6 * Math.sin(i * 1.6 + t * 30) : 0);
      pts.push([X(u * hw), y + tremble * 0.3]);
    }
    p.stroke(pts, 4.2);
    if (emo === "laugh") for (const s of [-1, 1]) p.stroke([[X(s * hw), my - 9], [X(s * (hw + 3)), my - 12]], 2.6);
    return;
  }
  // open shapes: half width, depth, corner lift (+ = up), teeth bands
  let hw = 0, dp = 0, lift = 0, topTeeth = true, botTeeth = false;
  if (sh === "small_o") { hw = 8; dp = 14; } else if (sh === "mid_open") { hw = 15; dp = 16; } else if (sh === "wide_talk") { hw = 19; dp = 24; } else { hw = 23; dp = 34; botTeeth = true; }
  if (emo === "laugh") { hw *= 1.2; dp *= 1.1; lift = 7; }
  else if (emo === "angry") { lift = -5; botTeeth = sh !== "small_o"; hw *= 1.08; }
  else if (emo === "cry") { lift = -7; topTeeth = false; }
  else if (emo === "shocked") { hw *= 0.7; dp *= 1.25; topTeeth = false; }
  else if (emo === "smug") { lift = 3; }
  if (sh === "small_o" || (emo === "shocked" && sh !== "shout")) {
    const o = ell(X(0), my + dp * 0.35, hw * cs + 1, dp * 0.6);
    p.poly(o, MOUTH_IN, 0);
    p.clip(o, () => p.ell(X(0), my + dp * 0.85, hw * 0.8 * cs, dp * 0.35, TONGUE, 0));
    p.poly(o, null, ol);
    return;
  }
  const top: P2[] = [], bot: P2[] = [];
  for (let i = 0; i <= 12; i++) {
    const u = i / 6 - 1, cy = emo === "cry" ? my + 4 - 8 * (1 - u * u) : my - lift * u * u;
    top.push([X(u * hw), cy + tremble]);
  }
  for (let i = 12; i >= 0; i--) {
    const u = i / 6 - 1;
    bot.push([X(u * hw * 0.96), my - lift * u * u + dp * Math.sqrt(Math.max(0, 1 - u * u)) * (emo === "cry" ? 0.75 : 1) + tremble]);
  }
  const shape = [...top, ...bot];
  p.poly(shape, MOUTH_IN, 0);
  p.clip(shape, () => {
    p.ell(X(0), my + dp * 0.95, hw * 0.7 * cs, dp * 0.42, TONGUE, 0);
    if (topTeeth) p.poly([...top, ...top.slice().reverse().map(([x, y]) => [x, y + Math.min(7, dp * 0.3)] as P2)], WHITE, 0);
    if (botTeeth) p.poly(bot.map(([x, y]) => [x, y - 6] as P2).concat(bot.slice().reverse().map(([x, y]) => [x, y + 2] as P2)), WHITE, 0);
  });
  p.poly(shape, null, ol);
};

// ---------------- the rig ----------------
export const drawRig = (p: Pen, L: Look, P: RigPose): RigOut => {
  const D = DIMS(L.build), yaw = P.yaw, pr = new Proj(yaw), c = pr.c, s = pr.s;
  const light = P.light ?? rad(-120), thick = thickAngle(light), ow = 6.5, iw = 2.6, rim = 4.2;
  const amp = P.mode === "walk" ? clamp(P.amp, 0, 1) : 0, ph = P.phase, two = Math.PI * 2, t = P.fxT ?? 0;
  const FOOT = 963, Lleg = D.lt + D.ls;
  const sit = P.mode === "sit", seat = P.seat ?? 230;
  // ---- legs: walk cycle from the travelled distance ----
  const S = 190 * amp, lift = 44 * amp;
  type Leg = { side: number; hip: V3; knee: V3; ank: V3; pitch: number };
  const legs: Leg[] = [];
  let hipY: number;
  if (sit) {
    hipY = 975 - seat;
    for (const side of [1, -1]) {
      const hip: V3 = [side * D.hipX, hipY, 0];
      let knee: V3, ank: V3;
      if (seat < 130) { // cross-legged on the floor
        knee = [side * (D.hipX + 78), hipY - 6, 70]; ank = [-side * 22, hipY + 4, 92];
      } else {
        knee = [side * (D.hipX + 6), hipY - 4, D.lt * 0.96];
        ank = [side * (D.hipX + 8), Math.min(FOOT, knee[1] + D.ls * 0.98), D.lt * 0.96 + 16];
      }
      legs.push({ side, hip, knee, ank, pitch: 0 });
    }
  } else {
    const foot = (off: number) => {
      const cc = frac(ph + off);
      if (cc < 0.5) { const u = cc / 0.5; return { z: S / 2 - S * u, h: 0, st: true, u }; }
      const u = (cc - 0.5) / 0.5;
      return { z: -S / 2 + S * (u - Math.sin(two * u) / two), h: lift * Math.sin(Math.PI * u), st: false, u };
    };
    const fl = foot(0), fr = foot(0.5), stance = fl.st ? fl : fr;
    const hip0 = FOOT - Lleg * 0.975, hipW = FOOT - Math.sqrt(Math.max(1, (Lleg * 0.975) ** 2 - stance.z ** 2));
    hipY = hip0 + (hipW - hip0) * 0.7;
    for (const [side, F] of [[1, fl], [-1, fr]] as const) {
      const hip: V3 = [side * D.hipX, hipY, 0], ank: V3 = [side * D.hipX * (amp ? 0.85 : 1.15), FOOT - F.h, F.z];
      const { E, H } = ik3(hip, ank, D.lt, D.ls, [side * 0.12, 0, 1]);
      const pitch = F.st ? 0 : rad(30 * Math.sin(Math.PI * F.u) * (1 - 1.7 * F.u)) * amp;
      legs.push({ side, hip, knee: E, ank: H, pitch });
    }
  }
  if (sit) for (const g of legs) { const r = ik3(g.hip, g.ank, D.lt, D.ls, [0, -0.2, 1]); if (seat >= 130) g.knee = r.E; }
  pr.hipY = hipY;
  const emoLean: Partial<Record<Emo, number>> = { angry: 5, shocked: -4, pleading: 4, laugh: -2, cry: 3 };
  pr.lean = rad((P.lean ?? 0) + 5 * amp + (emoLean[P.emo] ?? 0));
  const shY = hipY - D.torso, neckY = shY - 16;
  // ---- torso sections [Y, halfW, halfD] ----
  const secs: [number, number, number][] = [
    [shY - 6, D.wSh * 0.8, D.hD * 0.75], [shY + 14, D.wSh, D.hD], [shY + 80, D.wSh * 0.97, D.hD * 1.04],
    [hipY - 22, D.wWaist, D.hD * D.belly], [hipY + 28, D.wHem, D.hD * (0.9 + 0.1 * D.belly)],
  ];
  const secAt = (Y: number): [number, number] => {
    if (Y <= secs[0][0]) return [secs[0][1], secs[0][2]];
    for (let i = 0; i + 1 < secs.length; i++) if (Y <= secs[i + 1][0]) {
      const u = (Y - secs[i][0]) / (secs[i + 1][0] - secs[i][0]);
      return [lerp(secs[i][1], secs[i + 1][1], u), lerp(secs[i][2], secs[i + 1][2], u)];
    }
    return [secs[4][1], secs[4][2]];
  };
  /** a point on the torso's front surface at lateral fraction u (-1 = char right .. 1 = char left) and height Y */
  const front = (u: number, Y: number, out = 0): { q: P2; vis: boolean } => {
    const [w, d] = secAt(Y), v: V3 = [u * w, Y, (d + out) * Math.sqrt(Math.max(0, 1 - u * u))];
    return { q: pr.p(v), vis: pr.d(v) > 0 };
  };
  const right: P2[] = [], leftS: P2[] = [];
  for (const [Y, w, d] of secs) {
    const pw = Math.sqrt((w * c) ** 2 + (d * s) ** 2), ctr = pr.p([0, Y, 0]);
    right.push([ctr[0] + pw, Y]); leftS.push([ctr[0] - pw, Y]);
  }
  const top0 = pr.p([0, shY - 6, 0]), pw0 = right[0][0] - top0[0];
  const torso = smoothClosed([
    ...right, [lerp(right[4][0], leftS[4][0], 0.5), hipY + 33],
    ...leftS.slice().reverse(), [top0[0] - pw0 * 0.55, shY - 16], [top0[0] + pw0 * 0.55, shY - 16],
  ], 4);
  // ---- arms: per-gesture hand targets (3D, body frame) ----
  const g = P.gesture, k = clamp(P.k, 0, 1);
  const SH = (side: number): V3 => [side * D.shX, shY + 10, 0];
  const reach = D.la + D.lf;
  type Arm = { side: number; S: V3; E: V3; H: V3; hand: "open" | "fist" | "point" | "grip" | "flat"; prop?: string };
  const arms: Arm[] = [];
  const swingT = (side: number): V3 => {
    const a = (sit ? 0 : 0.42 * amp * Math.sin(two * (ph + (side > 0 ? 0.5 : 0)))) + 0.05;
    return add(SH(side), [side * 16, reach * 0.9 * Math.cos(a), reach * 0.9 * Math.sin(a) + 6]);
  };
  const lap = (side: number): V3 => [side * 34, hipY - 16, 74];
  const rest = (side: number): V3 => (sit ? lap(side) : swingT(side));
  const R_ = -1, L_ = 1; // character's right / left
  const want: Record<number, { H: V3; pole: V3; hand: Arm["hand"]; prop?: string }> = {
    [R_]: { H: rest(R_), pole: [R_ * 0.5, 0.2, -1], hand: "flat" }, [L_]: { H: rest(L_), pole: [L_ * 0.5, 0.2, -1], hand: "flat" },
  };
  const chestZ = D.hD * 1.1;
  switch (g) {
    case "point": want[R_] = { H: lerp3(rest(R_), add(SH(R_), [R_ * 14, 14, reach * 0.96]), k), pole: [R_, 0.6, -0.4], hand: "point" }; break;
    case "reach": want[R_] = { H: lerp3(rest(R_), add(SH(R_), [R_ * 4, 34, reach * 0.95]), k), pole: [R_, 0.8, -0.2], hand: "open" }; break;
    case "chest": want[R_] = { H: [-10, shY + 62, chestZ + 16], pole: [R_, 1, -0.2], hand: "flat" }; break;
    case "shrug": for (const sd of [R_, L_]) want[sd] = { H: add(SH(sd), [sd * 74, 66, 44]), pole: [sd, 0.6, -0.6], hand: "open" }; break;
    case "wave": want[R_] = { H: add(SH(R_), [R_ * (62 + 16 * Math.sin(t * 9)), -112, 26]), pole: [R_, 0.5, -0.3], hand: "open" }; break;
    case "cuffs": for (const sd of [R_, L_]) want[sd] = { H: [sd * 9, hipY - 30, chestZ + 34], pole: [sd, 0.9, -0.3], hand: "fist", prop: "cuffs" }; break;
    case "handcuffs": want[R_] = { H: lerp3(add(SH(R_), [R_ * 18, reach * 0.88, 16]), add(SH(R_), [R_ * 40, 18, 74]), k), pole: [R_, 0.6, -0.6], hand: "grip", prop: "handcuffs" }; break;
    case "knife": want[R_] = { H: lerp3(add(SH(R_), [R_ * 26, reach * 0.8, 46]), add(SH(R_), [R_ * 48, -34, 52]), k), pole: [R_, 0.6, -0.6], hand: "grip", prop: "knife" }; break;
    case "hammer": want[R_] = { H: lerp3(add(SH(R_), [R_ * 40, -60, 40]), add(SH(R_), [R_ * 30, 90, 110]), k), pole: [R_, 0.6, -0.6], hand: "grip", prop: "hammer" }; break;
    case "phone": want[R_] = { H: lerp3([-8, shY + 66, chestZ + 70], [R_ * (D.R * 0.78), neckY - D.B * 0.42, 6], k), pole: [R_, 0.9, -0.2], hand: "grip", prop: "phone" }; break;
    case "card": want[R_] = { H: add(SH(R_), [R_ * 22, 40 - 40 * k, 120]), pole: [R_, 0.8, -0.3], hand: "grip", prop: "card" }; break;
    case "stamp": {
      const desk = P.desk ?? hipY - 10;
      want[R_] = { H: lerp3(add(SH(R_), [R_ * 72, -46, 50]), [R_ * 30, desk - 40, 96], k), pole: [R_, 0.7, -0.5], hand: "grip", prop: "stamp" };
      break;
    }
    case "notebook": {
      const jig = Math.sin(t * 13) * 4;
      want[L_] = { H: [14, shY + 84, chestZ + 58], pole: [L_, 1, -0.3], hand: "grip", prop: "notebook" };
      want[R_] = { H: [-4 + jig, shY + 74 + 0.5 * jig, chestZ + 70], pole: [R_, 1, -0.3], hand: "grip", prop: "pen" };
      break;
    }
    case "file": for (const sd of [R_, L_]) want[sd] = { H: [sd * 30, shY + 92, chestZ + 50], pole: [sd, 1, -0.3], hand: "grip", prop: sd === R_ ? "file" : undefined }; break;
    case "box": for (const sd of [R_, L_]) want[sd] = { H: [sd * 46, hipY - 40 - 70 * k, chestZ + 50], pole: [sd, 0.8, -0.3], hand: "grip", prop: sd === R_ ? "box" : undefined }; break;
    case "bag": want[L_] = { H: rest(L_), pole: [L_ * 0.5, 0.2, -1], hand: "grip", prop: "bag" }; break;
    default: break;
  }
  for (const sd of [R_, L_]) {
    const w = want[sd], { E, H } = ik3(SH(sd), w.H, D.la, D.lf, w.pole);
    arms.push({ side: sd, S: SH(sd), E, H, hand: w.hand, prop: w.prop });
  }
  // ---- head ----
  const hc: V3 = [0, neckY - D.B + 16, 8], [hx, hy] = pr.p(hc), Rh = D.R * (1 + 0.06 * Math.abs(s)), B = D.B;
  const out: RigOut = {
    hands: { L: pr.p(arms[1].H), R: pr.p(arms[0].H) }, shoulders: { L: pr.p(arms[1].S), R: pr.p(arms[0].S) }, head: [hx, hy], headR: Rh,
  };
  // ================= DRAW =================
  const skin = L.skin, hand = L.gloves ?? skin;
  const legCol = L.pants, farK = 0.8;
  const drawLeg = (lg: Leg, far: boolean) => {
    const col = far ? darker(legCol, farK) : legCol, sh = far ? darker(L.shoes, 0.85) : L.shoes;
    const a = pr.p(lg.hip), b = pr.p(lg.knee), e = pr.p(lg.ank);
    limb(p, [a, b, e], D.legW, col, rim);
    // shoe: hull of a heel-toe box around the ankle, pitched about the ankle
    const pts: P2[] = [], cp = Math.cos(lg.pitch), sp = Math.sin(lg.pitch);
    for (const [zz, yy, ww] of [[-16, 4, 13], [-10, 14, 15], [30, 14, 16], [46, 8, 13], [48, 0, 10], [26, -6, 14], [-6, -10, 13]] as const)
      for (const sx of [-1, 1]) {
        const lz = zz * cp - yy * sp, ly = zz * sp + yy * cp;
        pts.push(pr.p([lg.ank[0] + sx * ww, lg.ank[1] + 2 + ly, lg.ank[2] + lz]));
      }
    const hl = hull(pts);
    p.poly(hl, sh, rim * 0.9);
    if (L.sole) p.clip(hl, () => p.stroke(hl.filter(([, y]) => y > lg.ank[1] + 10), 6, L.sole!));
  };
  const drawArm = (a: Arm, far: boolean) => {
    const col = far ? darker(L.top, farK) : L.top;
    const S2 = pr.p(a.S), E2 = pr.p(a.E), H2 = pr.p(a.H);
    const dx = H2[0] - E2[0], dy = H2[1] - E2[1], dl = Math.hypot(dx, dy) || 1, ux = dx / dl, uy = dy / dl;
    const W2: P2 = [H2[0] - ux * 14, H2[1] - uy * 14];
    limb(p, [S2, E2, W2], D.armW, col, rim);
    // cuff band at the wrist (shirt / glove cuff)
    const cuffCol = L.topKind === "police" && L.gloves ? L.gloves : L.inner ?? darker(col, 0.8);
    p.stroke([[W2[0] - ux * 4, W2[1] - uy * 4], [W2[0] + ux * 2, W2[1] + uy * 2]], D.armW * 0.86, cuffCol);
    drawHandProp(a, H2, [ux, uy], W2, far);
  };
  const drawHandProp = (a: Arm, H2: P2, u: P2, W2: P2, far: boolean) => {
    const hcol = far ? darker(hand, 0.88) : hand, ang = Math.atan2(u[1], u[0]);
    // palm / back of the hand behind the prop
    p.ell(H2[0], H2[1], 17, 16, hcol, 3.4);
    const pr0 = a.prop;
    if (pr0 === "knife") {
      const bang = lerp(ang, -Math.PI / 2 - 0.25, k);
      const bx = Math.cos(bang), by = Math.sin(bang), nx = -by, ny = bx;
      p.band([[H2[0] - bx * 18, H2[1] - by * 18], [H2[0] + bx * 14, H2[1] + by * 14]], "#3a2a22", 11, 2.2, "round");
      const b0: P2 = [H2[0] + bx * 16, H2[1] + by * 16];
      p.poly([[b0[0] + nx * 8, b0[1] + ny * 8], [b0[0] + bx * 92 + nx * 2, b0[1] + by * 92 + ny * 2], [b0[0] + bx * 70 - nx * 9, b0[1] + by * 70 - ny * 9], [b0[0] - nx * 7, b0[1] - ny * 7]], "#e4ebf2", 2.6);
      p.stroke([[b0[0] + bx * 10 + nx * 2, b0[1] + by * 10 + ny * 2], [b0[0] + bx * 66 + nx * 1, b0[1] + by * 66 + ny * 1]], 2, WHITE);
    } else if (pr0 === "stamp") {
      // handle up through the fist, red rubber block under the hand
      p.band([[H2[0], H2[1] - 22], [H2[0], H2[1] + 24]], "#6a4a32", 12, 2.2, "round");
      p.ell(H2[0], H2[1] - 26, 11, 10, "#6a4a32", 2.4);
      p.poly(rrect(H2[0] - 30, H2[1] + 22, H2[0] + 30, H2[1] + 40, 4), "#c62f2f", 2.8);
    } else if (pr0 === "handcuffs") {
      const sw = 6 * Math.sin(t * 5);
      p.ell(H2[0], H2[1] + 4, 15, 12, null, 5, 0); p.arc(H2[0], H2[1] + 4, 15, 12, 0, 360, 3, "#cfd5dc");
      p.stroke([[H2[0], H2[1] + 16], [H2[0] + sw, H2[1] + 34]], 3, "#8d949c");
      p.ell(H2[0] + sw, H2[1] + 50, 16, 13, null, 5); p.arc(H2[0] + sw, H2[1] + 50, 16, 13, 0, 360, 3, "#cfd5dc");
    } else if (pr0 === "phone") {
      const q = rot2(rrect(H2[0] - 15, H2[1] - 40, H2[0] + 15, H2[1] + 12, 5), ang + Math.PI / 2 * (1 - k) * 0.2, H2);
      p.poly(q, "#1d2230", 2.6);
      p.poly(rot2(rrect(H2[0] - 11, H2[1] - 35, H2[0] + 11, H2[1] + 6, 3), ang + Math.PI / 2 * (1 - k) * 0.2, H2), "#8fe3ff", 0);
    } else if (pr0 === "card") {
      p.poly(rrect(H2[0] - 34, H2[1] - 52, H2[0] + 34, H2[1] - 8, 5), "#dff0fb", 2.6);
      p.poly(rrect(H2[0] + 10, H2[1] - 46, H2[0] + 28, H2[1] - 20, 2), "#9fb2d0", 1.6);
      for (let i = 0; i < 3; i++) p.stroke([[H2[0] - 28, H2[1] - 44 + i * 9], [H2[0] + 4, H2[1] - 44 + i * 9]], 2.2, "#3a4a7a");
    } else if (pr0 === "notebook") {
      p.poly(rrect(H2[0] - 30, H2[1] - 56, H2[0] + 20, H2[1] + 10, 3), "#f4efe2", 2.6);
      for (let i = 0; i < 5; i++) p.stroke([[H2[0] - 24, H2[1] - 44 + i * 10], [H2[0] + 14, H2[1] - 44 + i * 10]], 1.6, "#8fa3c8");
      p.stroke([[H2[0] - 30, H2[1] - 56], [H2[0] - 30, H2[1] + 10]], 5, "#c0353a");
    } else if (pr0 === "pen") {
      p.band([[H2[0] - 6, H2[1] + 10], [H2[0] + 10, H2[1] - 30]], "#2a3550", 6, 1.6, "round");
    } else if (pr0 === "file") {
      const o = out.hands.L;
      const x0 = Math.min(H2[0], o[0]) - 26, x1 = Math.max(H2[0], o[0]) + 26, y = (H2[1] + o[1]) / 2;
      p.poly(rrect(x0, y - 70, x1, y + 14, 4), "#e9c46a", 2.6);
      p.stroke([[x0 + 10, y - 52], [x1 - 30, y - 52]], 2, "#a5832c");
    } else if (pr0 === "box") {
      const o = out.hands.L, x0 = Math.min(H2[0], o[0]) - 12, x1 = Math.max(H2[0], o[0]) + 12, y = (H2[1] + o[1]) / 2;
      p.poly(rrect(x0, y - 70, x1, y + 22, 3), "#c99a5e", 2.8);
      p.stroke([[x0, y - 46], [x1, y - 46]], 2, "#8a6438");
    } else if (pr0 === "bag") {
      p.arc(H2[0], H2[1] + 10, 14, 12, 180, 360, 4.4);
      p.poly(rrect(H2[0] - 38, H2[1] + 10, H2[0] + 38, H2[1] + 62, 5), "#4a3426", 2.8);
      p.stroke([[H2[0] - 38, H2[1] + 26], [H2[0] + 38, H2[1] + 26]], 2.4, INK);
      p.poly(rrect(H2[0] - 5, H2[1] + 22, H2[0] + 5, H2[1] + 31, 1.5), "#c8a03a", 1.4);
    } else if (pr0 === "hammer") {
      const bang = lerp(-Math.PI / 2 - 0.6, ang, k), bx = Math.cos(bang), by = Math.sin(bang);
      p.band([[H2[0] - bx * 20, H2[1] - by * 20], [H2[0] + bx * 80, H2[1] + by * 80]], "#8a5a34", 9, 2, "round");
      const hx2 = H2[0] + bx * 84, hy2 = H2[1] + by * 84;
      p.poly(rot2(rrect(hx2 - 26, hy2 - 14, hx2 + 30, hy2 + 14, 3), bang + Math.PI / 2, [hx2, hy2]), "#7d848c", 2.6);
    } else if (pr0 === "cuffs") {
      // steel rings locked around THIS wrist (the chain is drawn once by the right arm)
      const nx = -u[1], ny = u[0], rot = (Math.atan2(ny, nx) * 180) / Math.PI;
      const rr = ell(W2[0], W2[1], 21, 9, rot);
      p.poly(rr, null, 6.5);
      p.stroke(rr, 4, "#d9dee4");
      p.stroke(rr.slice(0, 18), 1.6, WHITE);
    }
    // fingers wrapped over the prop / gesture shapes
    if (a.hand === "grip" || a.hand === "fist") {
      const nx = -u[1], ny = u[0];
      for (let i = -1; i <= 1; i++) p.ell(H2[0] + u[0] * 6 + nx * i * 9, H2[1] + u[1] * 6 + ny * i * 9, 7.5, 7, hcol, 2.6);
      p.ell(H2[0] - u[0] * 2 - nx * 13, H2[1] - u[1] * 2 - ny * 13, 7, 6, hcol, 2.4);
    } else if (a.hand === "point") {
      p.band([[H2[0], H2[1]], [H2[0] + u[0] * 30, H2[1] + u[1] * 30]], hcol, 9, 2.6, "round");
    } else if (a.hand === "open") {
      for (let i = -1; i <= 2; i++) {
        const aa = ang + i * 0.38, fx = Math.cos(aa), fy = Math.sin(aa);
        p.band([[H2[0] + fx * 8, H2[1] + fy * 8], [H2[0] + fx * 26, H2[1] + fy * 26]], hcol, 8, 2.2, "round");
      }
    }
  };
  const cuffChain = () => {
    if (g !== "cuffs") return;
    const a = pr.p(arms[0].H), b = pr.p(arms[1].H);
    p.stroke([[a[0], a[1] - 12], [(a[0] + b[0]) / 2, Math.max(a[1], b[1]) - 2], [b[0], b[1] - 12]], 4, "#8d949c");
  };
  // depth order: far leg, far arms, (back hair), near leg, torso, near hair..., head, front arms
  const legD = legs.map((lg) => ({ lg, d: pr.d(lg.knee) + pr.d(lg.ank) }));
  legD.sort((a, b) => a.d - b.d);
  const armFront = (a: Arm) => {
    const dE = pr.d(a.E), dH = pr.d(a.H);
    return Math.max(dE, dH) > (sit ? 30 : 34) * Math.max(0.2, Math.abs(c)) + 6 || (Math.abs(s) > 0.45 && pr.d(a.S) > 0);
  };
  const skip3d = (a: Arm) => (P.arm3d === "L" && a.side === L_) || (P.arm3d === "R" && a.side === R_);
  const backView = c < -0.25;
  // back hair masses (bob / long) behind the body in front views
  const backHair = () => {
    if (L.hairStyle !== "bob" && L.hairStyle !== "long") return;
    const longer = L.hairStyle === "long" ? 60 : 0, w = Rh * (backView ? 1.0 : 1.08);
    const pts = smoothClosed([[hx - w, hy - B * 0.4], [hx + w, hy - B * 0.4], [hx + w * 1.02, hy + B * 0.8 + longer], [hx + w * 0.7, hy + B + 26 + longer], [hx - w * 0.7, hy + B + 26 + longer], [hx - w * 1.02, hy + B * 0.8 + longer]], 3);
    p.shadedFill(pts, L.hair, mul(L.hair, SH_HAIR), light, w);
    p.inkRing(pts, ow * 0.9, thick);
  };
  for (const a of arms) if (!armFront(a) && !skip3d(a)) drawArm(a, pr.d(a.S) < 0);
  if (!backView) backHair();
  for (const { lg } of legD) drawLeg(lg, legD[0].lg === lg && Math.abs(s) > 0.3);
  // ---- torso + clothing ----
  const top = L.top;
  p.gradFill(torso, top, mul(top, SH_CLOTH), light);
  p.clip(torso, () => {
    const fr = (u: number, Y: number, o = 0) => front(u, Y, o).q;
    const vis = front(0, shY + 60).vis && c > 0.05;
    const inner = L.inner ?? "#f4f1ea";
    if (vis) {
      if (L.topKind === "zip" || L.topKind === "coat" || L.topKind === "cardigan") {
        const vb = L.topKind === "zip" ? 100 : 130;
        p.poly([fr(-0.3, shY - 10), fr(0.3, shY - 10), fr(0.06, shY + vb), fr(-0.06, shY + vb)], inner, iw);
        if (L.topKind === "zip") {
          p.stroke([fr(0, shY + vb), fr(0, hipY + 36)], 4, L.zip ?? darker(top, 0.6));
          const z0 = fr(0, shY + vb + 6);
          p.poly(rrect(z0[0] - 4, z0[1], z0[0] + 4, z0[1] + 16, 2), L.zip ?? "#c9ccd2", 1.4);
          for (const sd of [-1, 1]) p.stroke([fr(sd * 0.42, hipY - 30), fr(sd * 0.62, hipY + 6)], iw, darker(top, 0.55));
        } else {
          for (let i = 0; i < 3; i++) { const b = fr(0.05, shY + vb + 22 + i * 40); p.dot(b[0], b[1], 5, INK); p.dot(b[0], b[1], 3.6, darker(top, 0.7)); }
        }
        // collar flaps
        for (const sd of [-1, 1]) p.poly([fr(sd * 0.32, shY - 12), fr(sd * 0.16, shY + 34, 6), fr(sd * 0.5, shY + 8, 4)], darker(top, 0.9), iw);
      } else if (L.topKind === "suit") {
        p.poly([fr(-0.28, shY - 10), fr(0.28, shY - 10), fr(0.04, shY + 118), fr(-0.04, shY + 118)], inner, iw);
        if (L.tie) p.poly([fr(-0.05, shY + 2), fr(0.05, shY + 2), fr(0.075, shY + 96, 2), fr(0, shY + 110, 2), fr(-0.075, shY + 96, 2)], L.tie, iw);
        for (const sd of [-1, 1]) p.poly([fr(sd * 0.3, shY - 10), fr(sd * 0.06, shY + 118, 3), fr(sd * 0.36, shY + 64, 5), fr(sd * 0.52, shY + 8, 3)], darker(top, 0.86), iw);
        const b0 = fr(0.06, shY + 150); p.dot(b0[0], b0[1], 5, INK); p.dot(b0[0], b0[1], 3.6, darker(top, 0.6));
        if (L.pin) { const q = fr(0.36, shY + 42, 6); p.ell(q[0], q[1], 5.5, 5.5, L.pin, 1.8); }
      } else if (L.topKind === "police") {
        p.poly([fr(-0.24, shY - 10), fr(0.24, shY - 10), fr(0, shY + 62)], inner, iw);
        if (L.tie) p.poly([fr(-0.045, shY + 4), fr(0.045, shY + 4), fr(0.06, shY + 64, 2), fr(0, shY + 74, 2), fr(-0.06, shY + 64, 2)], L.tie, iw);
        for (const sd of [-1, 1]) p.poly([fr(sd * 0.26, shY - 10), fr(sd * 0.02, shY + 64, 2), fr(sd * 0.36, shY + 26, 3)], darker(top, 0.85), iw);
        p.stroke([fr(0.0, shY + 70), fr(0, hipY - 6)], iw, darker(top, 0.6));
        for (let i = 0; i < 3; i++) { const b = fr(0.0, shY + 92 + i * 34); p.dot(b[0], b[1], 4.8, INK); p.dot(b[0], b[1], 3.4, "#c9ccd2"); }
        for (const sd of [-1, 1]) p.poly([fr(sd * 0.55, shY + 52), fr(sd * 0.85, shY + 52), fr(sd * 0.85, shY + 66), fr(sd * 0.55, shY + 66)], darker(top, 0.8), iw * 0.8);
        if (L.badge) {
          const q = fr(0.55, shY + 40, 6);
          const star: P2[] = [];
          for (let i = 0; i < 10; i++) { const r = i % 2 ? 6 : 13, a = rad(i * 36 - 90); star.push([q[0] + r * Math.cos(a) * Math.max(0.35, c), q[1] + r * Math.sin(a)]); }
          p.poly(star, L.badge, 2);
        }
      }
    }
    if (L.topKind === "police") for (const sd of [-1, 1]) { // epaulettes
      const a = pr.p([sd * D.shX * 0.55, shY - 6, 0]), b = pr.p([sd * D.shX * 1.05, shY - 2, 0]);
      p.band([a, b], darker(top, 0.75), 12, 1.8);
    }
    if (L.belt) {
      const y0 = hipY - 4;
      p.poly([[0, y0], [600, y0], [600, y0 + 18], [0, y0 + 18]], L.belt, 0);
      p.stroke([[0, y0], [600, y0]], iw, INK); p.stroke([[0, y0 + 18], [600, y0 + 18]], iw, INK);
      if (vis) { const q = fr(0, y0 + 9, 3); p.poly(rrect(q[0] - 12 * Math.max(0.3, c), q[1] - 9, q[0] + 12 * Math.max(0.3, c), q[1] + 9, 2), "#c9ccd2", 2); }
      for (const sd of [-1, 1]) { const f2 = front(sd * 0.86, y0 + 10, 6); if (f2.vis || Math.abs(s) > 0.3) p.poly(rrect(f2.q[0] - 10, f2.q[1] - 6, f2.q[0] + 10, f2.q[1] + 24, 3), darker(L.belt, 1.4), 2); }
    }
    if (backView) p.stroke([pr.p([0, shY + 4, -D.hD]), pr.p([0, hipY + 30, -D.hD])], iw * 0.8, darker(top, 0.7));
    if ((P.slash ?? 0) > 0 && vis) {
      const n = 7, sl = clamp(P.slash!, 0, 1), up: P2[] = [], dn: P2[] = [];
      for (let i = 0; i <= n; i++) {
        const tt = (i / n) * sl, q = fr(lerp(-0.75, 0.65, tt), lerp(shY + 50, shY + 150, tt), 2), w = (i % 2 ? 9 : 5) * Math.sin(Math.PI * Math.min(1, tt / Math.max(0.05, sl)));
        up.push([q[0] + 0.3 * w, q[1] - w]); dn.push([q[0] - 0.3 * w, q[1] + w]);
      }
      p.poly([...up, ...dn.reverse()], "#f3e6d0", iw);
    }
  });
  // neck under the head, over the collar
  const nk = pr.p([0, neckY + 4, 4]);
  p.poly(rrect(nk[0] - 20, neckY - 26, nk[0] + 20, neckY + 18, 8), mul(skin, [0.88, 0.8, 0.82]), 0);
  p.inkRing(torso, ow, thick);
  if (backView) backHair();
  // ---- head (rolls about the neck with headTilt) ----
  const tilt = P.headTilt ?? 0; // radians
  p.rot = tilt ? [tilt, hx, neckY] : null;
  const yawH = yaw;
  const onHead = (th: number, v: number) => {
    const lat = Math.asin(clamp(v / (B * 1.04), -0.98, 0.98)), a = rad(th + yawH);
    return { x: hx + Rh * Math.cos(lat) * Math.sin(a), y: hy + v, c: Math.cos(a) * Math.cos(lat) };
  };
  // ears: behind the head near the limbs, on the head (profile ear) when they face the camera
  const earsOn: { x: number; y: number }[] = [];
  for (const sd of [-1, 1]) {
    const e = onHead(sd * 92, 8), ca = Math.cos(rad(sd * 92 + yawH));
    if (ca < -0.35) continue;
    if (ca <= 0.3) { p.ell(e.x + sd * c * 4, e.y, 15, 22, mul(skin, [0.94, 0.86, 0.86]), 4); p.arc(e.x + sd * c * 2, e.y, 6, 11, -60, 120, 2.4); }
    else earsOn.push({ x: e.x, y: e.y });
  }
  const HB: Blob = { a: Rh, b: B, nTop: 2.0, nBot: 2.35, egg: -0.1, asym: 0.07 * s, rot: 0, noise: 0.004, seed: L.seed };
  const hp = blobPts(hx, hy, HB, 80);
  p.shadedFill(hp, skin, mul(skin, SH_SKIN), light, Rh, 0.42, 1.0, 1.22);
  // profile nose bump + chin on the silhouette
  if (Math.abs(s) > 0.55) {
    const n = onHead(0, 26), sd = Math.sign(s), k2 = (Math.abs(s) - 0.55) / 0.45;
    const nose: P2[] = [[n.x - sd * 4, n.y - 22], [n.x + sd * (10 + 14 * k2), n.y + 2], [n.x - sd * 2, n.y + 10]];
    p.poly(nose, skin, 0); p.stroke(nose, 3.4);
  }
  p.inkRing(hp, ow, thick);
  for (const e of earsOn) { p.ell(e.x, e.y, 11, 19, mul(skin, [0.94, 0.86, 0.86]), 3); p.arc(e.x, e.y, 5, 10, -60, 140, 2.2); }
  // ---- face ----
  const faceVis = c > -0.15;
  const eyeV = 6, eyes: { x: number; y: number; cs: number; side: number }[] = [];
  const E = EYE[P.emo];
  const blend = clamp(P.blend ?? 1, 0, 1), Bp = BROW[P.prev ?? P.emo], Bc = BROW[P.emo];
  const BR = Bc.map((v, i) => lerp(Bp[i], v, blend));
  if (faceVis) {
    for (const sd of [-1, 1]) {
      const q = onHead(sd * 27, eyeV);
      if (q.c < 0.12) continue;
      eyes.push({ x: q.x, y: q.y, cs: Math.max(0.3, q.c / Math.cos(rad(27)) * 0.95), side: sd });
    }
    const gz = P.gaze;
    for (const ey of eyes) {
      const rx = 17 * E.k * ey.cs, ry = 21 * E.k, x = ey.x, y = ey.y;
      const lid = Math.max(E.lid, P.lid);
      const inner = -ey.side; // screen direction of the face centre from this eye (front view)
      if (E.kind === "happy") { p.arc(x, y + 6, rx * 1.05, 11, 200, 340, 5.5); continue; }
      if (E.kind === "squeeze") {
        p.stroke([[x - inner * rx, y - 10], [x + inner * rx * 0.6, y], [x - inner * rx, y + 9]], 5.5);
        continue;
      }
      if (lid >= 0.96) { p.arc(x, y + 2, rx, 7, 20, 160, 5); continue; }
      const sclera = ell(x, y, rx, ry);
      p.poly(sclera, WHITE, 0);
      p.clip(sclera, () => {
        const pr2 = 9.5 * E.pu, px = x + (gz[0] * 0.45 + s * 0.25) * rx, py = y + gz[1] * 0.38 * ry + 2;
        p.ell(px, py, pr2 * Math.max(0.55, ey.cs), pr2 * 1.1, "#2b1d1c", 0);
        p.ell(px, py, pr2 * 0.55 * Math.max(0.55, ey.cs), pr2 * 0.6, "#0c0708", 0);
        p.dot(px - pr2 * 0.35, py - pr2 * 0.45, Math.max(2, pr2 * 0.32), WHITE);
        if (P.emo === "pleading") p.dot(px + pr2 * 0.3, py + pr2 * 0.4, pr2 * 0.18, WHITE);
        if (lid > 0.02) {
          const ly = y - ry + 2 * ry * lid, sl = -E.slant * ry * ey.side;
          p.poly([[x - rx - 3, y - ry - 6], [x + rx + 3, y - ry - 6], [x + rx + 3, ly + sl * (1 / 1)], [x - rx - 3, ly - sl]], mul(skin, [0.96, 0.9, 0.9]), 0);
        }
        if (P.emo === "cry" || P.emo === "pleading") p.ell(x, y + ry, rx, 6, "#bfe6ff", 0);
      });
      p.poly(sclera, null, 3.2);
      // lash line: heavy upper lid edge
      if (lid > 0.02) {
        const ly = y - ry + 2 * ry * lid, sl = -E.slant * ry * ey.side, hw = rx * Math.sqrt(Math.max(0.05, 1 - ((ly - y) / ry) ** 2));
        p.stroke([[x - hw - 2, ly - sl * (hw / rx)], [x + hw + 2, ly + sl * (hw / rx)]], 5.2);
      } else p.arc(x, y, rx, ry, 205, 335, 5.2);
    }
    // nose
    const n = onHead(0, 28);
    if (Math.abs(s) <= 0.55 && n.c > 0.2) {
      const sd = Math.sign(s) || 1;
      if (Math.abs(s) < 0.2) p.arc(n.x, n.y, 6, 4, 20, 160, 3);
      else p.stroke([[n.x, n.y - 14], [n.x + sd * 7, n.y + 2], [n.x - sd * 2, n.y + 4]], 3);
    }
    if (L.bindi) { const q = onHead(0, -30); if (q.c > 0.3) p.ell(q.x, q.y, 4.2 * Math.max(0.5, q.c), 5.2, "#d42f3a", 1.2); }
    // mouth
    const m = onHead(0, 56);
    if (m.c > 0.05) drawMouth(p, P.mouth, P.emo, m.x, m.y, Math.max(0.38, m.c), t);
    // glasses
    if (L.glasses) {
      for (const ey of eyes) {
        const rx = (L.glasses === "round" ? 25 : 27) * ey.cs, ry = L.glasses === "round" ? 24 : 19;
        if (L.glasses === "round") p.ell(ey.x, ey.y + 2, rx, ry, null, 4);
        else p.poly(rrect(ey.x - rx, ey.y - ry + 4, ey.x + rx, ey.y + ry + 4, 5), null, 4);
        p.ell(ey.x - rx * 0.4, ey.y - ry * 0.4, 3, 6, "rgba(255,255,255,0.75)", 0);
      }
      if (eyes.length === 2) {
        const [a, b] = eyes[0].x < eyes[1].x ? eyes : [eyes[1], eyes[0]];
        const ra = (L.glasses === "round" ? 25 : 27) * a.cs, rb = (L.glasses === "round" ? 25 : 27) * b.cs;
        p.arc((a.x + ra + b.x - rb) / 2, a.y - 2, Math.max(2, (b.x - rb - a.x - ra) / 2), 5, 180, 360, 3.6);
      }
      if (Math.abs(s) > 0.3 && eyes.length) {
        const ey = eyes[0], sd = -Math.sign(s), ear = onHead(-Math.sign(s) * 92, 8);
        p.stroke([[ey.x + sd * 25 * ey.cs, ey.y], [ear.x, ear.y - 6]], 3.4);
      }
    }
    // emotion effects
    if (TEARS.has(P.emo)) for (const ey of eyes) {
      const y0 = ey.y + 14, wob = 1 + 0.25 * Math.sin(t * 9 + ey.side);
      p.band([[ey.x, y0], [ey.x + ey.side * 5, y0 + 30], [ey.x + ey.side * 9, y0 + 64]], TEAR, 10 * wob, 2.2, "round");
      const ph2 = frac(t / 0.75 + (ey.side > 0 ? 0.5 : 0));
      drop(p, ey.x + ey.side * 12, y0 + 80 + ph2 * 70, 7, TEAR, 2.2);
    }
    if (SWEAT.has(P.emo)) {
      const sd = s >= 0 ? -1 : 1;
      for (let i = 0; i < 2; i++) { const ph2 = frac(t / 1.1 + i * 0.45); drop(p, hx + sd * Rh * (0.78 + 0.1 * i), hy - 52 + 20 * i + ph2 * 34, 9 - 2 * i, "#bfe6ff", 2.4); }
    }
    if (VEIN.has(P.emo)) {
      const kk = 1 + 0.18 * Math.sin(t * 12), q = onHead(-38, -62), r = 12 * kk;
      for (const a of [45, 135, 225, 315]) {
        const c0 = rad(a);
        p.arc(q.x + Math.cos(c0) * r * 1.15, q.y + Math.sin(c0) * r * 1.15, r * 0.8, r * 0.8, a + 135, a + 225, 4.6, "#e0283a");
      }
    }
  }
  // ---- hair cap: everything above the hairline (turns with the head), drawn over the skull ----
  const st = L.hairStyle;
  const line: P2[] = [];
  for (let i = 0; i <= 36; i++) {
    const a = -90 + (180 * i) / 36, th = a - yawH;
    let v = hairV(st, th, B);
    const aa = Math.abs(((((th + 180) % 360) + 360) % 360) - 180);
    if (st === "messy" && aa < 48 && Math.cos(rad(a)) > 0.15) v += i % 2 ? 15 : -2;
    if (st === "sidepart" && aa < 60) v += th < 0 ? 0 : 6;
    const lat = Math.asin(clamp(v / (B * 1.04), -0.98, 0.98));
    line.push([hx + Rh * Math.cos(lat) * Math.sin(rad(a)), hy + v]);
  }
  const region: P2[] = [[line[0][0] - Rh, line[0][1]], ...line, [line[36][0] + Rh, line[36][1]], [hx + 3 * Rh, hy - 3 * B], [hx - 3 * Rh, hy - 3 * B]];
  const HH: Blob = { ...HB, a: Rh * 1.07, b: B * 1.07, noise: st === "messy" ? 0.03 : 0.008, seed: L.seed + 3 };
  const hairOut = blobPts(hx, hy - 6, HH, 80);
  p.clip(region, () => {
    p.shadedFill(hairOut, L.hair, mul(L.hair, SH_HAIR), light, Rh * 1.07, 0.38);
    // a glossy strand highlight + strand lines
    p.arc(hx - Rh * 0.15 + s * 20, hy - B * 0.62, Rh * 0.42, 14, 200, 320, 5, mix(L.hair, WHITE, 0.28));
    p.inkRing(hairOut, ow, thick);
  });
  p.stroke(line.filter(([x]) => Math.abs(x - hx) < Rh * 0.995), iw);
  // brows sit ON the hair (drawn after the fringe, as in cartoons), under the cap
  // heavy tapered wedge brows (inner thick base -> sharp outer point), blended from the previous emotion
  const browCol = L.brow ?? mix(L.hair, INK, 0.45);
  for (const ey of eyes) {
    const i0 = ey.side < 0 ? 0 : 2, dI = BR[i0], dO = BR[i0 + 1];
    const a = onHead(ey.side * 9, eyeV - 34 + dI), b = onHead(ey.side * 47, eyeV - 32 + dO);
    if (a.c < 0.05 && b.c < 0.05) continue;
    // a thin skin halo keeps the dark brow readable over dark fringe hair
    wedge(p, [a.x - ey.side * 3, a.y], [b.x + ey.side * 4, b.y], 16 * Math.max(0.6, ey.cs) + 7, 3.5, skin);
    wedge(p, [a.x, a.y], [b.x, b.y], 16 * Math.max(0.6, ey.cs), 3.5, browCol);
  }
  if (st === "bun") { const q = onHead(180, -70); p.ell(q.x, q.y - 26, 34, 30, L.hair, ow * 0.8); }
  if (st === "sidepart" && c > 0) { const q = onHead(-22, -B * 0.9), q2 = onHead(-30, -B * 0.5); p.stroke([[q.x, q.y], [q2.x, q2.y]], iw); }
  // ---- police peaked cap ----
  if (L.cap) {
    const cp = L.cap, bb = hy - B * 0.48, bt = hy - B * 0.74, ct = hy - B * 1.18, w0 = Rh * 1.04, w1 = Rh * 1.24;
    const crown = smoothClosed([[hx - w0, bb], [hx + w0, bb], [hx + w0, bt], [hx + w1, ct + 18], [hx + w1 * 0.6, ct], [hx - w1 * 0.6, ct], [hx - w1, ct + 18], [hx - w0, bt]], 3);
    p.shadedFill(crown, cp.color, mul(cp.color, SH_CLOTH), light, w1);
    p.clip(crown, () => p.poly([[hx - 2 * w1, bt], [hx + 2 * w1, bt], [hx + 2 * w1, bb], [hx - 2 * w1, bb]], cp.band, 0));
    p.inkRing(crown, ow, thick);
    if (c > -0.3) {
      const vx = hx + (Rh + 12 * Math.abs(s)) * s, vw = Rh * 0.9 * Math.abs(c) + 34 * Math.abs(s);
      p.poly(ell(vx, bb + 2, vw, 15, 0, 24, 0, 180), "#101218", 3.6);
    }
    if (c > 0.15) {
      const q = onHead(0, -B * 0.86);
      p.ell(q.x, q.y, 14 * Math.max(0.4, c), 16, cp.emblem, 2.6);
      p.ell(q.x, q.y, 6 * Math.max(0.4, c), 7, mix(cp.emblem, INK, 0.3), 0);
    }
  }
  p.rot = null;
  // ---- arms in front of the body, the cuff chain ----
  for (const a of arms) if (armFront(a) && !skip3d(a)) drawArm(a, false);
  cuffChain();
  return out;
};

const TIMED = new Set<Emo>(["cry", "shocked", "pleading", "angry"]);
/** a pose key piece: numbers quantised so near-identical frames share one canvas */
export const rigKey = (L: Look, P: RigPose) => [
  L.name, Math.round(P.yaw / 5) * 5, P.mode, Math.round(frac(P.phase) * 32), Math.round(P.amp * 10), Math.round((P.seat ?? 0) / 4),
  P.emo, P.prev ?? "", Math.round((P.blend ?? 1) * 4), P.mouth, Math.round(P.lid * 4), Math.round(P.gaze[0] * 4), Math.round(P.gaze[1] * 4),
  P.gesture, Math.round(P.k * 20), Math.round((P.desk ?? 0) / 4), Math.round((P.headTilt ?? 0) * 50), Math.round(P.lean ?? 0),
  // the effect clock only matters for animated faces / props (tears, sweat, vein, waving, writing, swinging cuffs)
  TIMED.has(P.emo) || P.mouth !== "closed" || ["wave", "notebook", "handcuffs"].includes(P.gesture) ? Math.round((P.fxT ?? 0) * 8) : 0,
  Math.round((P.slash ?? 0) * 10), Math.round(((P.light ?? 0) * 4) / Math.PI), P.arm3d ?? "",
].join("|");
